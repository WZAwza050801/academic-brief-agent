"""Phase 0 验收流水线（设计文档 §21 Phase 0、§26 第 4 件事）。

固定夹具 → 发现入库（幂等去重）→ 模拟分析 PaperBrief → 门禁校验
→ 组装 Digest → 渲染 HTML。

原则（§3.1）：失败显式——schema 不合法、门禁不过，都抛异常并把 digest 状态置为
cancelled，绝不带病渲染。
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import structlog
from sqlalchemy import func, select

from ..config import Settings, load_settings
from ..db import make_engine, make_session_factory, session_scope
from ..models import DeliveryAttempt, Digest, DigestItem, SourceRecord, Work, make_idempotency_key
from ..normalization.identity import dedup_priority
from ..rendering.html import HtmlRenderer
from ..schemas.validation import validate_content

log = structlog.get_logger("phase0")

TOPIC_LABELS = {
    "ai_rna_splicing": "AI for RNA Splicing",
    "medical_imaging_cv": "医学影像与计算机视觉",
}


@dataclass
class PipelineResult:
    work_id: str
    digest_id: str
    html_path: Path
    works_count: int


# ---------- 1. 发现与幂等入库 ----------


def _match_existing(session, norm: dict) -> Work | None:
    """按 §7.1 优先级查重：DOI → 外部 ID → 标题+一作+年份。"""
    if norm["canonical_doi"]:
        w = session.execute(
            select(Work).where(Work.canonical_doi == norm["canonical_doi"])
        ).scalar_one_or_none()
        if w:
            return w
    for col, val in (
        (Work.pmid, norm["pmid"]),
        (Work.pmcid, norm["pmcid"]),
        (Work.arxiv_id, norm["arxiv_id"]),
    ):
        if val:
            w = session.execute(select(Work).where(col == val)).scalar_one_or_none()
            if w:
                return w
    if norm["title_key"]:
        key = norm["title_key"]
        candidates = (
            session.execute(select(Work).where(func.lower(Work.title) == key)).scalars().all()
        )
        for c in candidates:
            first = (c.authors or [{}])[0].get("display_name", "").lower()
            if first and first == norm["first_author_lower"]:
                return c
    return None


def ingest_source_record(session, source_id: str, external_id: str, raw_payload: dict) -> Work:
    """幂等入库：重跑不产生新 work/source_record（§21 验收：重跑不增加重复记录）。"""
    existing_sr = session.execute(
        select(SourceRecord).where(
            SourceRecord.source_id == source_id, SourceRecord.external_id == external_id
        )
    ).scalar_one_or_none()

    norm = dedup_priority(raw_payload)
    if not norm["title"]:
        raise ValueError(f"source record {source_id}/{external_id} has no title")

    work = _match_existing(session, norm)
    created = False
    if work is None:
        work = Work(
            canonical_doi=norm["canonical_doi"],
            pmid=norm["pmid"],
            pmcid=norm["pmcid"],
            arxiv_id=norm["arxiv_id"],
            title=norm["title"],
            abstract=raw_payload.get("abstract"),
            authors=raw_payload.get("authors") or [],
            venue=raw_payload.get("venue") or {},
            work_type=raw_payload.get("work_type", "article"),
            peer_review_status=raw_payload.get("peer_review_status", "unknown"),
            dates=raw_payload.get("dates") or {},
            language=raw_payload.get("language"),
        )
        session.add(work)
        session.flush()
        created = True

    if existing_sr is None:
        response_hash = hashlib.sha256(
            json.dumps(raw_payload, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        session.add(
            SourceRecord(
                source_id=source_id,
                external_id=external_id,
                work_id=work.id,
                raw_payload=raw_payload,
                response_hash=response_hash,
                parser_version="phase0.v0",
            )
        )
    elif existing_sr.work_id is None:
        existing_sr.work_id = work.id

    log.info(
        "ingest", source=source_id, external=external_id, work_id=str(work.id), created=created
    )
    return work


# ---------- 2. 模拟分析（Epic E3 换成真实 Agent 前的占位） ----------


def simulate_paper_brief(work: Work, run_id: str) -> dict:
    """从规范实体生成 PaperBrief。Phase 0 是确定性模拟；结构必须过契约。"""
    brief = {
        "paper_id": str(work.id),
        "title": work.title,
        "title_zh": None,
        "publication_status": work.peer_review_status,
        "topics": ["ai_rna_splicing"],
        "one_sentence": f"（模拟分析）该工作提出 {work.title.split(':')[0] if ':' in work.title else work.title}。",
        "why_now": "（模拟）在线发表时间在覆盖窗口内。",
        "problem": "（模拟）研究问题占位——真实分析在 Epic E3 接入。",
        "method": "（模拟）方法主线占位。",
        "data_and_evaluation": "（模拟）数据与评测占位。",
        "main_findings": [],
        "limitations": ["（模拟）尚未接入全文解析，分析基于元数据。"],
        "community_signals": [],
        "confidence": "low",
        "evidence_refs": [],
        "links": {
            "doi_url": f"https://doi.org/{work.canonical_doi}" if work.canonical_doi else None,
            "pdf_url": None,
            "code_url": None,
            "dataset_url": None,
        },
    }
    # 分析输出先过自身契约（§13.1 第一项）
    validate_content("paper-brief", brief)
    return brief


# ---------- 3. 组装 + 门禁 + 渲染 ----------


def assemble_digest(briefs: list[tuple[Work, dict, str]], settings: Settings, run_id: str) -> dict:
    """把 (work, brief, tier) 组装为 daily digest 对象并过契约。"""
    now = datetime.now(UTC)
    window_from = now - timedelta(days=1)
    digest = {
        "digest_id": str(uuid.uuid4()),
        "digest_type": "daily",
        "generated_at": now.isoformat(),
        "coverage_window": {"from": window_from.isoformat(), "to": now.isoformat()},
        "situation_summary": "今日一句话态势（模拟）：发现 1 篇 RNA splicing 相关工作。",
        "topic_sections": [
            {
                "topic_id": "ai_rna_splicing",
                "title": TOPIC_LABELS["ai_rna_splicing"],
                "entries": [],
                "trend_note": None,
            }
        ],
        "items": [
            {
                "paper_brief": brief,
                "tier": tier,
                "reason_selected": "（模拟）覆盖窗口内 DOI 命中专题词表。",
            }
            for _work, brief, tier in briefs
        ],
        "rising_community_items": [],
        "provenance": settings.provenance,
        "auto_generated_notice": (
            "本快报由自动系统基于公开学术来源生成，可能存在遗漏；预印本内容未经同行评审。"
            "发现错误请通过反馈入口报告。"
        ),
    }
    validate_content("digest", digest)
    return digest


def quality_gate(digest: dict) -> None:
    """发布硬门禁子集（§13.1）：契约通过 + 每条 item 的 brief 已过契约 + 幂等可建键。"""
    problems: list[str] = []
    for item in digest["items"]:
        brief = item["paper_brief"]
        try:
            validate_content("paper-brief", brief)
        except Exception as exc:  # noqa: BLE001 - 门禁收集所有问题后统一拒绝
            problems.append(str(exc))
        if item.get("tier") not in ("featured", "topic", "scan"):
            problems.append(f"invalid tier: {item.get('tier')}")
    if problems:
        raise RuntimeError(f"quality gate rejected: {problems}")


def run_phase0(
    fixture_path: Path | None = None, settings: Settings | None = None
) -> PipelineResult:
    s = settings or load_settings()
    fixture = json.loads(
        (fixture_path or (s.repo_root / "tests" / "golden" / "paper_fixture.json")).read_text(
            encoding="utf-8"
        )
    )
    expected = fixture["expected"]

    engine = make_engine(s)
    factory = make_session_factory(engine)

    from ..observability.logging import configure_logging, run_context

    configure_logging()
    with run_context() as run_id:
        # 发现 + 归一 + 去重
        with session_scope(factory) as session:
            works: list[Work] = []
            for rec in fixture["source_batch"]:
                works.append(
                    ingest_source_record(
                        session, rec["source_id"], rec["external_id"], rec["raw_payload"]
                    )
                )
            works_count = len({str(w.id) for w in works})
            if works_count != expected["works_count"]:
                raise RuntimeError(
                    f"dedup check failed: expected {expected['works_count']} work(s), got {works_count}"
                )
            work = works[0]
            assert work.canonical_doi == expected["canonical_doi"], "DOI 归一失败"
            work_id = str(work.id)

        # 分析 + 组装 + 门禁
        with session_scope(factory) as session:
            work_ref = session.get(Work, uuid.UUID(work_id))
            if work_ref is None:
                raise RuntimeError(f"work {work_id} disappeared mid-run")
            brief = simulate_paper_brief(work_ref, run_id)
            digest_obj = assemble_digest([(work_ref, brief, "featured")], s, run_id)
            quality_gate(digest_obj)

            digest_row = Digest(
                id=uuid.UUID(digest_obj["digest_id"]),
                digest_type="daily",
                status="gated",
                coverage_from=datetime.fromisoformat(digest_obj["coverage_window"]["from"]),
                coverage_to=datetime.fromisoformat(digest_obj["coverage_window"]["to"]),
                payload=digest_obj,
                template_version=s.provenance["template_version"],
                prompt_versions=s.provenance["prompt_versions"],
                model_versions=s.provenance["model_versions"],
                run_id=uuid.UUID(run_id),
            )
            session.add(digest_row)
            session.add(
                DigestItem(
                    digest_id=digest_row.id,
                    work_id=work_ref.id,
                    tier="featured",
                    reason_selected="（模拟）覆盖窗口内 DOI 命中专题词表。",
                    paper_brief=brief,
                )
            )
            session.add(
                DeliveryAttempt(
                    digest_id=digest_row.id,
                    channel="html",
                    destination=str(s.output_dir),
                    idempotency_key=make_idempotency_key(
                        digest_obj["digest_id"],
                        "html",
                        str(s.output_dir),
                        s.provenance["template_version"],
                    ),
                    status="pending",
                )
            )

        # 渲染（门禁已过才走到这里）
        renderer = HtmlRenderer(s)
        out = s.output_dir / "phase0_daily.html"
        renderer.write_daily(digest_obj, out)
        log.info("phase0.rendered", path=str(out))

    return PipelineResult(
        work_id=work_id, digest_id=digest_obj["digest_id"], html_path=out, works_count=works_count
    )


if __name__ == "__main__":
    result = run_phase0()
    print(f"OK work={result.work_id} digest={result.digest_id} html={result.html_path}")
