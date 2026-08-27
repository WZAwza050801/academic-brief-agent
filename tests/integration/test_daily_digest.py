"""日报端到端集成（§21 Phase 4 验收）：

发现入库 → 全文解析 → 预筛标注 → 日报组装（真实 PaperBrief）
→ HTML 发布 → 飞书发送（fake poster）→ 审计 → 重跑零重复。
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from academic_brief.config import load_settings
from academic_brief.models import DeliveryAttempt, Digest, DigestItem
from academic_brief.normalization.ingest import ingest_raw
from academic_brief.sources.base import StaticTransport
from academic_brief.workflows.daily_digest import run_daily_digest
from academic_brief.workflows.fulltext_pipeline import run_fulltext_pipeline
from academic_brief.workflows.topic_tagging import run_topic_tagging

pytestmark = pytest.mark.integration

ROOT = Path(load_settings().repo_root)


@pytest.fixture()
def clean_db(db_ready):
    """函数级清库（覆盖 conftest 的模块级）：日报幂等状态对库内容敏感。"""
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


FT = ROOT / "tests" / "fixtures" / "fulltext"


class FakePoster:
    def __init__(self):
        self.calls: list[dict] = []

    def post_json(self, url, payload):
        self.calls.append(payload)
        return 200, json.dumps({"code": 0, "msg": "success", "data": {"message_id": "om_test_1"}})


def make_factory():
    engine = create_engine(load_settings().db_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


def make_transport() -> StaticTransport:
    return StaticTransport({"fullTextXML": (FT / "epmc_fulltext_pmc9535948.xml").read_text()})


def _seed(factory):
    """三篇：OA 全文可分析 / 无摘要无全文（应被移除不阻塞）/ 闭源只有摘要（low 置信）。"""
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
                "abstract": "Splice site prediction via ensembles of deep networks.",
                "authors": [{"display_name": "Bilal Ahmed"}],
                "venue": {"name": "BMC Bioinformatics"},
                "dates": {"published_online_at": "2022-10-06"},
            },
            parser_version="test.v0",
        )
        w2, _, _ = ingest_raw(
            s,
            "arxiv",
            "2601.99999v1",
            {
                "arxiv_id": "2601.99999v1",
                "title": "Deep learning splice site prediction without abstract or fulltext",
                "abstract": None,
                "authors": [{"display_name": "No Data"}],
                "dates": {"preprint_date": "2026-08-27"},
                "is_preprint": True,
            },
            parser_version="test.v0",
        )
        w3, _, _ = ingest_raw(
            s,
            "pubmed",
            "39",
            {
                "pmid": "39",
                "title": "A deep learning approach for splice site prediction in gene expression",
                "abstract": "We apply deep learning to identify splice sites in gene expression data with high accuracy.",
                "authors": [{"display_name": "Eve Fan"}],
                "dates": {"published_online_at": "2026-08-26"},
            },
            parser_version="test.v0",
        )
        s.commit()
        return str(w1.id), str(w2.id), str(w3.id)


def test_daily_digest_end_to_end(clean_db):
    factory = make_factory()
    w1, w2, _w3 = _seed(factory)
    settings = load_settings()

    # 前置流水线：全文 + 预筛
    run_fulltext_pipeline(factory, make_transport(), "t@example.org", run_id=str(uuid.uuid4()))
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    poster = FakePoster()
    now = datetime.now(UTC)
    r1 = run_daily_digest(
        factory,
        settings,
        webhook_url="https://open.feishu.cn/hook/SECRET_X",
        poster=poster,
        run_id=str(uuid.uuid4()),
        now=now,
    )

    # 单篇失败不阻塞（w2 无材料被移除）；两篇可用
    assert r1.items == 2, f"expected 2 items, dropped={r1.dropped_works}"
    assert w2 in r1.dropped_works
    assert r1.feishu == "sent"
    assert len(poster.calls) == 1

    # HTML 已发布且包含真实分析（不再是模拟占位）
    html = Path(r1.html_path or "")
    assert html.exists()
    content = html.read_text(encoding="utf-8")
    assert "EnsembleSplice" in content
    assert "（模拟）" not in content, "daily digest must use real analyzer, not phase0 simulation"

    # 审计：digest + items + attempts（html sent / feishu sent，目的地是指纹非密钥）
    with factory() as s:
        digests = s.execute(select(Digest).where(Digest.digest_type == "daily")).scalars().all()
        assert len(digests) == 1 and digests[0].status == "published"
        items = s.execute(select(DigestItem)).scalars().all()
        assert {str(i.work_id) for i in items} == {w1, _w3}
        # 真实 PaperBrief：finding 有证据引用
        featured = next(i for i in items if i.tier == "featured")
        assert featured.paper_brief["main_findings"]
        assert all(f["evidence_ref"] for f in featured.paper_brief["main_findings"])

        attempts = s.execute(select(DeliveryAttempt)).scalars().all()
        by_channel = {a.channel: a for a in attempts}
        assert by_channel["html"].status == "sent"
        assert by_channel["feishu"].status == "sent"
        assert "SECRET" not in (by_channel["feishu"].destination or "")

    # 幂等重跑：零重复发送、零新增 digest
    r2 = run_daily_digest(
        factory,
        settings,
        webhook_url="https://open.feishu.cn/hook/SECRET_X",
        poster=poster,
        run_id=str(uuid.uuid4()),
        now=now,
    )
    assert r2.skipped_rerun and len(poster.calls) == 1
    with factory() as s:
        assert (
            len(s.execute(select(Digest).where(Digest.digest_type == "daily")).scalars().all()) == 1
        )
    # 次日窗口：旧论文已报道 → 不再入选，无新候选则不产报
    next_day = now.replace(day=now.day + 1) if now.day < 28 else datetime(2026, 12, 31, tzinfo=UTC)
    r3 = run_daily_digest(
        factory,
        settings,
        webhook_url="https://open.feishu.cn/hook/SECRET_X",
        poster=poster,
        run_id=str(uuid.uuid4()),
        now=next_day,
    )
    assert r3.items == 0 and len(poster.calls) == 1  # exclude_already_reported


def test_daily_closes_on_publish_and_feishu_retry_later(clean_db):
    """当日 html 发布后日报封闭：晚到条目不产生第二期；webhook 后来才配好 → 只补发。"""
    factory = make_factory()
    _seed(factory)
    settings = load_settings()
    run_fulltext_pipeline(factory, make_transport(), "t@example.org", run_id=str(uuid.uuid4()))
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    # 固定时刻：now+2h/+3h 不得跨 UTC 午夜，否则 date_key 轮换、幂等键全变，
    # "同日封闭"测试在 21:00–24:00 UTC 窗口运行时会假失败（2026-08-28 实证）。
    now = datetime(2026, 8, 27, 12, 30, tzinfo=UTC)
    # 第一次：无 webhook → html sent / feishu skipped
    r1 = run_daily_digest(factory, settings, webhook_url=None, run_id=str(uuid.uuid4()), now=now)
    assert r1.feishu == "skipped" and r1.items >= 1

    # 第二次（同日更晚，仍无 webhook）：完全跳过，无第二期
    r2 = run_daily_digest(
        factory, settings, webhook_url=None, run_id=str(uuid.uuid4()), now=now + timedelta(hours=2)
    )
    assert r2.skipped_rerun and r2.items == 0
    with factory() as s:
        assert (
            len(s.execute(select(Digest).where(Digest.digest_type == "daily")).scalars().all()) == 1
        )

    # 第三次（同日）：webhook 配好了 → 用已发布 digest 补发飞书，不新建期
    poster = FakePoster()
    r3 = run_daily_digest(
        factory,
        settings,
        webhook_url="https://open.feishu.cn/hook/LATE",
        poster=poster,
        run_id=str(uuid.uuid4()),
        now=now + timedelta(hours=3),
    )
    assert r3.feishu == "sent" and len(poster.calls) == 1
    assert r3.digest_id == r1.digest_id
    with factory() as s:
        assert (
            len(s.execute(select(Digest).where(Digest.digest_type == "daily")).scalars().all()) == 1
        )
        feishu_rows = [
            a for a in s.execute(select(DeliveryAttempt)).scalars().all() if a.channel == "feishu"
        ]
        # 换 webhook = 换目的地 = 新幂等键新行；旧 skipped 行保留为审计痕迹
        sent_rows = [a for a in feishu_rows if a.status == "sent"]
        assert sent_rows and all((a.retry_count or 0) >= 1 for a in sent_rows)
        assert any(a.status == "skipped" for a in feishu_rows), "旧 unconfigured 行保留审计"


def test_daily_digest_without_webhook_records_skipped(clean_db):
    factory = make_factory()
    _seed(factory)
    settings = load_settings()
    run_fulltext_pipeline(factory, make_transport(), "t@example.org", run_id=str(uuid.uuid4()))
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    r = run_daily_digest(
        factory, settings, webhook_url=None, run_id=str(uuid.uuid4()), now=datetime.now(UTC)
    )
    assert r.feishu == "skipped"
    assert r.html_path and Path(r.html_path).exists()
    with factory() as s:
        feishu_attempt = next(
            a for a in s.execute(select(DeliveryAttempt)).scalars().all() if a.channel == "feishu"
        )
        assert feishu_attempt.status == "skipped"


def test_digest_records_real_analyzer_version(clean_db, monkeypatch):
    """S3（审查 P1-5）：digests 溯源必须记录实际运行的分析器版本，
    而不是 import 期写死的 rule-analyzer.v1——ANALYZER=llm 时那等于审计记录撒谎。"""
    import academic_brief.workflows.daily_digest as dd
    from academic_brief.agents.factory import AnalyzerSelection
    from academic_brief.agents.rule_analyzer import analyze_paper

    calls = {"n": 0}

    def stub_analyze(meta, spans):
        calls["n"] += 1
        return analyze_paper(meta, spans)

    monkeypatch.setattr(
        dd,
        "get_analyzer",
        lambda: AnalyzerSelection(stub_analyze, "stub-analyzer.v9", "stub-prompt.v9"),
    )

    factory = make_factory()
    _seed(factory)
    settings = load_settings()
    run_fulltext_pipeline(factory, make_transport(), "t@example.org", run_id=str(uuid.uuid4()))
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))

    r = dd.run_daily_digest(
        factory, settings, webhook_url=None, run_id=str(uuid.uuid4()), now=datetime.now(UTC)
    )
    assert r.items >= 1
    # 每个候选调用一次（失败篇在分析器内部抛错，也计一次调用）
    assert calls["n"] == r.items + len(r.dropped_works)
    with factory() as s:
        row = s.execute(select(Digest).where(Digest.digest_type == "daily")).scalars().one()
        assert row.model_versions["analysis"] == "stub-analyzer.v9"
        assert row.prompt_versions["analyzer"] == "stub-prompt.v9"
