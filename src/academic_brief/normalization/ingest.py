"""幂等入库服务（Epic B5/B6/B7 的确定性内核，设计文档 §7）。

职责：
- source_record 幂等 upsert（source_id + external_id 唯一）；
- work 匹配（§7.1 优先级：DOI > 外部 ID > 标题+一作+年份）；
- 命中已有 work 时只**补缺**标识符/字段，绝不破坏性覆盖（§7.2 合并可撤销）；
- 预印本—正式论文关联（work_versions，relation=preprint_of）：bioRxiv 的
  published_doi 与后来入库的正式论文 DOI 汇合时建边。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

import structlog
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import SourceRecord, Work, WorkVersion
from .identity import dedup_priority

log = structlog.get_logger("ingest")


@dataclass
class IngestStats:
    created: int = 0
    matched: int = 0
    source_records_written: int = 0
    links_created: int = 0
    fields_filled: list[str] = field(default_factory=list)


def _payload_hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def match_existing(session: Session, norm: dict, payload: dict | None = None) -> Work | None:
    """按 §7.1 优先级查重。payload 用于类型判断（preprint/article，§7.2）。"""
    _incoming_is_preprint = bool((payload or {}).get("is_preprint")) or (
        (payload or {}).get("work_type") == "preprint"
    )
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
    if norm["title_key"] and norm["first_author_lower"] and norm["year"]:
        # §7.1 三级：标准化标题 + 一作 + 年份 三者同时命中才算（缺一不合并——
        # Splam 案例证明同名不同年 = 预印本/正式版，应保留两个版本 §7.2）
        title_key_sql = func.regexp_replace(
            func.lower(func.regexp_replace(Work.title, r"[^\w\s]", "", "g")), r"\s+", " ", "g"
        )
        candidates = (
            session.execute(select(Work).where(title_key_sql == norm["title_key"])).scalars().all()
        )
        incoming_is_preprint = bool(_incoming_is_preprint)
        for c in candidates:
            first = (c.authors or [{}])[0].get("display_name", "").strip().lower()
            if first != norm["first_author_lower"] or _work_year(c) != norm["year"]:
                continue
            # §7.2：预印本与正式论文保留两个版本（由 work_versions 关联），
            # 不做实体合并 —— 类型冲突或双 DOI 不同都视为不同版本
            if (c.work_type == "preprint") != incoming_is_preprint:
                continue
            if (
                norm["canonical_doi"]
                and c.canonical_doi
                and norm["canonical_doi"] != c.canonical_doi
            ):
                continue
            return c
    return None


def _work_year(work: Work) -> str | None:
    dates = work.dates or {}
    for key in ("published_online_at", "preprint_date", "issue_date"):
        v = dates.get(key)
        if v:
            return str(v)[:4]
    return None


_FILLABLE_IDENTIFIERS = ("canonical_doi", "pmid", "pmcid", "arxiv_id", "openalex_id")
_FILLABLE_FIELDS = ("abstract", "language")


def _fill_missing(work: Work, payload: dict, dates: dict) -> list[str]:
    """只补缺、不覆盖；记录补了什么（审计）。"""
    filled: list[str] = []
    for key in _FILLABLE_IDENTIFIERS:
        val = payload.get(key)
        if val and getattr(work, key) is None:
            setattr(work, key, val)
            filled.append(key)
    for key in _FILLABLE_FIELDS:
        val = payload.get(key)
        if val and getattr(work, key) is None:
            setattr(work, key, val)
            filled.append(key)
    work_dates = dict(work.dates or {})
    for k, v in dates.items():
        if v is not None and not work_dates.get(k):
            work_dates[k] = v
            filled.append(f"dates.{k}")
    if filled:
        work.dates = work_dates
    # 更严谨的 peer_review_status：unknown → 有信息则升级
    if (
        payload.get("peer_review_status") == "peer_reviewed"
        and work.peer_review_status == "unknown"
    ):
        work.peer_review_status = "peer_reviewed"
        filled.append("peer_review_status")
    return filled


def _payload_to_work(payload: dict) -> Work:
    norm = dedup_priority(payload)
    peer = "preprint" if payload.get("is_preprint") else "unknown"
    if payload.get("peer_review_status") == "peer_reviewed":
        peer = "peer_reviewed"
    work_type = payload.get("work_type") or (
        "preprint" if payload.get("is_preprint") else "article"
    )
    return Work(
        canonical_doi=norm["canonical_doi"] or payload.get("doi"),
        pmid=norm["pmid"],
        pmcid=norm["pmcid"],
        arxiv_id=norm["arxiv_id"],
        title=norm["title"] or "(untitled)",
        abstract=payload.get("abstract"),
        authors=payload.get("authors") or [],
        venue=payload.get("venue") or {},
        work_type=work_type,
        peer_review_status=peer,
        dates=payload.get("dates") or {},
        language=payload.get("language"),
    )


def _link_preprint_versions(
    session: Session, work: Work, payload: dict, stats: IngestStats
) -> None:
    """B7：处理 published_doi（本记录是预印本）与反向（本记录是正式版）。

    - 预印本侧：published_doi 指向的正式 work 若已在库 → 建边；
    - 正式版侧：查有没有 source_record 的 published_doi == 本 work DOI → 建边。
    """
    published_doi = payload.get("published_doi")
    if published_doi:
        formal = session.execute(
            select(Work).where(Work.canonical_doi == published_doi.lower())
        ).scalar_one_or_none()
        if formal and formal.id != work.id:
            _create_version_edge(session, work, formal, stats)

    if work.canonical_doi:
        pending = (
            session.execute(
                select(SourceRecord).where(
                    SourceRecord.raw_payload["published_doi"].as_string() == work.canonical_doi
                )
            )
            .scalars()
            .all()
        )
        for sr in pending:
            preprint = sr.work
            if preprint is not None and preprint.id != work.id:
                _create_version_edge(session, preprint, work, stats)


def _create_version_edge(
    session: Session, preprint: Work, formal: Work, stats: IngestStats
) -> None:
    exists = session.execute(
        select(WorkVersion).where(
            WorkVersion.work_id == preprint.id,
            WorkVersion.related_work_id == formal.id,
            WorkVersion.relation == "preprint_of",
        )
    ).scalar_one_or_none()
    if exists:
        return
    session.add(
        WorkVersion(
            work_id=preprint.id,
            related_work_id=formal.id,
            relation="preprint_of",
            confidence=1.0,
            merge_reason="bioRxiv published_doi 与正式版 DOI 汇合（确定性规则）",
            created_by="rule",
        )
    )
    stats.links_created += 1
    log.info("ingest.link_created", preprint=str(preprint.id), formal=str(formal.id))


def ingest_raw(
    session: Session,
    source_id: str,
    external_id: str,
    payload: dict,
    parser_version: str = "unknown.v0",
    run_id: str | None = None,
) -> tuple[Work, bool, IngestStats]:
    """单条幂等入库。返回 (work, created, stats)。重跑不产生新记录。

    payload 为适配器解析后的规范候选字段（含 title/doi/... 与来源特有键）。
    """
    stats = IngestStats()
    # B5 统一 ID 解析入口：适配器可能给 "doi" 或 "canonical_doi"，
    # 在这里统一成一个键，dedup_priority 只认 canonical_doi。
    payload = dict(payload)
    if not payload.get("canonical_doi") and payload.get("doi"):
        payload["canonical_doi"] = payload["doi"]
    norm = dedup_priority(payload)
    if not norm["title"] and not (norm["canonical_doi"] or payload.get("doi")):
        raise ValueError(f"{source_id}/{external_id}: no title and no doi — refuse to ingest")

    existing_sr = session.execute(
        select(SourceRecord).where(
            SourceRecord.source_id == source_id, SourceRecord.external_id == external_id
        )
    ).scalar_one_or_none()

    work = match_existing(session, norm, payload)
    created = False
    if work is None:
        work = _payload_to_work(payload)
        session.add(work)
        session.flush()
        created = True
        stats.created += 1
    else:
        stats.matched += 1
        filled = _fill_missing(work, payload, payload.get("dates") or {})
        stats.fields_filled.extend(f"{source_id}:{f}" for f in filled)

    if existing_sr is None:
        session.add(
            SourceRecord(
                source_id=source_id,
                external_id=external_id,
                work_id=work.id,
                raw_payload=payload,
                response_hash=_payload_hash(payload),
                parser_version=parser_version,
            )
        )
        stats.source_records_written += 1
    elif existing_sr.work_id is None:
        existing_sr.work_id = work.id

    _link_preprint_versions(session, work, payload, stats)
    log.info(
        "ingest.item",
        source=source_id,
        external=external_id,
        work_id=str(work.id),
        created=created,
        run_id=run_id,
    )
    return work, created, stats


def ingest_batch(
    session: Session,
    batch_items: list[tuple[str, str, dict]],  # (source_id, external_id, payload)
    parser_version: str,
    run_id: str | None = None,
) -> IngestStats:
    total = IngestStats()
    for source_id, external_id, payload in batch_items:
        _w, _created, stats = ingest_raw(
            session, source_id, external_id, payload, parser_version, run_id
        )
        total.created += stats.created
        total.matched += stats.matched
        total.source_records_written += stats.source_records_written
        total.links_created += stats.links_created
        total.fields_filled.extend(stats.fields_filled)
    return total


def now_utc() -> datetime:
    return datetime.now(UTC)
