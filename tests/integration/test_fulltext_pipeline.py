"""全文流水线集成（§21 Phase 3 验收方向：证据可跳回 + 降级显式 + 幂等）。"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from academic_brief.config import load_settings
from academic_brief.models import EvidenceSpan, FulltextAsset, Work
from academic_brief.normalization.ingest import ingest_raw
from academic_brief.sources.base import StaticTransport
from academic_brief.workflows.fulltext_pipeline import run_fulltext_pipeline

pytestmark = pytest.mark.integration

FIX = Path(load_settings().repo_root) / "tests" / "fixtures" / "fulltext"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def make_factory():
    engine = create_engine(load_settings().db_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


def make_transport() -> StaticTransport:
    return StaticTransport(
        {
            "fullTextXML": fixture("epmc_fulltext_pmc9535948.xml"),
            "api.unpaywall.org/v2/10.1016": fixture("unpaywall_closed.json"),
            "api.unpaywall.org": fixture("unpaywall_oa.json"),
        }
    )


def _ingest_three_archetypes(factory):
    """三种代表形态：OA-XML（有 PMCID）/ OA-PDF（无 PMCID 有 DOI）/ 闭源（只有摘要）。"""
    with factory() as s:
        w1, _, _ = ingest_raw(
            s,
            "pubmed",
            "36203144",
            {
                "pmid": "36203144",
                "pmcid": "PMC9535948",
                "doi": "10.1186/s12859-022-04971-w",
                "title": "EnsembleSplice: ensemble deep learning model for splice site prediction",
                "abstract": "An ensemble approach for donor and acceptor splice site prediction.",
                "authors": [{"display_name": "Bilal Ahmed"}],
                "venue": {"name": "BMC Bioinformatics"},
                "dates": {"published_online_at": "2022-10-06"},
            },
            parser_version="test.v0",
        )
        w2, _, _ = ingest_raw(
            s,
            "arxiv",
            "2601.00001v1",
            {
                "arxiv_id": "2601.00001v1",
                "doi": None,
                "title": "A preprint with no pmcid",
                "abstract": "Preprint abstract about segmentation.",
                "authors": [{"display_name": "Carol Ng"}],
                "dates": {"preprint_date": "2026-01-02"},
                "is_preprint": True,
            },
            parser_version="test.v0",
        )
        w3, _, _ = ingest_raw(
            s,
            "europe_pmc",
            "42",
            {
                "pmid": "42",
                "doi": "10.1016/j.cell.2025.01.023",
                "title": "A closed-access paper",
                "abstract": "Paywalled paper abstract.",
                "authors": [{"display_name": "Dana Lee"}],
                "dates": {"published_online_at": "2025-01-30"},
            },
            parser_version="test.v0",
        )
        s.commit()
        return [str(w.id) for w in (w1, w2, w3)]


def test_fulltext_pipeline_archetypes_and_idempotency(clean_db):
    factory = make_factory()
    work_ids = _ingest_three_archetypes(factory)

    report1 = run_fulltext_pipeline(
        factory, make_transport(), "test@example.org", run_id=str(uuid.uuid4())
    )
    assert report1.errors == []
    assert report1.resolved_open_xml == 1
    assert report1.degraded_abstract >= 1

    with factory() as s:
        oa_work = s.get(Work, uuid.UUID(work_ids[0]))
        assets = (
            s.execute(select(FulltextAsset).where(FulltextAsset.work_id == oa_work.id))
            .scalars()
            .all()
        )
        assert len(assets) == 1
        asset = assets[0]
        assert asset.access_type == "open_access"
        assert asset.license == "cc-by"
        assert asset.parse_status == "parsed"
        assert asset.parse_quality is not None and asset.parse_quality > 0

        spans = (
            s.execute(select(EvidenceSpan).where(EvidenceSpan.work_id == oa_work.id))
            .scalars()
            .all()
        )
        assert len(spans) >= 25, "evidence spans from full XML"
        assert all(sp.content for sp in spans)
        assert any(
            str(sp.section) in ("Background", "Datasets", "Deep learning", "Evaluation metrics")
            for sp in spans
        ), "正文章节锚点存在（嵌套小节名）"

        closed_work = s.get(Work, uuid.UUID(work_ids[2]))
        closed_assets = (
            s.execute(select(FulltextAsset).where(FulltextAsset.work_id == closed_work.id))
            .scalars()
            .all()
        )
        assert closed_assets and closed_assets[0].access_type == "abstract_only"
        closed_spans = (
            s.execute(select(EvidenceSpan).where(EvidenceSpan.work_id == closed_work.id))
            .scalars()
            .all()
        )
        assert len(closed_spans) == 1 and closed_spans[0].section == "Abstract"

    # 幂等：重跑不新增资产、不新增证据段
    n_assets = len(_all(factory, FulltextAsset))
    n_spans = len(_all(factory, EvidenceSpan))
    report2 = run_fulltext_pipeline(
        factory, make_transport(), "test@example.org", run_id=str(uuid.uuid4())
    )
    assert len(_all(factory, FulltextAsset)) == n_assets
    assert len(_all(factory, EvidenceSpan)) == n_spans
    assert report2.resolved_open_xml == 0 and report2.spans_created == 0


def _all(factory, model) -> list:
    with factory() as s:
        return s.execute(select(model)).scalars().all()
