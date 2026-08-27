"""集成测试共享：测试库隔离 + 数据库可达探测 + 模块级清库（只清测试库）。

S1（对抗性审查 2026-08-28 P0-1）：pytest 进程在收集阶段即被强制重定向到
独立测试库，此后任何测试夹具或被测代码都不可能触达开发/生产库。

规则（§5.2 与审查修复方向）：
- 测试库 URL 来自 ``TEST_DATABASE_URL``；未设置时在同一服务器上派生
  ``academic_brief_test``（与开发库 academic_brief 物理隔离）；
- 守卫：测试库名必须包含 ``test``，否则在收集阶段立即失败——
  测试清库绝不允许指向开发/生产库；
- conftest 自动创建缺失的测试库并应用 alembic 迁移（幂等）。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_TEST_DB = "academic_brief_test"


def _url_str(url) -> str:
    """URL→字符串（保留密码）。注意 str(url) 会把密码渲染成 ***（SQLAlchemy 2.x）。"""
    return url.render_as_string(hide_password=False)


def _resolve_test_url() -> str:
    """测试库 URL：显式 TEST_DATABASE_URL 优先，否则从运行库 URL 派生。"""
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    from academic_brief.config import load_settings

    base = make_url(load_settings().db_url)
    return _url_str(base.set(database=DEFAULT_TEST_DB))


def _guard(test_url: str) -> None:
    """库名不含 'test' 即拒绝：宁可测试红，不可清生产。"""
    db = make_url(test_url).database or ""
    if "test" not in db.lower():
        raise RuntimeError(
            f"集成测试库必须独立且库名含 'test'（当前指向 {db!r}）。"
            "请设置 TEST_DATABASE_URL 指向专用测试库；"
            "测试进程绝不允许清空开发/生产库（对抗性审查 2026-08-28 P0-1）。"
        )


TEST_DB_URL = _resolve_test_url()
_guard(TEST_DB_URL)
# 关键重定向：database_url() / migrations/env.py 都优先读 DATABASE_URL，
# 因此测试夹具与被测代码（make_engine→load_settings）统一落到测试库。
os.environ["DATABASE_URL"] = TEST_DB_URL


@pytest.fixture(autouse=True)
def _redirect_output(tmp_path_factory):
    """集成测试产物（HTML/日志）写入临时目录，不污染 local_output/site（§5.2 卫生）。"""
    os.environ["BRIEF_OUTPUT_DIR"] = str(tmp_path_factory.mktemp("brief_output"))
    yield
    os.environ.pop("BRIEF_OUTPUT_DIR", None)


TABLES = (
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
)


def _server_url() -> str:
    """探测/建库用的服务器级 URL（postgres 维护库）。"""
    return _url_str(make_url(TEST_DB_URL).set(database="postgres"))


def db_reachable() -> bool:
    try:
        engine = create_engine(_server_url(), pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return True
    except Exception:  # noqa: BLE001
        return False


def _ensure_database() -> None:
    """测试库不存在则创建（幂等；仅对已通过 _guard 的 test 库名执行）。"""
    try:
        engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine.dispose()
        return
    except Exception as exc:
        if "3D000" not in str(getattr(exc, "orig", "")) and "does not exist" not in str(exc):
            raise
    name = make_url(TEST_DB_URL).database
    admin = create_engine(_server_url(), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()


def _apply_migrations() -> None:
    """对测试库应用 alembic 迁移（env.py 读 DATABASE_URL=测试库；幂等）。"""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "migrations"))
    cfg.set_main_option("path_separator", "os")
    command.upgrade(cfg, "head")


@pytest.fixture(scope="module")
def db_ready():
    if not db_reachable():
        pytest.skip("PostgreSQL not reachable — integration test skipped")
    _ensure_database()
    _apply_migrations()


@pytest.fixture(scope="module")
def clean_db(db_ready):
    engine = create_engine(TEST_DB_URL)
    with engine.begin() as conn:
        for table in TABLES:
            conn.execute(text(f"DELETE FROM {table}"))
    yield
