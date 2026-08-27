"""提醒周期集成（§21 Phase 5 验收：24h 不重复提醒；自宣不触发；来源时间窗可解释）。"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from academic_brief.config import load_settings
from academic_brief.models import CommunityItem, Digest
from academic_brief.normalization.ingest import ingest_raw
from academic_brief.sources.base import StaticTransport
from academic_brief.sources.github_signals import GithubSignalAdapter
from academic_brief.workflows.alert_cycle import run_alert_cycle
from academic_brief.workflows.fulltext_pipeline import run_fulltext_pipeline
from academic_brief.workflows.topic_tagging import run_topic_tagging

pytestmark = pytest.mark.integration

ROOT = Path(load_settings().repo_root)
FIX = ROOT / "tests" / "fixtures"


def make_factory():
    engine = create_engine(load_settings().db_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


def _ft_transport() -> StaticTransport:
    return StaticTransport(
        {"fullTextXML": (FIX / "fulltext" / "epmc_fulltext_pmc9535948.xml").read_text()}
    )


def _gh_transport() -> StaticTransport:
    return StaticTransport(
        {
            "search/repositories": (FIX / "community" / "gh_search_splam.json").read_text(),
        }
    )


class FakePoster:
    def __init__(self):
        self.calls: list[dict] = []

    def post_json(self, url, payload):
        self.calls.append(payload)
        return 200, json.dumps({"code": 0, "msg": "success", "data": {"message_id": "om_alert"}})


def _seed(factory):
    with factory() as s:
        w, _, _ = ingest_raw(
            s,
            "pubmed",
            "36203144",
            {
                "pmid": "37546880",
                "pmcid": "PMC10402160",
                "doi": "10.1101/2023.07.27.550754",
                "title": "Splam: a deep-learning-based splice site predictor that improves spliced alignments",
                "abstract": "Splam scores splice junctions with deep learning, achieving 96% accuracy on human splice junctions.",
                "authors": [{"display_name": "Bilal Ahmed"}],
                "venue": {"name": "BMC Bioinformatics"},
                "dates": {"published_online_at": "2022-10-06"},
            },
            parser_version="test.v0",
        )
        s.commit()
        return str(w.id)


@pytest.fixture()
def clean_db(db_ready):
    from sqlalchemy import text

    engine = create_engine(load_settings().db_url)
    with engine.begin() as conn:
        for table in (
            "delivery_attempts",
            "digest_items",
            "digests",
            "community_items",
            "assessments",
            "evidence_spans",
            "fulltext_assets",
            "source_records",
            "work_versions",
            "works",
            "source_state",
            "work_topics",
        ):
            conn.execute(text(f"DELETE FROM {table}"))


def test_alert_sent_then_24h_dedup(clean_db):
    factory = make_factory()
    settings = load_settings()
    _seed(factory)
    run_fulltext_pipeline(factory, _ft_transport(), "t@example.org", run_id=str(uuid.uuid4()))
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    poster = FakePoster()
    github = GithubSignalAdapter(_gh_transport())
    now = datetime.now(UTC)

    r1 = run_alert_cycle(
        factory,
        settings,
        github_adapter=github,
        webhook_url="https://open.feishu.cn/hook/S",
        poster=poster,
        run_id=str(uuid.uuid4()),
        now=now,
    )
    assert r1.errors == []
    assert r1.observed_signals >= 1, "GitHub fixture should yield a Splam signal"
    assert r1.alerts_sent == 1, "Splam work with repo signal should pass gate and alert"
    assert len(poster.calls) == 1

    # §9.3 可解释：community_items 落库带时间窗与证据 URL
    with factory() as s:
        items = s.execute(select(CommunityItem)).scalars().all()
        assert items and items[0].window_hours > 0
        assert items[0].evidence_url.startswith("https://github.com/")
        alert = s.execute(select(Digest).where(Digest.digest_type == "major_alert")).scalars().one()
        # §10.3 措辞纪律
        assert "突破" not in json.dumps(alert.payload, ensure_ascii=False)
        assert "颠覆" not in json.dumps(alert.payload, ensure_ascii=False)

    # 同一时刻重跑：24h 去重 → 零新增提醒
    r2 = run_alert_cycle(
        factory,
        settings,
        github_adapter=github,
        webhook_url="https://open.feishu.cn/hook/S",
        poster=poster,
        run_id=str(uuid.uuid4()),
        now=now + timedelta_mini(1),
    )
    assert r2.alerts_sent == 0
    assert len(poster.calls) == 1
    with factory() as s:
        assert (
            len(
                s.execute(select(Digest).where(Digest.digest_type == "major_alert")).scalars().all()
            )
            == 1
        )


def timedelta_mini(hours: float):
    from datetime import timedelta

    return timedelta(hours=hours)


def test_version_pair_alerted_once(clean_db):
    """Splam 预印本+正式版（work_versions 对端）只允许一次提醒（§10.3 条款 7）。"""
    from academic_brief.models import WorkVersion

    factory = make_factory()
    settings = load_settings()
    with factory() as s:
        _w_pre, _, _ = ingest_raw(
            s,
            "biorxiv",
            "10.1101/2023.07.27.550754",
            {
                "doi": "10.1101/2023.07.27.550754",
                "title": "Splam: a deep-learning-based splice site predictor that improves spliced alignments",
                "abstract": "Splam scores splice junctions.",
                "authors": [{"display_name": "Kuan-Hao Chao"}],
                "dates": {"preprint_date": "2023-07-27"},
                "is_preprint": True,
                "published_doi": "10.1186/s13059-024-03379-4",
            },
            parser_version="test.v0",
        )
        _w_formal, _, _ = ingest_raw(
            s,
            "pubmed",
            "39285451",
            {
                "pmid": "39285451",
                "pmcid": "PMC11406845",
                "doi": "10.1186/s13059-024-03379-4",
                "title": "Splam: a deep-learning-based splice site predictor that improves spliced alignments",
                "abstract": "Splam achieves 96% accuracy on human splice junctions.",
                "authors": [{"display_name": "Kuan-Hao Chao"}],
                "venue": {"name": "Genome Biology"},
                "dates": {"published_online_at": "2024-09-16"},
            },
            parser_version="test.v0",
        )
        s.commit()
        assert s.execute(select(WorkVersion)).scalars().first() is not None, (
            "fixture should create preprint_of edge"
        )

    run_fulltext_pipeline(factory, _ft_transport(), "t@example.org", run_id=str(uuid.uuid4()))
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    poster = FakePoster()
    github = GithubSignalAdapter(_gh_transport())
    r = run_alert_cycle(
        factory,
        settings,
        github_adapter=github,
        webhook_url="https://open.feishu.cn/hook/S",
        poster=poster,
        run_id=str(uuid.uuid4()),
        now=datetime.now(UTC),
    )
    # 两个 work 都是 Splam、都有 GitHub 信号、都过其他门禁 —— 但只发一次
    assert r.alerts_sent == 1, f"version pair must alert once, sent={r.alerts_sent}"
    assert len(poster.calls) == 1
    assert any("对端" in rej for rej in r.gate_rejected), (
        "the sibling version should be rejected via version-pair dedup"
    )


def test_no_signal_no_alert(clean_db):
    """无 GitHub 信号（负例夹具）→ 社区分 0 → 门禁拒绝（不补估计值）。"""
    factory = make_factory()
    settings = load_settings()
    _seed(factory)
    run_fulltext_pipeline(factory, _ft_transport(), "t@example.org", run_id=str(uuid.uuid4()))
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    no_match = StaticTransport(
        {"search/repositories": (FIX / "community" / "gh_search_nomatch.json").read_text()}
    )
    r = run_alert_cycle(
        factory,
        settings,
        github_adapter=GithubSignalAdapter(no_match),
        webhook_url="https://open.feishu.cn/hook/S",
        poster=FakePoster(),
        run_id=str(uuid.uuid4()),
        now=datetime.now(UTC),
    )
    assert r.alerts_sent == 0
    assert any("社区分" in rej for rej in r.gate_rejected)
