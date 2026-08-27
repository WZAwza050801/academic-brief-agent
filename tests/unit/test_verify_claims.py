"""verify_claims 独立 DAG 步骤测试（§14.2；审查 P1-3）。

要点：rule 路径（findings 为 span 切片）空真也必须执行且通过；
任何路径产出的不可核验数字都会被独立步骤抓住（防 drift）。
"""

from __future__ import annotations

from academic_brief.agents.rule_analyzer import SpanRef
from academic_brief.verification.verify_claims import verify_claims


def _brief(**overrides) -> dict:
    base = {
        "paper_id": "w-1",
        "one_sentence": "集成模型达到 98.7% 准确率。",
        "problem": "剪接位点预测。",
        "method": "CNN 与 LSTM 集成。",
        "data_and_evaluation": "HS3D 数据集。",
        "why_now": None,
        "main_findings": [
            {"statement": "Accuracy of 98.7% on HS3D.", "evidence_ref": "s1"}
        ],
        "limitations": [],
    }
    base.update(overrides)
    return base


SPANS = {
    "w-1": {
        "s1": "The ensemble achieved 98.7% accuracy on HS3D with 12,000 sites.",
        "s2": "We combine CNN and LSTM feature extractors.",
    }
}


def test_rule_style_brief_passes_vacuously():
    """findings 是 span 原文切片、叙事数字来自 span → 空真通过。"""
    verdicts = verify_claims({"w-1": _brief()}, SPANS)
    assert len(verdicts) == 1 and verdicts[0].ok
    assert verdicts[0].work_id == "w-1"


def test_fabricated_finding_number_rejected():
    bad = _brief(
        main_findings=[{"statement": "Accuracy of 99.9% on HS3D.", "evidence_ref": "s1"}]
    )
    verdicts = verify_claims({"w-1": bad}, SPANS)
    assert not verdicts[0].ok
    assert any(v.number == "99.9" for v in verdicts[0].violations)


def test_fabricated_narrative_number_rejected():
    bad = _brief(method="参数量 1.7B 的集成网络。")  # 1.7 不在任何授权 span
    verdicts = verify_claims({"w-1": bad}, SPANS)
    assert not verdicts[0].ok
    assert any(v.number == "1.7" for v in verdicts[0].violations)


def test_missing_spans_make_numbers_unverifiable():
    """缺授权证据时含非平凡数字 → 必然违规（诚实失败，不空真放行）。"""
    verdicts = verify_claims({"w-1": _brief()}, {})
    assert not verdicts[0].ok


def test_spanref_list_input_accepted():
    """分析循环里顺手的是 SpanRef 列表：与 dict 等价。"""
    spans = [SpanRef(k, "Abstract", v) for k, v in SPANS["w-1"].items()]
    verdicts = verify_claims({"w-1": _brief()}, {"w-1": spans})
    assert verdicts[0].ok


def test_multiple_works_independent_verdicts():
    ok = _brief()
    bad = _brief(one_sentence="准确率 96.3%。", paper_id="w-2")
    verdicts = verify_claims({"w-1": ok, "w-2": bad}, {"w-1": SPANS["w-1"], "w-2": SPANS["w-1"]})
    by_id = {v.work_id: v for v in verdicts}
    assert by_id["w-1"].ok and not by_id["w-2"].ok
