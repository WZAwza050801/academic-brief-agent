"""高优先级提醒门禁（§10.3）：默认拒绝、24h 去重、措辞纪律。"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from academic_brief.verification.alert_gate import (
    BANNED_WORDS,
    assert_no_banned_words,
)


class _FakeWork:
    def __init__(self, **kw):
        self.id = uuid.uuid4()
        self.abstract = "We present a method achieving 95% accuracy."
        self.canonical_doi = "10.1/x"
        self.pmid = None
        self.arxiv_id = None
        self.retraction_status = "normal"
        for k, v in kw.items():
            setattr(self, k, v)


class _FakeSession:
    """major_alert_gate 只用 session 执行 24h 去重查询；空实现走'无近期提醒'路径。"""

    def execute(self, *_a, **_kw):
        class _Empty:
            def scalars(self):
                return self

            def first(self):
                return None

            def all(self):
                return []

        return _Empty()


def _brief(confidence="medium"):
    return {"confidence": confidence, "one_sentence": "x"}


def _gate(work, **kw):
    from academic_brief.verification.alert_gate import major_alert_gate

    return major_alert_gate(
        _FakeSession(),
        work,
        brief=kw.pop("brief", _brief()),
        relevance_score=kw.pop("relevance_score", 3.0),
        community_score=kw.pop("community_score", 0.8),
        community_band=kw.pop("community_band", "high"),
        now=datetime(2026, 8, 27, 12, 0, tzinfo=UTC),
        **kw,
    )


def test_gate_passes_default_wording_at_threshold():
    """社区分过线（0.8）但未达显著突出（0.85）→ 默认措辞。"""
    d = _gate(_FakeWork())
    assert d.passed
    assert d.title_word == "高优先级论文提醒"


def test_gate_uses_major_wording_only_for_strong_signal():
    d = _gate(_FakeWork(), community_score=0.9)
    assert d.passed and d.title_word == "重大进展"


def test_gate_rejects_low_confidence_material():
    """仅摘要级材料（confidence low）不足以发提醒（§10.3 条款 4）。"""
    d = _gate(_FakeWork(), brief=_brief(confidence="low"))
    assert not d.passed and any("置信度" in r for r in d.reasons)


def test_gate_rejects_low_relevance():
    d = _gate(_FakeWork(), relevance_score=1.0)
    assert not d.passed and any("相关性" in r for r in d.reasons)


def test_gate_rejects_no_abstract():
    d = _gate(_FakeWork(abstract=None))
    assert not d.passed and any("摘要" in r for r in d.reasons)


def test_gate_rejects_no_identifiers():
    d = _gate(_FakeWork(canonical_doi=None, pmid=None, arxiv_id=None))
    assert not d.passed and any("标识符" in r for r in d.reasons)


def test_gate_rejects_retracted():
    d = _gate(_FakeWork(retraction_status="retracted"))
    assert not d.passed and "retracted" in d.rationale_text


def test_gate_rejects_low_community():
    d = _gate(_FakeWork(), community_score=0.3, community_band="low")
    assert not d.passed and any("社区分" in r for r in d.reasons)


def test_banned_words_guard():
    assert_no_banned_words("高优先级论文提醒：某工作值得关注")
    with pytest.raises(ValueError, match="§10.3"):
        assert_no_banned_words(f"重大{BANNED_WORDS[0]}！")
    with pytest.raises(ValueError):
        assert_no_banned_words("revolutionary method")
