"""全文流水线（Epic D1–D5，设计文档 §14.1 fulltext_resolution 步骤）。

对"尚无可解析全文资产"的 work 执行：
  resolve（§8.1 OA-first）→ fulltext_assets 落库 → XML 解析 → evidence_spans 落库。

幂等：同一 (work, source_url, content_hash) 资产不重复；已有 parsed 资产的
work 不重跑；evidence spans 只在资产首次解析时写入。
降级显式：abstract_only 路径把摘要登记为唯一证据段（§8.3），分析层据此
明确标注"摘要级分析"。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..fulltext.epmc_xml import ParsedFulltext, abstract_as_paragraph, parse_epmc_fulltext
from ..fulltext.resolver import FulltextResolution, resolve_fulltext
from ..models import EvidenceSpan, FulltextAsset, Work
from ..sources.base import HttpTransport

log = structlog.get_logger("fulltext")

PARSER_NAME = "epmc-xml"
PARSER_VERSION = "epmc-fulltext-xml.v1"


@dataclass
class FulltextReport:
    considered: int = 0
    resolved_open_xml: int = 0
    resolved_open_pdf: int = 0
    degraded_abstract: int = 0
    spans_created: int = 0
    errors: list[str] = field(default_factory=list)


def _has_parsed_asset(session: Session, work_id: uuid.UUID) -> bool:
    asset = (
        session.execute(
            select(FulltextAsset).where(
                FulltextAsset.work_id == work_id,
                FulltextAsset.parse_status.in_(("parsed", "pending_parse", "abstract_only")),
            )
        )
        .scalars()
        .first()
    )
    return asset is not None


def _asset_exists(
    session: Session, work_id: uuid.UUID, source_url: str, content_hash: str | None
) -> bool:
    stmt = select(FulltextAsset.id).where(
        FulltextAsset.work_id == work_id, FulltextAsset.source_url == source_url
    )
    if content_hash:
        stmt = stmt.where(FulltextAsset.content_hash == content_hash)
    return session.execute(stmt).scalars().first() is not None


def _store_asset(
    session: Session,
    work_id: uuid.UUID,
    resolution: FulltextResolution,
    parse_status: str,
    parse_quality: Decimal | None,
    license_code: str | None,
) -> FulltextAsset:
    asset = FulltextAsset(
        work_id=work_id,
        source_url=resolution.source_url,
        access_type=resolution.access_type,
        license=license_code,
        content_type=resolution.content_type or "xml",
        storage_key=None,  # v1 不落对象存储；原始文件仅在开放许可下暂存解析
        content_hash=resolution.content_hash or "",
        parser_name=PARSER_NAME,
        parser_version=PARSER_VERSION,
        parse_status=parse_status,
        parse_quality=parse_quality,
    )
    session.add(asset)
    session.flush()
    return asset


def _store_spans(
    session: Session, work_id: uuid.UUID, asset_id: uuid.UUID, parsed: ParsedFulltext
) -> int:
    for para in parsed.paragraphs:
        session.add(
            EvidenceSpan(
                work_id=work_id,
                source_asset_id=asset_id,
                section=para.section_title or para.sec_type,
                page=None,
                paragraph_index=para.paragraph_index,
                content=para.text,
                content_kind="quote",
                content_hash=para.content_hash,
            )
        )
    return len(parsed.paragraphs)


def process_work(
    session: Session,
    work: Work,
    transport: HttpTransport,
    unpaywall_email: str,
) -> tuple[str, int]:
    """单 work 解析+落库。返回 (outcome, spans_created)。outcome ∈
    open_xml | open_pdf | abstract | skipped。"""
    if _has_parsed_asset(session, work.id):
        return "skipped", 0

    resolution = resolve_fulltext(
        pmcid=work.pmcid,
        doi=work.canonical_doi,
        abstract=work.abstract,
        transport=transport,
        unpaywall_email=unpaywall_email,
    )

    if resolution.origin == "epmc_xml":
        parsed = parse_epmc_fulltext(resolution.raw_text or "")
        license_code = parsed.license or resolution.license
        if not license_code:
            # §8.3：许可不明 → 只存解析产物，不视为错误（原文不永久保存）
            log.info("fulltext.unknown_license", work_id=str(work.id))
        if _asset_exists(session, work.id, resolution.source_url, resolution.content_hash):
            return "skipped", 0
        asset = _store_asset(
            session, work.id, resolution, "parsed", Decimal(str(parsed.parse_quality)), license_code
        )
        spans = _store_spans(session, work.id, asset.id, parsed)
        # 许可回填到 resolution 记录（溯源）
        return "open_xml", spans

    if resolution.origin == "unpaywall":
        if _asset_exists(session, work.id, resolution.source_url, None):
            return "skipped", 0
        _store_asset(session, work.id, resolution, "pending_parse", None, resolution.license)
        # PDF 无 GROBID 前：分析降级摘要级 —— 摘要也登记证据段（若无）
        spans = _ensure_abstract_span(session, work)
        return "open_pdf", spans

    # abstract 降级路径
    spans = _ensure_abstract_span(session, work, force_asset=True, resolution=resolution)
    return "abstract", spans


def _ensure_abstract_span(
    session: Session,
    work: Work,
    force_asset: bool = False,
    resolution: FulltextResolution | None = None,
) -> int:
    """摘要证据段：abstract_only 与 pending_parse 共用（§8.3 降级表）。"""
    existing = (
        session.execute(
            select(EvidenceSpan.id).where(
                EvidenceSpan.work_id == work.id, EvidenceSpan.section == "Abstract"
            )
        )
        .scalars()
        .first()
    )
    if existing and not force_asset:
        return 0
    if not (work.abstract or "").strip():
        return 0

    if force_asset and not existing:
        asset = (
            session.execute(
                select(FulltextAsset).where(
                    FulltextAsset.work_id == work.id, FulltextAsset.access_type == "abstract_only"
                )
            )
            .scalars()
            .first()
        )
        if asset is None and resolution is not None:
            asset = _store_asset(session, work.id, resolution, "abstract_only", None, None)

    asset_row = (
        session.execute(select(FulltextAsset).where(FulltextAsset.work_id == work.id))
        .scalars()
        .first()
    )
    if asset_row is None:
        return 0
    if existing:
        return 0
    para = abstract_as_paragraph(work.abstract or "")
    session.add(
        EvidenceSpan(
            work_id=work.id,
            source_asset_id=asset_row.id,
            section="Abstract",
            paragraph_index=0,
            content=para.text,
            content_kind="quote",
            content_hash=para.content_hash,
        )
    )
    return 1


def run_fulltext_pipeline(
    session_factory: sessionmaker[Session],
    transport: HttpTransport,
    unpaywall_email: str,
    limit: int = 100,
    run_id: str | None = None,
) -> FulltextReport:
    report = FulltextReport()
    with session_factory() as session:
        works = session.execute(select(Work).order_by(Work.created_at).limit(limit)).scalars().all()
        pending_ids = [w.id for w in works]
        report.considered = len(pending_ids)

    for work_id in pending_ids:
        with session_factory() as session:
            work = session.get(Work, work_id)
            if work is None:  # pragma: no cover
                continue
            try:
                outcome, spans = process_work(session, work, transport, unpaywall_email)
            except Exception as exc:  # noqa: BLE001 - 单篇失败不阻塞整批（§13.2）
                report.errors.append(f"{work_id}: {exc}"[:300])
                log.error(
                    "fulltext.item_failed", work_id=str(work_id), error=str(exc), run_id=run_id
                )
                continue
            session.commit()
        match outcome:
            case "open_xml":
                report.resolved_open_xml += 1
            case "open_pdf":
                report.resolved_open_pdf += 1
            case "abstract":
                report.degraded_abstract += 1
        report.spans_created += spans
        log.info("fulltext.item", work_id=str(work_id), outcome=outcome, spans=spans, run_id=run_id)

    log.info(
        "fulltext.done",
        considered=report.considered,
        xml=report.resolved_open_xml,
        pdf=report.resolved_open_pdf,
        abstract=report.degraded_abstract,
        spans=report.spans_created,
        run_id=run_id,
    )
    return report
