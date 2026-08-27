"""内容契约测试：合法通过、不合法显式失败（§21 Phase 0 验收第三条）。"""

from __future__ import annotations

import pytest

from academic_brief.schemas.validation import ContractViolation


def test_valid_brief_passes(contracts, valid_brief):
    contracts.validate("paper-brief", valid_brief)  # 不抛即通过


@pytest.mark.parametrize(
    "mutation",
    [
        lambda b: b.update(publication_status="rumored") or b,  # 非法枚举
        lambda b: b.update(one_sentence="x" * 500) or b,  # 超 maxLength
        lambda b: b.pop("problem") or b,  # 缺必填
        lambda b: b.update(topics=[]) or b,  # minItems 1
    ],
)
def test_invalid_brief_raises(contracts, valid_brief, mutation):
    bad = mutation(dict(valid_brief))
    with pytest.raises(ContractViolation):
        contracts.validate("paper-brief", bad)


def test_violation_message_is_actionable(contracts, valid_brief):
    bad = dict(valid_brief)
    bad["confidence"] = "certain"
    with pytest.raises(ContractViolation) as exc_info:
        contracts.validate("paper-brief", bad)
    assert "paper-brief" in str(exc_info.value)
    assert exc_info.value.errors  # 错误清单非空


def test_delivery_result_requires_idempotency_key(contracts):
    with pytest.raises(ContractViolation):
        contracts.validate("delivery-result", {"channel": "feishu", "status": "sent"})
