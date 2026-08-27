"""端到端集成测试：需要本地 PostgreSQL（CI 用 pgvector service 容器）。

pytest.mark.integration：无数据库时跳过而不是失败（§13.2 来源故障不污染其他测试）。
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine, text

from academic_brief.config import load_settings
from academic_brief.workflows.phase0_smoke import run_phase0

pytestmark = pytest.mark.integration


def _db_reachable() -> bool:
    try:
        engine = create_engine(load_settings().db_url, pool_pre_ping=True)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - 连接探测本就要吞掉一切错误
        return False


@pytest.fixture(scope="module")
def db_ready():
    if not _db_reachable():
        pytest.skip("PostgreSQL not reachable — integration test skipped")


@pytest.fixture(scope="module")
def clean_db(db_ready):
    """模块级清库：保证断言基于已知状态。"""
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
        ):
            conn.execute(text(f"DELETE FROM {table}"))
    yield


def test_phase0_acceptance(clean_db, tmp_path):
    """验收：模拟论文 → 数据库 → 模拟快报 → HTML；重跑幂等（§21 Phase 0）。"""
    settings = load_settings()
    fixture = settings.repo_root / "tests" / "golden" / "paper_fixture.json"

    r1 = run_phase0(fixture, settings)
    assert r1.html_path.exists()
    html = r1.html_path.read_text(encoding="utf-8")
    assert "SpliceTransformer" in html

    expected = json.loads(fixture.read_text(encoding="utf-8"))["expected"]
    assert r1.works_count == expected["works_count"]

    # 重跑：同一 work，不新增（§21 验收第二条）
    r2 = run_phase0(fixture, settings)
    assert r2.work_id == r1.work_id
    assert r2.works_count == expected["works_count"]
