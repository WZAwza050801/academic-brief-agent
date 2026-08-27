"""周报独立入口（§14.3）。用法：uv run python scripts/run_weekly.py"""

from __future__ import annotations

import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))
sys.path.insert(0, str(_REPO))

from scripts.run_scheduled import load_dotenv

from academic_brief.config import load_settings
from academic_brief.db import make_engine, make_session_factory
from academic_brief.observability.logging import configure_logging, new_run_id
from academic_brief.workflows.weekly_digest import run_weekly


def main() -> int:
    load_dotenv(_REPO / ".env")
    configure_logging()
    import os

    settings = load_settings()
    factory = make_session_factory(make_engine(settings))
    r = run_weekly(
        factory,
        settings,
        email_smtp_url=os.environ.get("SMTP_URL"),
        email_sender=os.environ.get("SMTP_SENDER"),
        email_recipient=os.environ.get("WEEKLY_RECIPIENT"),
        run_id=new_run_id(),
    )
    print(r.render_text())
    return 0 if not r.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
