"""LLM 分析器（Epic E1/E3，设计文档 §4.1 AnalysisRuntime 的 LLM 实现）。

OpenAI 兼容 chat completions（DeepSeek 等）；Prompt 版本化于 prompts/analysis/
（§19.1：提示词不与代码混写）。

证据纪律（§11.2/§11.6/§13.1）：
- 输入只给被授权的证据段（带 id），不给全库、不给网络、不给密钥；
- evidence_ref 只允许引用给定 span id（未知 id 硬拒）；
- 数值核验（E4-lite）：陈述中的数字必须逐字出现在所引 span（§11.3 子集）；
- schema 失败给一次结构修复机会（§17.3），再失败 → AnalysisError →
  调用方按 §13.2 从本期移除（不静默降级到规则分析器——那会掩盖质量回归）。
"""

from __future__ import annotations

import json
import re
import time
from typing import Protocol

from ..config import REPO_ROOT
from ..schemas.validation import validate_content
from ..verification.numeric_check import check_findings, check_narrative_fields
from .rule_analyzer import AnalysisError, SpanRef, WorkMeta

MODEL_VERSION = "llm-analyzer.v1"
PROMPT_VERSION = "analyze_paper.v1"
PROMPT_PATH = REPO_ROOT / "prompts" / "analysis" / f"{PROMPT_VERSION}.md"

MAX_SPANS = 60
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


class ChatTransport(Protocol):
    def post_json(
        self, url: str, headers: dict[str, str], payload: dict
    ) -> tuple[int, str, dict[str, str]]: ...


class HttpxChatTransport:
    """生产传输（httpx 已在依赖中）。返回 (status, body, headers)。"""

    def post_json(
        self, url: str, headers: dict[str, str], payload: dict
    ) -> tuple[int, str, dict[str, str]]:
        import httpx

        try:
            resp = httpx.post(url, headers=headers, json=payload, timeout=120)
            return resp.status_code, resp.text, dict(resp.headers)
        except httpx.HTTPError as exc:
            return 0, f"transport-error: {exc}", {}


class LlmClient:
    """OpenAI 兼容最小客户端：一次调用返回文本。

    §17.3：429/5xx/网络错误指数退避重试（尊重 Retry-After）；
    其余 4xx 立即失败（重试无意义）。
    """

    RETRYABLE_STATUSES = frozenset({0, 408, 429, *range(500, 600)})

    def __init__(
        self,
        api_key: str,
        base_url: str,
        model: str,
        transport: ChatTransport | None = None,
        *,
        max_attempts: int = 4,
        base_delay: float = 1.0,
        max_delay: float = 30.0,
        sleeper=time.sleep,
    ):
        self._key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._model = model
        self._transport = transport or HttpxChatTransport()
        self._max_attempts = max_attempts
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._sleep = sleeper

    def _backoff(self, attempt: int, headers: dict[str, str]) -> float:
        delay = min(self._base_delay * (2**attempt), self._max_delay)
        retry_after = str(headers.get("retry-after") or headers.get("Retry-After") or "").strip()
        if retry_after:
            try:
                delay = max(delay, min(float(retry_after), 60.0))
            except ValueError:
                pass  # HTTP 日期格式等：按指数退避兜底
        return delay

    def complete(self, system: str, user: str, temperature: float = 0.2) -> str:
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": 2000,
        }
        last_error = "no attempts"
        for attempt in range(self._max_attempts):
            status, body, headers = self._transport.post_json(
                self._url,
                {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
                payload,
            )
            if status == 200:
                try:
                    data = json.loads(body)
                    return data["choices"][0]["message"]["content"]
                except (json.JSONDecodeError, KeyError, IndexError) as exc:
                    raise AnalysisError(f"llm response malformed: {exc}") from exc
            last_error = f"llm http {status}: {body[:200]}"
            if status not in self.RETRYABLE_STATUSES:
                raise AnalysisError(last_error)  # 4xx（除 408/429）不可重试
            if attempt < self._max_attempts - 1:
                self._sleep(self._backoff(attempt, headers))
        raise AnalysisError(f"{last_error} (after {self._max_attempts} attempts)")


def _select_spans(spans: list[SpanRef]) -> list[SpanRef]:
    """确定性选材：Abstract 必进；每章节首段保底；含数字段优先（findings 素材）。"""
    abstract = [s for s in spans if (s.section or "").lower() == "abstract"]
    body = [s for s in spans if (s.section or "").lower() != "abstract"]
    by_section: dict[str, list[SpanRef]] = {}
    for s in body:
        by_section.setdefault(s.section or "?", []).append(s)
    chosen: list[SpanRef] = list(abstract)
    for items in by_section.values():
        chosen.append(items[0])
    remaining = [s for s in body if s not in chosen]
    remaining.sort(key=lambda s: (0 if re.search(r"\d", s.content) else 1, -len(s.content)))
    chosen.extend(remaining)
    return chosen[:MAX_SPANS]


def _parse_jsonish(text: str) -> dict:
    cleaned = _FENCE.sub("", text.strip()).strip()
    try:
        doc = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise AnalysisError(f"llm output not JSON: {exc}") from exc
    if not isinstance(doc, dict):
        raise AnalysisError("llm output is not a JSON object")
    return doc


def _build_brief(fields: dict, meta: WorkMeta) -> dict:
    status = meta.peer_review_status
    return {
        "paper_id": meta.work_id,
        "title": meta.title,
        "title_zh": None,
        "publication_status": (
            "peer_reviewed"
            if status == "peer_reviewed"
            else "preprint"
            if status == "preprint"
            else "unknown"
        ),
        "topics": meta.topics or ["uncategorized"],
        "one_sentence": str(fields.get("one_sentence") or "(缺失)"),
        "why_now": fields.get("why_now"),
        "problem": str(fields.get("problem") or "(缺失)"),
        "method": str(fields.get("method") or "(缺失)"),
        "data_and_evaluation": str(fields.get("data_and_evaluation") or "(缺失)"),
        "main_findings": fields.get("main_findings") or [],
        "limitations": fields.get("limitations") or [],
        "community_signals": [],
        "confidence": fields.get("confidence")
        if fields.get("confidence") in ("high", "medium", "low")
        else "low",
        "evidence_refs": [],
        "links": {
            "doi_url": f"https://doi.org/{meta.canonical_doi}" if meta.canonical_doi else None,
            "pdf_url": None,
            "code_url": None,
            "dataset_url": None,
        },
    }


def _post_validate(brief: dict, spans: list[SpanRef]) -> None:
    """契约 + 证据锚点 + 数值一致性（发布硬门禁子集，集中在此）。

    数值核验覆盖两类（§13.1 所有精确数字）：
    - main_findings：数字必须逐字出现在**所引** span；
    - 叙事字段（one_sentence/problem/method/data_and_evaluation/why_now/limitations）：
      数字必须逐字出现在**任一**授权 span（这些字段无逐字段 ref，见 numeric_check）。
    """
    validate_content("paper-brief", brief)  # 契约

    span_ids = {s.span_id for s in spans}
    contents = {s.span_id: s.content for s in spans}
    findings = brief.get("main_findings") or []
    for f in findings:
        ref = str(f.get("evidence_ref", ""))
        if ref not in span_ids:
            raise AnalysisError(
                f"evidence_ref {ref!r} not in authorized spans ({len(span_ids)} given) — fabrication rejected"
            )
    violations = check_findings(findings, contents)
    if not violations:
        limitations_text = " ".join(
            str(x.get("statement") if isinstance(x, dict) else x)
            for x in (brief.get("limitations") or [])
        )
        narrative = {
            "one_sentence": str(brief.get("one_sentence") or ""),
            "problem": str(brief.get("problem") or ""),
            "method": str(brief.get("method") or ""),
            "data_and_evaluation": str(brief.get("data_and_evaluation") or ""),
            "why_now": str(brief.get("why_now") or ""),
            "limitations": limitations_text,
        }
        violations = check_narrative_fields(narrative, contents)
    if violations:
        v = violations[0]
        raise AnalysisError(
            f"numeric check failed: number {v.number!r} not found in cited span {v.evidence_ref}: {v.statement!r}"
        )


class LlmAnalyzer:
    """与 rule_analyzer.analyze_paper 同签名：analyze(meta, spans) -> brief。"""

    def __init__(self, client: LlmClient):
        self._client = client
        self._prompt = PROMPT_PATH.read_text(encoding="utf-8")

    def analyze(self, meta: WorkMeta, spans: list[SpanRef]) -> dict:
        if not spans and not (meta.abstract or "").strip():
            raise AnalysisError(f"work {meta.work_id}: no material")
        selected = _select_spans(spans) or [SpanRef("abstract-p0", "Abstract", meta.abstract or "")]
        spans_payload = [
            {"id": s.span_id, "section": s.section, "quote": s.content[:1200]} for s in selected
        ]
        user_msg = (
            f"论文元数据：\n- 标题：{meta.title}\n- 同行评审状态：{meta.peer_review_status}\n"
            f"- 专题标签：{', '.join(meta.topics) or '无'}\n- DOI：{meta.canonical_doi or '无'}\n\n"
            f"证据段（授权材料，id 即引用锚点）：\n{json.dumps(spans_payload, ensure_ascii=False, indent=1)}"
        )

        repair_hint = ""
        for attempt in (1, 2):  # §17.3：一次结构修复机会
            raw = self._client.complete(self._prompt + repair_hint, user_msg)
            try:
                fields = _parse_jsonish(raw)
            except AnalysisError as exc:
                repair_hint = f"\n\n## 上次输出无效（{exc}）。重新输出：只有合法 JSON，数字必须逐字来自证据段。"
                continue
            brief = _build_brief(fields, meta)
            try:
                _post_validate(brief, selected)
            except AnalysisError as exc:
                repair_hint = f"\n\n## 上次输出被门禁拒绝（{exc}）。修正后重新输出完整 JSON。"
                continue
            return brief
        raise AnalysisError(
            "llm analyzer failed validation after repair attempt (dropped per §13.2)"
        )


def from_env() -> LlmAnalyzer | None:
    """按环境变量构造；未配置返回 None（调用方回退规则分析器）。"""
    import os

    key = os.environ.get("LLM_API_KEY")
    if not key:
        return None
    base = os.environ.get("LLM_BASE_URL", "https://api.deepseek.com")
    model = os.environ.get("LLM_MODEL", "deepseek-chat")
    return LlmAnalyzer(LlmClient(key, base, model))
