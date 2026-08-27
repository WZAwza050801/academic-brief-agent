"""高优先级提醒独立入口（§14.1 高频发现流，建议每 2 小时）。

用法：
  uv run python scripts/run_alerts.py            # live（GitHub token 从 .env）
  uv run python scripts/run_alerts.py --offline  # 夹具演示
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))
sys.path.insert(0, str(_REPO))

from scripts.run_scheduled import load_dotenv


def main() -> int:
    offline = "--offline" in sys.argv
    load_dotenv(_REPO / ".env")

    from academic_brief.config import load_settings
    from academic_brief.db import make_engine, make_session_factory
    from academic_brief.observability.logging import configure_logging, new_run_id
    from academic_brief.sources.base import RateLimitedTransport, StaticTransport
    from academic_brief.sources.github_signals import GithubSignalAdapter
    from academic_brief.workflows.alert_cycle import run_alert_cycle

    configure_logging()
    run_id = new_run_id()
    settings = load_settings()
    factory = make_session_factory(make_engine(settings))

    if offline:
        fix = settings.repo_root / "tests" / "fixtures"
        transport = StaticTransport(
            {"search/repositories": (fix / "community" / "gh_search_splam.json").read_text()}
        )
    else:
        token = os.environ.get("GITHUB_TOKEN")
        headers = {"Authorization": f"Bearer {token}"} if token else None
        transport = RateLimitedTransport(min_interval=1.1, extra_headers=headers)

    from academic_brief.workflows.alert_cycle import build_s2_adapter

    report = run_alert_cycle(
        factory,
        settings,
        github_adapter=GithubSignalAdapter(transport),
        s2_adapter=None if offline else build_s2_adapter(),
        webhook_url=os.environ.get("FEISHU_WEBHOOK_URL"),
        run_id=run_id,
        now=datetime.now(UTC),
    )
    print(report.render_text())
    return 0 if not report.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
