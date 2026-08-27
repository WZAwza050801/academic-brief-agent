"""手动全链运行入口（开发/演示用）。

定时场景用 scripts/run_scheduled.py（launchd → Prefect flow）。

用法：
  uv run python scripts/run_daily.py              # live
  uv run python scripts/run_daily.py --offline    # 夹具（离线演示）
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))
sys.path.insert(0, str(_REPO))

from scripts.run_scheduled import load_dotenv

from academic_brief.observability.logging import configure_logging, new_run_id
from academic_brief.workflows.cycle import run_full_daily_cycle


def main() -> int:
    live = "--offline" not in sys.argv
    load_dotenv(_REPO / ".env")
    configure_logging()
    run_id = new_run_id()
    print(f"run_id={run_id}")
    result = run_full_daily_cycle(
        live=live, run_id=run_id, webhook_url=os.environ.get("FEISHU_WEBHOOK_URL")
    )
    print(result.render_text())
    return 0 if not result.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
