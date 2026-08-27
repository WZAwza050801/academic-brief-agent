"""调度层：.env 加载器 + Prefect flow 定义存在性。"""

from __future__ import annotations

import importlib
import os
from pathlib import Path

from scripts.run_scheduled import load_dotenv


def test_load_dotenv_parses_comments_quotes_and_blank(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "# comment\n"
        "\n"
        "PLAIN=value1\n"
        'QUOTED="hello world"\n'
        "SINGLE='single'\n"
        "IGNORED_NO_EQUALS\n"
        "EMPTY=\n",
        encoding="utf-8",
    )
    loaded = load_dotenv(env, override=True)
    assert loaded == {
        "PLAIN": "value1",
        "QUOTED": "hello world",
        "SINGLE": "single",
        "EMPTY": "",
    }
    assert os.environ["QUOTED"] == "hello world"


def test_load_dotenv_no_override_existing(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ALREADY_THERE", "keep-me")
    env = tmp_path / ".env"
    env.write_text("ALREADY_THERE=from-file\n", encoding="utf-8")
    loaded = load_dotenv(env)
    assert loaded["ALREADY_THERE"] == "from-file"
    assert os.environ["ALREADY_THERE"] == "keep-me"


def test_load_dotenv_missing_file_ok(tmp_path: Path):
    assert load_dotenv(tmp_path / "nope.env") == {}


def test_prefect_flow_defined():
    mod = importlib.import_module("academic_brief.workflows.prefect_flows")
    flow = mod.daily_brief_flow
    assert callable(flow)
    # @flow 保留原函数可直调（无 Prefect 上下文也能跑）
    assert hasattr(flow, "__wrapped__") or callable(getattr(flow, "fn", flow))


def test_launchd_plist_wellformed():
    import plistlib

    plist_path = Path(__file__).parents[2] / "deploy" / "com.academic-brief.daily.plist"
    with plist_path.open("rb") as f:
        p = plistlib.load(f)
    assert p["Label"] == "com.academic-brief.daily"
    assert p["StartCalendarInterval"] == {"Hour": 8, "Minute": 0}
    assert p["ProgramArguments"][-1] == "scripts/run_scheduled.py"
    assert p["RunAtLoad"] is False
    assert p["WorkingDirectory"].startswith("/Users/")
