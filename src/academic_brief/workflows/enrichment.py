"""元数据补全工作流（Epic B4，设计文档 §14.1 metadata_enrichment 步骤）。

对"有 DOI 但 venue/日期不全"的 work 逐个补全：Crossref 优先（期刊信息权威），
OpenAlex 兜底（PMID/OpenAlex ID 关联）。命中已有 work 只补缺，不建重复。
Enricher 故障同样隔离：单个 DOI 失败跳过该篇，不阻塞整批（§13.2）。
"""

from __future__ import annotations

from dataclasses import dataclass, field

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..models import Work
from ..normalization.ingest import ingest_raw

log = structlog.get_logger("enrichment")


@dataclass
class EnrichmentReport:
    candidates: int = 0
    enriched: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)


def _needs_enrichment(work: Work) -> bool:
    venue = work.venue or {}
    dates = work.dates or {}
    has_journal = bool(venue.get("name"))
    has_online_date = bool(dates.get("published_online_at") or dates.get("preprint_date"))
    # OpenAlex 是 ID 映射来源：缺 openalex_id 本身就值得补（Epic B4）
    return bool(work.canonical_doi) and (
        not has_journal or not has_online_date or not work.openalex_id
    )


def run_enrichment(
    session_factory: sessionmaker[Session],
    enrichers: list,
    limit: int = 50,
    run_id: str | None = None,
) -> EnrichmentReport:
    report = EnrichmentReport()

    with session_factory() as session:
        works = (
            session.execute(select(Work).order_by(Work.created_at).limit(limit * 3)).scalars().all()
        )
        candidates = [w for w in works if _needs_enrichment(w)][:limit]
    report.candidates = len(candidates)

    for work in candidates:
        doi = work.canonical_doi
        enriched_any = False
        for enricher in enrichers:
            try:
                payload = enricher.enrich_by_doi(doi)
            except Exception as exc:  # noqa: BLE001 - 单篇失败跳过，不阻塞整批
                report.errors.append(f"{enricher.source_id}/{doi}: {exc}"[:300])
                log.warning(
                    "enrichment.source_error", source=enricher.source_id, doi=doi, error=str(exc)
                )
                continue
            if payload is None:
                continue
            with session_factory() as session:
                fresh = session.get(Work, work.id)
                if fresh is None:  # pragma: no cover - 并发下被删的极端情况
                    continue
                _w, _created, stats = ingest_raw(
                    session,
                    enricher.source_id,
                    f"doi:{doi}",
                    payload,
                    parser_version=enricher.parser_version,
                    run_id=run_id,
                )
                session.commit()
            if stats.fields_filled or stats.created:
                enriched_any = True
        if enriched_any:
            report.enriched += 1
        else:
            report.skipped += 1
        log.info("enrichment.item", doi=doi, enriched=enriched_any, run_id=run_id)

    return report
