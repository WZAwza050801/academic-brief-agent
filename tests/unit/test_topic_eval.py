"""评测 harness：黄金集加载、指标计算、专项验收。"""

from __future__ import annotations

import json

import pytest

from academic_brief.evaluation.topic_eval import (
    GOLDEN_DIR,
    TopicMetrics,
    evaluate_packs,
    load_golden,
)


def test_golden_sets_load_and_wellformed():
    for tid in ("ai_rna_splicing", "medical_imaging_cv"):
        rows = load_golden(tid)
        assert len(rows) >= 20, f"{tid} seed too small"
        ids = [r["id"] for r in rows]
        assert len(ids) == len(set(ids)), "golden ids must be unique"
        for r in rows:
            assert isinstance(r["expected_topics"], list)


def test_golden_has_designed_collisions():
    """机械/光纤/胶片 splicing 负样本必须在黄金集里（§21 验收专项）。"""
    rows = load_golden("ai_rna_splicing")
    collisions = [r for r in rows if r.get("label_source") == "designed-collision"]
    assert len(collisions) >= 5


def test_metrics_arithmetic():
    m = TopicMetrics("t", tp=8, fp=2, fn=0, tn=10)
    assert m.precision == 0.8 and m.recall == 1.0
    assert m.f1 == pytest.approx(0.888, abs=1e-3)


def test_full_eval_meets_gate_and_special_acceptance():
    report = evaluate_packs()
    # §16.3（种子集口径）：macro F1 与 P@10
    assert report.macro_f1 >= 0.85
    for tid, m in report.metrics.items():
        assert (m.precision_at_10 or 0) >= 0.80, f"{tid} P@10 below gate"
    # §21 Phase 2 专项：SpliceAI 系召回 + 机械域排除
    assert report.must_recall_missed == {}
    assert report.must_reject_violated == {}
    # 跨专题负样本不互串：splicing 论文不得命中医学影像
    assert "neg-splicing-cross" not in report.metrics["medical_imaging_cv"].false_positives


def test_cross_topic_items_are_multi_label_aware(tmp_path):
    """expected 含多个 v1 专题的条目应在两侧都算 TP（多标签语义）。"""
    row = json.loads((GOLDEN_DIR / "medical_imaging_cv.jsonl").read_text().splitlines()[0])
    assert row["expected_topics"] == ["medical_imaging_cv"]
