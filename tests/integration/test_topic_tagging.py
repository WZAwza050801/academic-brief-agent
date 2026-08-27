"""主题标注工作流集成：发现入库 → 预筛标注 → 幂等重跑。"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from academic_brief.config import load_settings
from academic_brief.models import Assessment, Work, WorkTopic
from academic_brief.sources.arxiv import ArxivAdapter
from academic_brief.sources.base import StaticTransport
from academic_brief.sources.biorxiv import BiorxivAdapter
from academic_brief.sources.europepmc import EuropePmcAdapter
from academic_brief.sources.pubmed import PubMedAdapter
from academic_brief.workflows.discovery import run_discovery
from academic_brief.workflows.topic_tagging import run_topic_tagging, topics_for_work

pytestmark = pytest.mark.integration

FIX = Path(load_settings().repo_root) / "tests" / "fixtures" / "sources"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def make_factory():
    engine = create_engine(load_settings().db_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _adapters():
    transport = StaticTransport(
        {
            "esearch.fcgi": fixture("pubmed_esearch.json"),
            "efetch.fcgi": fixture("pubmed_efetch.xml"),
            "ebi.ac.uk": fixture("europepmc_search.json"),
            "export.arxiv.org": fixture("arxiv_query.xml"),
            "api.biorxiv.org/details": fixture("biorxiv_details.json"),
        }
    )
    return [
        PubMedAdapter(transport, query="x"),
        EuropePmcAdapter(transport, query="x"),
        ArxivAdapter(transport, search_query="x"),
        BiorxivAdapter(transport),
    ]


def test_tagging_end_to_end_idempotent(clean_db):
    factory = make_factory()
    run_discovery(factory, _adapters(), run_id=str(uuid.uuid4()))

    report1 = run_topic_tagging(factory, limit=100, run_id=str(uuid.uuid4()))
    assert report1.scored > 0
    # PubMed 夹具里确有 RNA splicing 论文（Splam/EnsembleSplice/AlphaGenome）
    assert report1.by_topic.get("ai_rna_splicing", 0) >= 3

    with factory() as s:
        tagged = s.execute(select(WorkTopic)).scalars().all()
        assert all(t.assignment_source == "rule-prefilter" for t in tagged)
        # assessments append-only 且带可解释维度
        assessments = s.execute(select(Assessment)).scalars().all()
        assert all(a.model_version == "rule-prefilter.v1" for a in assessments)
        sample = next(a for a in assessments if a.dimensions.get("passed"))
        assert sample.dimensions["matched_positive"]

        # Splam 命中 ai_rna_splicing（§21 验收）
        splam = s.execute(select(Work).where(Work.title.like("Splam%"))).scalars().all()
        assert any("ai_rna_splicing" in topics_for_work(s, w.id) for w in splam)

    # 幂等：重跑不新增评分、不新增标签
    n_assessments = len(assessments)
    n_tagged = len(tagged)
    report2 = run_topic_tagging(factory, limit=100, run_id=str(uuid.uuid4()))
    assert report2.scored == 0, "idempotent tagging must not rescore"
    with factory() as s:
        assert len(s.execute(select(Assessment)).scalars().all()) == n_assessments
        assert len(s.execute(select(WorkTopic)).scalars().all()) == n_tagged
