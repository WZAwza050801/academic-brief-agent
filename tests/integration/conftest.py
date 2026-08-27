"""集成测试共享：数据库可达探测 + 模块级清库。"""

from __future__ import annotations

import pytest
from sqlalchemy import create_engine, text

from academic_brief.config import load_settings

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
)


def db_reachable() -> bool:
    try:
        engine = create_engine(load_settings().db_url, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture(scope="module")
def db_ready():
    if not db_reachable():
        pytest.skip("PostgreSQL not reachable — integration test skipped")


@pytest.fixture(scope="module")
def clean_db(db_ready):
    engine = create_engine(load_settings().db_url)
    with engine.begin() as conn:
        for table in TABLES:
            conn.execute(text(f"DELETE FROM {table}"))
    yield
