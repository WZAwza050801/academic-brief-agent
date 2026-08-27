"""规则分析器 v1（Epic E3 的确定性前身，设计文档 §11.2 单篇分析器）。

在 LLM 接入（E1 供应商实现）之前，用确定性规则从证据段生成 PaperBrief：
- 每条字段取自真实 evidence span，evidence_ref 指向 span id（§13.1：
  精确数字可跳回证据）；
- 无可分析材料（无摘要且无全文段）→ 显式抛错，由日报工作流从本期移除
  （§13.2），不带病生成；
- 输出过 PaperBrief 契约校验后才返回。

模型版本 rule-analyzer.v1；E3 LLM 版本将实现同一 AnalysisRuntime 协议替换之。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..schemas.validation import validate_content

MODEL_VERSION = "rule-analyzer.v1"

ONE_SENTENCE_MAX = 200
FIELD_SNIPPET_MAX = 400
FINDING_SNIPPET_MAX = 200

PROBLEM_SECTIONS = ("background", "introduction", "abstract")
METHOD_SECTIONS = ("method", "dataset", "deep learning", "model", "pipeline", "one-hot", "encoding")
DATA_SECTIONS = ("dataset", "data", "evaluation metric", "benchmark")
FINDING_SECTIONS = (
    "performance",
    "result",
    "evaluation",
    "cross-validation",
    "conclusion",
    "finding",
    "accuracy",
)
LIMITATION_KEYWORDS = ("limitation", "future work", "future direction", "however, ")

_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_HAS_DIGIT = re.compile(r"\d")


class AnalysisError(Exception):
    """材料不足或结构异常：显式失败，调用方按 §13.2 移除该篇。"""


@dataclass(frozen=True)
class WorkMeta:
    """分析所需的最小 Work 视图（避免依赖 ORM 对象，纯函数友好）。"""

    work_id: str
    title: str
    abstract: str | None
    peer_review_status: str  # preprint | peer_reviewed | unknown
    canonical_doi: str | None
    topics: list[str]


@dataclass(frozen=True)
class SpanRef:
    span_id: str
    section: str | None
    content: str


def _first_sentence(text: str, limit: int) -> str:
    text = text.strip()
    if not text:
        return ""
    first = _SENTENCE_END.split(text, maxsplit=1)[0].strip()
    if len(first) > limit:
        first = first[: limit - 1].rstrip() + "…"
    return first


def _snippet(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) > limit:
        return text[: limit - 1].rstrip() + "…"
    return text


def _pick_section(spans: list[SpanRef], keywords: tuple[str, ...]) -> SpanRef | None:
    for kw in keywords:
        for span in spans:
            if span.section and kw in span.section.lower():
                return span
    return None


def _publication_status(peer_review_status: str) -> str:
    if peer_review_status == "peer_reviewed":
        return "peer_reviewed"
    if peer_review_status == "preprint":
        return "preprint"
    return "unknown"


def analyze_paper(meta: WorkMeta, spans: list[SpanRef]) -> dict:
    """确定性单篇分析。spans 必须来自该 work 的 evidence_spans（含 Abstract 降级段）。"""
    abstract_span = next((s for s in spans if (s.section or "").lower() == "abstract"), None)
    abstract_text = abstract_span.content if abstract_span else (meta.abstract or "")
    body_spans = [s for s in spans if (s.section or "").lower() != "abstract"]

    if not abstract_text.strip() and not body_spans:
        raise AnalysisError(
            f"work {meta.work_id}: no abstract and no fulltext spans — metadata-only card, drop from digest (§8.3/§13.2)"
        )

    def evidence_refs(*refs: SpanRef | None) -> list[dict]:
        return [
            {
                "span_id": r.span_id,
                "section": r.section,
                "page": None,
                "quote_or_paraphrase": "quote",
            }
            for r in refs
            if r is not None
        ]

    problem_span = _pick_section(body_spans, PROBLEM_SECTIONS) or abstract_span
    method_span = _pick_section(body_spans, METHOD_SECTIONS)
    data_span = _pick_section(body_spans, DATA_SECTIONS) or method_span

    findings: list[dict] = []
    for span in body_spans:
        if len(findings) >= 3:
            break
        if not span.section or not any(k in span.section.lower() for k in FINDING_SECTIONS):
            continue
        if not _HAS_DIGIT.search(span.content):
            continue
        findings.append(
            {"statement": _snippet(span.content, FINDING_SNIPPET_MAX), "evidence_ref": span.span_id}
        )

    limitations: list[str] = []
    for span in body_spans:
        if len(limitations) >= 2:
            break
        low = span.content.lower()
        if any(k in low for k in LIMITATION_KEYWORDS):
            sentence = next(
                (
                    s
                    for s in _SENTENCE_END.split(span.content)
                    if any(k in s.lower() for k in LIMITATION_KEYWORDS)
                ),
                span.content,
            )
            limitations.append(_snippet(sentence, FINDING_SNIPPET_MAX))

    brief = {
        "paper_id": meta.work_id,
        "title": meta.title,
        "title_zh": None,
        "publication_status": _publication_status(meta.peer_review_status),
        "topics": meta.topics or ["uncategorized"],
        "one_sentence": _first_sentence(abstract_text, ONE_SENTENCE_MAX) or "(摘要缺失)",
        "why_now": None,
        "problem": _snippet(problem_span.content, FIELD_SNIPPET_MAX)
        if problem_span
        else "(材料不足)",
        "method": _snippet(method_span.content, FIELD_SNIPPET_MAX)
        if method_span
        else "(全文未获取，方法段缺失)",
        "data_and_evaluation": _snippet(data_span.content, FIELD_SNIPPET_MAX)
        if data_span
        else "(材料不足)",
        "main_findings": findings,
        "limitations": limitations,
        "community_signals": [],
        "confidence": "medium" if body_spans else "low",
        "evidence_refs": evidence_refs(
            problem_span,
            method_span,
            data_span,
            *[
                next((s for s in body_spans if s.span_id == f["evidence_ref"]), None)
                for f in findings
            ],
        ),
        "links": {
            "doi_url": f"https://doi.org/{meta.canonical_doi}" if meta.canonical_doi else None,
            "pdf_url": None,
            "code_url": None,
            "dataset_url": None,
        },
    }
    validate_content("paper-brief", brief)  # 契约不过即抛，不带病出分析器
    return brief
