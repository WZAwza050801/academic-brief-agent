"""S5 三段式发送（intent→send→commit）崩溃注入测试。

对抗性审查 2026-08-28 P1-8：send 成功后、结果提交前进程被杀（模拟：
poster 在"已上网"后抛 SystemExit——BaseException 不被工作流的
except Exception 吞掉）→ DB 停留在 sending 意图行。重跑必须**不重发**，
标记 degraded 待人工补发（§13.1 无重复发送 / §13.2）。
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
from academic_brief.models import DeliveryAttempt, Digest
from academic_brief.normalization.ingest import ingest_raw
from academic_brief.sources.base import StaticTransport
from academic_brief.sources.github_signals import GithubSignalAdapter
from academic_brief.workflows.alert_cycle import run_alert_cycle
from academic_brief.workflows.daily_digest import run_daily_digest
from academic_brief.workflows.fulltext_pipeline import run_fulltext_pipeline
from academic_brief.workflows.topic_tagging import run_topic_tagging

pytestmark = pytest.mark.integration

ROOT = Path(load_settings().repo_root)
FT = ROOT / "tests" / "fixtures"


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


def make_factory():
    engine = create_engine(load_settings().db_url)
    return sessionmaker(bind=engine, expire_on_commit=False)


class FakePoster:
    def __init__(self):
        self.calls: list[dict] = []

    def post_json(self, url, payload):
        self.calls.append(payload)
        return 200, json.dumps({"code": 0, "msg": "success", "data": {"message_id": "om_x"}})


class KillAfterSendPoster:
    """消息已上网（calls 已记录）后进程被杀：SystemExit 穿透 except Exception。"""

    def __init__(self):
        self.calls: list[dict] = []

    def post_json(self, url, payload):
        self.calls.append(payload)  # 已送达飞书
        raise SystemExit(9)  # kill -9：结果永远无法回写


class IntentSnapshotPoster:
    """发送瞬间查询 DB：验证意图行在发送前已提交（三段式第一段）。"""

    def __init__(self, factory):
        self.calls = 0
        self.snapshot: str | None = None
        self._factory = factory

    def post_json(self, url, payload):
        self.calls += 1
        with self._factory() as s:
            rows = (
                s.execute(select(DeliveryAttempt).where(DeliveryAttempt.channel == "feishu"))
                .scalars()
                .all()
            )
            self.snapshot = rows[-1].status if rows else None
        return 200, json.dumps({"code": 0, "msg": "success", "data": {"message_id": "om_i"}})


def _seed(factory):
    with factory() as s:
        w, _, _ = ingest_raw(
            s,
            "pubmed",
            "37546880",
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


def _prime(factory):
    run_fulltext_pipeline(
        factory,
        StaticTransport(
            {"fullTextXML": (FT / "fulltext" / "epmc_fulltext_pmc9535948.xml").read_text()}
        ),
        "t@example.org",
        run_id=str(uuid.uuid4()),
    )
    run_topic_tagging(factory, limit=50, run_id=str(uuid.uuid4()))


def _feishu_rows(factory):
    with factory() as s:
        return [
            a for a in s.execute(select(DeliveryAttempt)).scalars().all() if a.channel == "feishu"
        ]


# ---- daily：新发路径 ----


def test_daily_intent_committed_before_send(clean_db):
    """三段式第一段：发送动作发生时，DB 里已有 committed 的 sending 意图行。"""
    factory = make_factory()
    _seed(factory)
    _prime(factory)
    poster = IntentSnapshotPoster(factory)
    r = run_daily_digest(
        factory,
        load_settings(),
        webhook_url="https://open.feishu.cn/hook/ORDER",
        poster=poster,
        run_id=str(uuid.uuid4()),
        now=datetime(2026, 8, 27, 12, 0, tzinfo=UTC),
    )
    assert r.feishu == "sent" and poster.calls == 1
    assert poster.snapshot == "sending", "发送时意图行必须已提交（intent 先于 send）"
    assert _feishu_rows(factory)[-1].status == "sent"  # 回写后为 sent


def test_daily_crash_after_send_no_resend(clean_db):
    """验收（审查 S5）：send 成功后 kill，重跑不重发。"""
    factory = make_factory()
    _seed(factory)
    _prime(factory)
    settings = load_settings()
    now = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)

    killer = KillAfterSendPoster()
    with pytest.raises(SystemExit):
        run_daily_digest(
            factory,
            settings,
            webhook_url="https://open.feishu.cn/hook/K",
            poster=killer,
            run_id=str(uuid.uuid4()),
            now=now,
        )
    # 崩溃后：消息已上网（1 次调用），但 DB 只有 sending 意图行
    assert len(killer.calls) == 1
    rows = _feishu_rows(factory)
    assert len(rows) == 1 and rows[0].status == "sending"
    with factory() as s:
        d = s.execute(select(Digest).where(Digest.digest_type == "daily")).scalars().one()
        assert d.status == "published"  # 意图事务已提交

    # 重跑：绝不重发（零新增调用），行永久 sending，digest 降级待补发
    normal = FakePoster()
    r2 = run_daily_digest(
        factory,
        settings,
        webhook_url="https://open.feishu.cn/hook/K",
        poster=normal,
        run_id=str(uuid.uuid4()),
        now=now + timedelta(hours=1),
    )
    assert r2.feishu == "skipped" and r2.skipped_rerun
    assert len(normal.calls) == 0, "崩溃残留绝不自动重发"
    assert len(killer.calls) == 1
    rows = _feishu_rows(factory)
    assert len(rows) == 1 and rows[0].status == "sending"
    assert "manual resend" in (rows[0].error or "")
    with factory() as s:
        d = s.execute(select(Digest).where(Digest.digest_type == "daily")).scalars().one()
        assert d.status == "degraded"  # §13.2 记录待补发


def test_daily_failed_then_retry_still_three_phase(clean_db):
    """failed → 重试路径同样三段式：意图先行，成功回写 sent。"""
    factory = make_factory()
    _seed(factory)
    _prime(factory)
    settings = load_settings()
    now = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)

    # 第一次：飞书业务失败（code!=0）
    class BizFailPoster:
        def __init__(self):
            self.calls = 0

        def post_json(self, url, payload):
            self.calls += 1
            return 200, json.dumps({"code": 19021, "msg": "invalid webhook"})

    fail = BizFailPoster()
    r1 = run_daily_digest(
        factory,
        settings,
        webhook_url="https://open.feishu.cn/hook/R",
        poster=fail,
        run_id=str(uuid.uuid4()),
        now=now,
    )
    assert r1.feishu == "failed" and fail.calls == 1
    rows = _feishu_rows(factory)
    assert rows[-1].status == "failed"
    with factory() as s:
        d = s.execute(select(Digest).where(Digest.digest_type == "daily")).scalars().one()
        assert d.status == "degraded"

    # 重试：三段式，成功回写 sent，digest 恢复 published 语义上不再降级
    ok = IntentSnapshotPoster(factory)
    r2 = run_daily_digest(
        factory,
        settings,
        webhook_url="https://open.feishu.cn/hook/R",
        poster=ok,
        run_id=str(uuid.uuid4()),
        now=now + timedelta(hours=1),
    )
    assert r2.feishu == "sent" and ok.calls == 1
    assert ok.snapshot == "sending"
    rows = _feishu_rows(factory)
    assert rows[-1].status == "sent" and (rows[-1].retry_count or 0) >= 1


# ---- alert：崩溃残留 ----


def test_alert_crash_after_send_no_resend(clean_db):
    factory = make_factory()
    _seed(factory)
    _prime(factory)
    settings = load_settings()
    gh = GithubSignalAdapter(
        StaticTransport(
            {"search/repositories": (FT / "community" / "gh_search_splam.json").read_text()}
        )
    )
    now = datetime(2026, 8, 27, 12, 0, tzinfo=UTC)

    killer = KillAfterSendPoster()
    with pytest.raises(SystemExit):
        run_alert_cycle(
            factory,
            settings,
            github_adapter=gh,
            webhook_url="https://open.feishu.cn/hook/AK",
            poster=killer,
            run_id=str(uuid.uuid4()),
            now=now,
        )
    assert len(killer.calls) == 1
    rows = _feishu_rows(factory)
    assert len(rows) == 1 and rows[0].status == "sending"

    # 重跑（同日 1h 后）：alert 门禁的 24h 同工作去重先拦下（崩溃运行的
    # digest_items 已提交）→ 飞书块不可达 → 零重发；行永久 sending。
    # （residue 分支本身是防御性后备：门禁语义变更时仍不重发。）
    normal = FakePoster()
    r2 = run_alert_cycle(
        factory,
        settings,
        github_adapter=gh,
        webhook_url="https://open.feishu.cn/hook/AK",
        poster=normal,
        run_id=str(uuid.uuid4()),
        now=now + timedelta(hours=1),
    )
    assert len(normal.calls) == 0, "崩溃后重跑绝不重发"
    assert r2.alerts_sent == 0
    assert any("已提醒过" in rej for rej in r2.gate_rejected)
    rows = _feishu_rows(factory)
    assert len(rows) == 1 and rows[0].status == "sending"
