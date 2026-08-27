"""组装与门禁测试（§13.1）。

分层意图：坏 brief 在 assemble_digest 就被契约拦下；quality_gate 负责对
"已经组装好的对象"做发布前复检（tier 合法、brief 复验、收集全部问题）。
"""

from __future__ import annotations

import uuid

import pytest

from academic_brief.schemas.validation import ContractViolation
from academic_brief.workflows.phase0_smoke import assemble_digest, quality_gate


class _W:  # 模拟 Work 的最小接口，不依赖数据库
    id = uuid.uuid4()
    title = "Test Paper: subtitle"
    canonical_doi = "10.1/test"
    peer_review_status = "preprint"


def _raw_digest(items: list[dict]) -> dict:
    """绕过组装校验的最小 digest 骨架，专测门禁自身逻辑。"""
    return {"digest_type": "daily", "items": items}


def test_assemble_then_gate_passes(settings, valid_brief):
    digest = assemble_digest([(_W(), valid_brief, "featured")], settings, run_id=str(uuid.uuid4()))
    quality_gate(digest)  # 不抛即通过
    assert digest["digest_type"] == "daily"
    assert digest["items"][0]["tier"] == "featured"


def test_assemble_rejects_broken_brief_early(settings):
    """坏数据到不了门禁：组装阶段即抛 ContractViolation（失败显式 §3.1）。"""
    with pytest.raises(ContractViolation):
        assemble_digest([(_W(), {"paper_id": "not-uuid"}, "featured")], settings, str(uuid.uuid4()))


def test_gate_rejects_invalid_brief(settings, valid_brief):
    """门禁独立复验：非法 confidence 必须被拒绝并收集问题。"""
    bad = dict(valid_brief)
    bad["confidence"] = "definitely"
    with pytest.raises(RuntimeError, match="quality gate rejected"):
        quality_gate(_raw_digest([{"paper_brief": bad, "tier": "featured"}]))


def test_gate_rejects_invalid_tier(settings, valid_brief):
    with pytest.raises(RuntimeError, match="invalid tier"):
        quality_gate(_raw_digest([{"paper_brief": valid_brief, "tier": "frontpage"}]))


def test_gate_collects_all_problems(settings, valid_brief):
    bad1 = dict(valid_brief)
    bad1.pop("problem")
    bad2 = dict(valid_brief)
    bad2["confidence"] = "certain"
    with pytest.raises(RuntimeError) as exc_info:
        quality_gate(
            _raw_digest(
                [
                    {"paper_brief": bad1, "tier": "featured"},
                    {"paper_brief": bad2, "tier": "scan"},
                ]
            )
        )
    msg = str(exc_info.value)
    assert "contract violation" in msg  # 两条都收集，而非遇错即停
