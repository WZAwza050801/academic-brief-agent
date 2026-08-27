"""每日快报全链运行入口（Epic G）。

用法：
  uv run python scripts/run_daily.py              # 全链：发现(live)→全文→预筛→日报
  uv run python scripts/run_daily.py --offline    # 夹具发现（离线演示）

飞书发送需要 .env 里配置 FEISHU_WEBHOOK_URL（未配置则记录 skipped，不失败）。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from academic_brief.config import load_settings
from academic_brief.db import make_engine, make_session_factory
from academic_brief.observability.logging import configure_logging, new_run_id
from academic_brief.workflows.daily_digest import run_daily_digest
from academic_brief.workflows.discovery import run_discovery
from academic_brief.workflows.fulltext_pipeline import run_fulltext_pipeline
from academic_brief.workflows.topic_tagging import run_topic_tagging


def _discovery_adapters(run_id: str, live: bool):
    if live:
        from academic_brief.sources.arxiv import ArxivAdapter
        from academic_brief.sources.base import RateLimitedTransport
        from academic_brief.sources.europepmc import EuropePmcAdapter
        from academic_brief.sources.pubmed import PubMedAdapter

        t = RateLimitedTransport(min_interval=1.1)
        return [
            PubMedAdapter(t, query='"splice site" AND "deep learning"', retmax=20),
            EuropePmcAdapter(t, query='"splice site" AND "deep learning"', pagesize=20),
            ArxivAdapter(t, search_query='all:"splice site"', max_results=20),
        ]
    from academic_brief.sources.arxiv import ArxivAdapter
    from academic_brief.sources.base import StaticTransport
    from academic_brief.sources.biorxiv import BiorxivAdapter
    from academic_brief.sources.europepmc import EuropePmcAdapter
    from academic_brief.sources.pubmed import PubMedAdapter

    root = load_settings().repo_root
    fix = root / "tests" / "fixtures"

    def fx(rel: str) -> str:
        return (fix / rel).read_text(encoding="utf-8")

    t = StaticTransport(
        {
            "esearch.fcgi": fx("sources/pubmed_esearch.json"),
            "efetch.fcgi": fx("sources/pubmed_efetch.xml"),
            "rest/search": fx("sources/europepmc_search.json"),
            "export.arxiv.org": fx("sources/arxiv_query.xml"),
            "api.biorxiv.org/details": fx("sources/biorxiv_details.json"),
            "fullTextXML": fx("fulltext/epmc_fulltext_pmc9535948.xml"),
            "api.unpaywall.org": fx("fulltext/unpaywall_oa.json"),
        }
    )
    return [
        PubMedAdapter(t, query="x"),
        EuropePmcAdapter(t, query="x"),
        ArxivAdapter(t, search_query="x"),
        BiorxivAdapter(t),
    ]


def main() -> int:
    live = "--offline" not in sys.argv
    configure_logging()
    run_id = new_run_id()
    settings = load_settings()
    engine = make_engine(settings)
    factory = make_session_factory(engine)
    webhook = os.environ.get("FEISHU_WEBHOOK_URL") or None

    print(f"run_id={run_id} mode={'live' if live else 'offline'}")
    d = run_discovery(factory, _discovery_adapters(run_id, live), run_id=run_id)
    for o in d.outcomes:
        print(f"  discovery [{'ok' if o.ok else 'FAIL'}] {o.source_id}: {o.items} items")
    ft = run_fulltext_pipeline(
        factory,
        _discovery_adapters(run_id, live)[0]._transport,
        "academic-brief-agent@example.org",
        run_id=run_id,
    )
    print(
        f"  fulltext: xml={ft.resolved_open_xml} pdf={ft.resolved_open_pdf} abstract={ft.degraded_abstract} spans={ft.spans_created}"
    )
    tt = run_topic_tagging(factory, limit=100, run_id=run_id)
    print(f"  tagging: scored={tt.scored} tagged={tt.tagged} {tt.by_topic}")
    r = run_daily_digest(factory, settings, webhook_url=webhook, run_id=run_id)
    print(
        f"  digest[{r.date_key}]: items={r.items} dropped={len(r.dropped_works)} "
        f"feishu={r.feishu} html={r.html_path}"
    )
    if r.skipped_rerun:
        print("  (当日已发布：幂等跳过)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
