"""一次性发现冒烟：固定夹具（默认）或真实 API（--live）。

夹具模式：离线，验证解析与入库幂等（CI 同款路径）。
live 模式：真实 API（限流 1.1s/req），写入本地库，验证来源健康。

运行：
  uv run python scripts/discover_once.py          # 夹具
  uv run python scripts/discover_once.py --live   # 真实 API
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from academic_brief.config import load_settings  # noqa: E402
from academic_brief.db import make_engine, make_session_factory  # noqa: E402
from academic_brief.observability.logging import configure_logging, new_run_id  # noqa: E402
from academic_brief.sources.arxiv import ArxivAdapter  # noqa: E402
from academic_brief.sources.base import RateLimitedTransport, StaticTransport  # noqa: E402
from academic_brief.sources.biorxiv import BiorxivAdapter  # noqa: E402
from academic_brief.sources.europepmc import EuropePmcAdapter  # noqa: E402
from academic_brief.sources.pubmed import PubMedAdapter  # noqa: E402
from academic_brief.workflows.discovery import run_discovery  # noqa: E402

FIX = Path(load_settings().repo_root) / "tests" / "fixtures" / "sources"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def main() -> int:
    live = "--live" in sys.argv
    configure_logging()
    run_id = new_run_id()

    if live:
        transport = RateLimitedTransport(min_interval=1.1)
        adapters = [
            PubMedAdapter(transport, query='"splice site" AND "deep learning"', retmax=20),
            EuropePmcAdapter(transport, query='"splice site" AND "deep learning"', pagesize=20),
            ArxivAdapter(transport, search_query='all:"splice site"', max_results=20),
        ]
        # bioRxiv details 窗口固定为 1 天，live 模式可能为空——这是正常的增量语义
        adapters.append(BiorxivAdapter(transport))
    else:
        transport = StaticTransport(
            {
                "esearch.fcgi": fixture("pubmed_esearch.json"),
                "efetch.fcgi": fixture("pubmed_efetch.xml"),
                "ebi.ac.uk": fixture("europepmc_search.json"),
                "export.arxiv.org": fixture("arxiv_query.xml"),
                "api.biorxiv.org/details": fixture("biorxiv_details.json"),
            }
        )
        adapters = [
            PubMedAdapter(transport, query='"splice site" AND "deep learning"'),
            EuropePmcAdapter(transport, query='"splice site" AND "deep learning"'),
            ArxivAdapter(transport, search_query='all:"splice"'),
            BiorxivAdapter(transport),
        ]

    engine = make_engine(load_settings())
    factory = make_session_factory(engine)
    report = run_discovery(factory, adapters, run_id=run_id)

    print(f"\nrun_id={run_id}")
    for o in report.outcomes:
        status = "OK " if o.ok else "FAIL"
        print(f"  [{status}] {o.source_id}: items={o.items} error={o.error or '-'}")
    print(
        f"totals: created={report.stats.created} matched={report.stats.matched} "
        f"source_records={report.stats.source_records_written} links={report.stats.links_created}"
    )
    return 0 if not report.failed_sources else 1


if __name__ == "__main__":
    raise SystemExit(main())
