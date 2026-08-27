"""发现工作流集成测试（§21 Phase 1 验收）：

1. 固定夹具重跑 → 同一规范结果，不增重复记录；
2. 单来源故障隔离 → 其他来源照常入库，source_state 记录失败；
3. 跨源合并 → PubMed PMID 与 Crossref/OpenAlex DOI 汇合成同一 work；
4. 预印本—正式论文关联 → bioRxiv published_doi 建出 work_versions 边。
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from academic_brief.config import load_settings
from academic_brief.models import SourceState, Work, WorkVersion
from academic_brief.normalization.ingest import ingest_raw
from academic_brief.sources.arxiv import ArxivAdapter
from academic_brief.sources.base import StaticTransport
from academic_brief.sources.biorxiv import BiorxivAdapter
from academic_brief.sources.enrichers import CrossrefEnricher, OpenAlexEnricher
from academic_brief.sources.europepmc import EuropePmcAdapter
from academic_brief.sources.pubmed import PubMedAdapter
from academic_brief.workflows.discovery import run_discovery
from academic_brief.workflows.enrichment import run_enrichment

pytestmark = pytest.mark.integration

FIX = Path(load_settings().repo_root) / "tests" / "fixtures" / "sources"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def make_factory():
    engine = create_engine(load_settings().db_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


def all_adapters(transport_overrides: dict[str, str] | None = None):
    mapping = transport_overrides or {
        "esearch.fcgi": fixture("pubmed_esearch.json"),
        "efetch.fcgi": fixture("pubmed_efetch.xml"),
        "ebi.ac.uk": fixture("europepmc_search.json"),
        "export.arxiv.org": fixture("arxiv_query.xml"),
        "api.biorxiv.org/details": fixture("biorxiv_details.json"),
    }
    transport = StaticTransport(mapping)
    return [
        PubMedAdapter(transport, query='"splice site" AND "deep learning"'),
        EuropePmcAdapter(transport, query='"splice site" AND "deep learning"'),
        ArxivAdapter(transport, search_query='all:"splice"'),
        BiorxivAdapter(transport),
    ]


class FailingAdapter:
    """永远失败的来源：验证故障隔离。"""

    source_id = "broken_source"
    parser_version = "test.v0"

    def discover(self, cursor):
        raise RuntimeError("simulated source outage")

    def healthcheck(self) -> bool:
        return False


def test_discovery_idempotent(clean_db):
    factory = make_factory()

    report1 = run_discovery(factory, all_adapters(), run_id=str(uuid.uuid4()))
    assert report1.ok_sources == ["pubmed", "europe_pmc", "arxiv", "biorxiv"]
    assert report1.failed_sources == []
    from academic_brief.models import SourceRecord

    with factory() as s:
        n_works_1 = len(s.execute(select(Work)).scalars().all())
        n_source_records_1 = len(s.execute(select(SourceRecord)).scalars().all())

    # 重跑：夹具相同 → works/source_records 不得增长（验收 2）
    report2 = run_discovery(factory, all_adapters(), run_id=str(uuid.uuid4()))
    with factory() as s:
        n_works_2 = len(s.execute(select(Work)).scalars().all())
        n_source_records_2 = len(s.execute(select(SourceRecord)).scalars().all())
    assert n_works_2 == n_works_1
    assert n_source_records_2 == n_source_records_1
    assert report2.stats.created == 0, "second run must not create works"

    # 游标已写入
    with factory() as s:
        states = {st.source_id: st for st in s.execute(select(SourceState)).scalars().all()}
        for sid in ("pubmed", "europe_pmc", "arxiv", "biorxiv"):
            assert states[sid].cursor, f"{sid} cursor not set"
            assert states[sid].consecutive_failures == 0


def test_source_fault_isolation(clean_db):
    factory = make_factory()
    adapters = all_adapters() + [FailingAdapter()]
    report = run_discovery(factory, adapters, run_id=str(uuid.uuid4()))

    assert report.failed_sources == ["broken_source"]
    assert set(report.ok_sources) == {"pubmed", "europe_pmc", "arxiv", "biorxiv"}
    with factory() as s:
        state = s.get(SourceState, "broken_source")
        assert state.consecutive_failures == 1
        assert "simulated source outage" in (state.last_error or "")
        assert state.cursor is None  # 失败来源不推进游标
        # 其他来源正常入库
        assert len(s.execute(select(Work)).scalars().all()) > 0


def test_cross_source_merge_and_enrichment(clean_db):
    """PubMed(PMID 36203144) + Crossref/OpenAlex(DOI 10.1186/s12859-022-04971-w)
    必须汇合成同一个 work，enrichment 只补缺不建重复。"""
    factory = make_factory()

    run_discovery(factory, all_adapters(), run_id=str(uuid.uuid4()))
    from academic_brief.models import SourceRecord

    with factory() as s:
        ensemble = s.execute(select(Work).where(Work.pmid == "36203144")).scalar_one()

    enrich_transport = StaticTransport(
        {
            "works/10.1186/s12859-022-04971-w": fixture("crossref_work_doi.json"),
            "works/doi:10.1186/s12859-022-04971-w": fixture("openalex_work_doi.json"),
        }
    )
    enrichers = [CrossrefEnricher(enrich_transport), OpenAlexEnricher(enrich_transport)]
    report = run_enrichment(factory, enrichers, limit=50, run_id=str(uuid.uuid4()))
    assert report.errors == []

    with factory() as s:
        by_doi = s.execute(
            select(Work).where(Work.canonical_doi == "10.1186/s12859-022-04971-w")
        ).scalar_one_or_none()
        # 关键断言：DOI 侧与 PMID 侧是同一个 work
        assert by_doi is not None
        assert str(by_doi.id) == str(ensemble.id)
        assert by_doi.openalex_id, "openalex_id should be filled by enrichment"
        # 两个来源的 source_record 都挂在同一 work 上
        src_ids = {
            sr.source_id
            for sr in s.execute(
                select(SourceRecord).where(SourceRecord.work_id == ensemble.id)
            ).scalars()
        }
        assert "pubmed" in src_ids
        assert "crossref" in src_ids or "openalex" in src_ids


def test_preprint_formal_linking(clean_db):
    """bioRxiv published_doi 与正式版 DOI 汇合 → work_versions(preprint_of)。"""
    factory = make_factory()

    with factory() as s:
        # 先入预印本（published_doi 指向尚未入库的正式版）
        preprint, _, _ = ingest_raw(
            s,
            "biorxiv",
            "10.1101/fake.2026",
            {
                "doi": "10.1101/fake.2026",
                "title": "A preprint that later got published",
                "authors": [{"display_name": "Alice Author"}],
                "dates": {"preprint_date": "2026-01-10"},
                "is_preprint": True,
                "published_doi": "10.9999/formal-target",
            },
            parser_version="test.v0",
        )
        s.commit()
        preprint_id = preprint.id
        assert s.execute(select(WorkVersion)).scalars().all() == [], (
            "link must not exist before formal version arrives"
        )

        # 正式版入库 → 建边
        formal, _, stats = ingest_raw(
            s,
            "europe_pmc",
            "99999999",
            {
                "pmid": "99999999",
                "doi": "10.9999/formal-target",
                "title": "A preprint that later got published",
                "authors": [{"display_name": "Alice Author"}],
                "venue": {"name": "BMC Bioinformatics"},
                "dates": {"published_online_at": "2026-02-01"},
                "peer_review_status": "peer_reviewed",
            },
            parser_version="test.v0",
        )
        s.commit()
        assert stats.links_created == 1

        edge = s.execute(
            select(WorkVersion).where(
                WorkVersion.work_id == preprint_id,
                WorkVersion.related_work_id == formal.id,
                WorkVersion.relation == "preprint_of",
            )
        ).scalar_one_or_none()
        assert edge is not None
        assert edge.created_by == "rule"

        # 幂等：重放同样的正式版不建第二条边
        ingest_raw(
            s,
            "europe_pmc",
            "99999999",
            {
                "pmid": "99999999",
                "doi": "10.9999/formal-target",
                "title": "A preprint that later got published",
                "authors": [{"display_name": "Alice Author"}],
                "dates": {"published_online_at": "2026-02-01"},
            },
            parser_version="test.v0",
        )
        s.commit()
        edges = (
            s.execute(select(WorkVersion).where(WorkVersion.work_id == preprint_id)).scalars().all()
        )
        assert len(edges) == 1
