"""完整周期离线集成（H1）：cycle 模块串联四步，错误不中断整周期。"""

from __future__ import annotations

import uuid

import pytest

from academic_brief.workflows.cycle import run_full_daily_cycle

pytestmark = pytest.mark.integration


def test_cycle_offline_end_to_end(clean_db):
    result = run_full_daily_cycle(live=False, run_id=str(uuid.uuid4()))
    text = result.render_text()
    assert "mode=offline" in text
    assert result.discovery is not None and len(result.discovery.ok_sources) >= 3
    assert result.fulltext is not None and result.fulltext.spans_created > 0
    assert result.tagging is not None and result.tagging.tagged > 0
    assert result.digest is not None and result.digest.items > 0
    assert result.digest.html_path and "daily-" in result.digest.html_path
    assert result.errors == []
    # 再跑一轮：当日封闭 → 幂等跳过
    result2 = run_full_daily_cycle(live=False, run_id=str(uuid.uuid4()))
    assert result2.digest is not None and result2.digest.skipped_rerun
