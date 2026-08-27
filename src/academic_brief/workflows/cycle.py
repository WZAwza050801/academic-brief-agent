"""每日学术快报完整周期（H1，设计文档 §14 调度单元）。

一次周期 = 发现(live/离线) → 全文 → 预筛标注 → 日报组装发布。

调用方：
- scripts/run_daily.py —— 手动 CLI；
- scripts/run_scheduled.py —— launchd 定时入口；
- workflows/prefect_flows.py —— Prefect flow 包装（状态观察/重试）。

各步骤内部已具备：来源级故障隔离、传输层限流退避、单篇失败不阻塞、
发布幂等（当日封闭）。本函数只负责串联与汇总。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime

import structlog

from ..config import Settings, load_settings
from ..db import make_engine, make_session_factory
from ..sources.arxiv import ArxivAdapter
from ..sources.base import HttpTransport, RateLimitedTransport, StaticTransport
from ..sources.biorxiv import BiorxivAdapter
from ..sources.europepmc import EuropePmcAdapter
from ..sources.pubmed import PubMedAdapter
from .alert_cycle import AlertCycleReport, run_alert_cycle
from .daily_digest import DailyDigestResult, run_daily_digest
from .discovery import DiscoveryReport, run_discovery
from .fulltext_pipeline import FulltextReport, run_fulltext_pipeline
from .topic_tagging import TaggingReport, run_topic_tagging
from .weekly_digest import WeeklyResult, run_weekly

log = structlog.get_logger("cycle")

LIVE_QUERY = '"splice site" AND "deep learning"'


def _offline_transports(settings: Settings) -> tuple[HttpTransport, HttpTransport]:
    fix = settings.repo_root / "tests" / "fixtures"

    def fx(rel: str) -> str:
        return (fix / rel).read_text(encoding="utf-8")

    discovery = StaticTransport(
        {
            "esearch.fcgi": fx("sources/pubmed_esearch.json"),
            "efetch.fcgi": fx("sources/pubmed_efetch.xml"),
            "rest/search": fx("sources/europepmc_search.json"),
            "export.arxiv.org": fx("sources/arxiv_query.xml"),
            "api.biorxiv.org/details": fx("sources/biorxiv_details.json"),
            "publ/api": fx("sources/dblp_publ.json"),
        }
    )
    fulltext = StaticTransport(
        {
            "fullTextXML": fx("fulltext/epmc_fulltext_pmc9535948.xml"),
            "api.unpaywall.org": fx("fulltext/unpaywall_oa.json"),
        }
    )
    return discovery, fulltext


def _live_transports() -> tuple[HttpTransport, HttpTransport]:
    t = RateLimitedTransport(min_interval=1.1)
    return t, RateLimitedTransport(min_interval=1.1)


def _discovery_adapters(transport: HttpTransport) -> list:
    from ..sources.dblp import DblpAdapter

    return [
        PubMedAdapter(transport, query=LIVE_QUERY, retmax=20),
        EuropePmcAdapter(transport, query=LIVE_QUERY, pagesize=20),
        ArxivAdapter(transport, search_query='all:"splice site"', max_results=20),
        BiorxivAdapter(transport),
        # §5.1B 会议覆盖（OpenReview 被封后的现实来源）
        DblpAdapter(transport, query="medical image segmentation deep learning", hits=15),
    ]


@dataclass
class CycleResult:
    live: bool
    discovery: DiscoveryReport | None = None
    fulltext: FulltextReport | None = None
    tagging: TaggingReport | None = None
    digest: DailyDigestResult | None = None
    alerts: AlertCycleReport | None = None
    weekly: WeeklyResult | None = None
    errors: list[str] = field(default_factory=list)

    def render_text(self) -> str:
        lines = [f"mode={'live' if self.live else 'offline'}"]
        if self.discovery:
            for o in self.discovery.outcomes:
                lines.append(
                    f"  discovery [{'ok' if o.ok else 'FAIL'}] {o.source_id}: {o.items} items"
                )
        if self.fulltext:
            ft = self.fulltext
            lines.append(
                f"  fulltext: xml={ft.resolved_open_xml} pdf={ft.resolved_open_pdf} "
                f"abstract={ft.degraded_abstract} spans={ft.spans_created}"
            )
        if self.tagging:
            lines.append(
                f"  tagging: scored={self.tagging.scored} tagged={self.tagging.tagged} {self.tagging.by_topic}"
            )
        if self.digest:
            d = self.digest
            lines.append(
                f"  digest[{d.date_key}]: items={d.items} dropped={len(d.dropped_works)} "
                f"feishu={d.feishu} html={d.html_path}"
                + (" (当日已发布：幂等跳过)" if d.skipped_rerun else "")
            )
        if self.alerts:
            lines.append(f"  {self.alerts.render_text()}")
        if self.weekly:
            lines.append(f"  {self.weekly.render_text()}")
        for e in self.errors:
            lines.append(f"  ERROR: {e}")
        return "\n".join(lines)


def run_full_daily_cycle(
    live: bool,
    run_id: str | None = None,
    settings: Settings | None = None,
    webhook_url: str | None = None,
) -> CycleResult:
    """串联完整周期。任何步骤异常：记录、继续能跑的部分（日报对降级有免疫力）。"""
    s = settings or load_settings()
    engine = make_engine(s)
    factory = make_session_factory(engine)
    result = CycleResult(live=live)

    d_transport, ft_transport = _live_transports() if live else _offline_transports(s)

    try:
        result.discovery = run_discovery(factory, _discovery_adapters(d_transport), run_id=run_id)
    except Exception as exc:  # noqa: BLE001 - 周期不因单步崩溃而中止
        result.errors.append(f"discovery: {exc}")
        log.error("cycle.discovery_failed", error=str(exc), run_id=run_id)

    import os as _os

    unpaywall_email = _os.environ.get("UNPAYWALL_EMAIL", "academic-brief-agent@example.org")
    try:
        result.fulltext = run_fulltext_pipeline(
            factory, ft_transport, unpaywall_email, run_id=run_id
        )
    except Exception as exc:  # noqa: BLE001
        result.errors.append(f"fulltext: {exc}")
        log.error("cycle.fulltext_failed", error=str(exc), run_id=run_id)

    try:
        result.tagging = run_topic_tagging(factory, limit=200, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        result.errors.append(f"tagging: {exc}")
        log.error("cycle.tagging_failed", error=str(exc), run_id=run_id)

    try:
        result.digest = run_daily_digest(factory, s, webhook_url=webhook_url, run_id=run_id)
    except Exception as exc:  # noqa: BLE001
        result.errors.append(f"daily_digest: {exc}")
        log.error("cycle.digest_failed", error=str(exc), run_id=run_id)

    # 周报：周一随日报产出（§14.3；幂等键按 ISO 周，非周一自动跳过）
    if datetime.now(UTC).isoweekday() == 1 or os.environ.get("FORCE_WEEKLY"):
        try:
            import os as _os

            result.weekly = run_weekly(
                factory,
                s,
                email_smtp_url=_os.environ.get("SMTP_URL"),
                email_sender=_os.environ.get("SMTP_SENDER"),
                email_recipient=_os.environ.get("WEEKLY_RECIPIENT"),
                run_id=run_id,
            )
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"weekly: {exc}")
            log.error("cycle.weekly_failed", error=str(exc), run_id=run_id)

    # 高优先级提醒（§14.1 高频发现流后半；24h 幂等，日报后跑不重复）
    try:
        from ..sources.github_signals import GithubSignalAdapter

        gh_token = os.environ.get("GITHUB_TOKEN")
        gh_headers = {"Authorization": f"Bearer {gh_token}"} if gh_token else None
        gh_transport = (
            RateLimitedTransport(min_interval=1.1, extra_headers=gh_headers)
            if live
            else _offline_github_transport(s)
        )
        from .alert_cycle import build_s2_adapter

        result.alerts = run_alert_cycle(
            factory,
            s,
            github_adapter=GithubSignalAdapter(gh_transport),
            s2_adapter=build_s2_adapter() if live else None,  # 离线不打真实 S2
            webhook_url=webhook_url,
            run_id=run_id,
        )
    except Exception as exc:  # noqa: BLE001
        result.errors.append(f"alert_cycle: {exc}")
        log.error("cycle.alert_failed", error=str(exc), run_id=run_id)

    return result


def _offline_github_transport(settings: Settings) -> HttpTransport:
    fix = settings.repo_root / "tests" / "fixtures"

    def fx(rel: str) -> str:
        return (fix / rel).read_text(encoding="utf-8")

    from ..sources.base import StaticTransport

    return StaticTransport({"search/repositories": fx("community/gh_search_splam.json")})
