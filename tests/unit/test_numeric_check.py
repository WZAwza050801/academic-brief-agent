"""数值核验（E4-lite）。"""

from __future__ import annotations

from academic_brief.verification.numeric_check import check_findings, check_narrative_fields


def test_consistent_numbers_pass():
    spans = {"s1": "The model achieved 98.7% accuracy and 97.1% specificity on HS3D."}
    findings = [{"statement": "达到 98.7% 准确率与 97.1% 特异度。", "evidence_ref": "s1"}]
    assert check_findings(findings, spans) == []


def test_fabricated_number_rejected():
    spans = {"s1": "The model achieved 98.7% accuracy."}
    findings = [{"statement": "达到 99.5% 准确率。", "evidence_ref": "s1"}]
    v = check_findings(findings, spans)
    assert len(v) == 1 and v[0].number == "99.5"


def test_missing_span_rejected():
    findings = [{"statement": "任何话", "evidence_ref": "nope"}]
    v = check_findings(findings, {"s1": "x"})
    assert v[0].evidence_ref == "<missing-span>"


def test_leading_zero_forms_matched():
    spans = {"s1": "AUC of 0.952 was achieved."}
    findings = [{"statement": "AUC 0.952。", "evidence_ref": "s1"}]
    assert check_findings(findings, spans) == []


# ---- S3：叙事字段核验（§13.1 所有精确数字均可在证据中找到）----


def test_narrative_number_found_in_any_span_passes():
    spans = {
        "s1": "We combine CNN and LSTM.",
        "s2": "The model achieved 98.7% accuracy on HS3D.",
    }
    texts = {"method": "集成模型在 HS3D 上达到 98.7% 准确率。"}
    assert check_narrative_fields(texts, spans) == []


def test_narrative_fabricated_number_rejected():
    spans = {"s1": "The model achieved 98.7% accuracy."}
    texts = {"one_sentence": "准确率提升到 99.9%。"}
    v = check_narrative_fields(texts, spans)
    assert len(v) == 1 and v[0].number == "99.9" and v[0].evidence_ref == "<field:one_sentence>"


def test_narrative_year_exempt_but_measure_checked():
    spans = {"s1": "Published 2024. Accuracy 98.7%."}
    ok = {"one_sentence": "2024 年发表。"}  # 年份豁免
    assert check_narrative_fields(ok, spans) == []
    bad = {"one_sentence": "2019 年发表。"}  # 2019 也是年份 → 豁免（上下文数字）
    assert check_narrative_fields(bad, spans) == []
    strict = {"one_sentence": "准确率 91.2%。"}  # 精确度量不在证据 → 拦截
    v = check_narrative_fields(strict, spans)
    assert v[0].number == "91.2"


def test_narrative_no_spans_means_no_check():
    # 无授权证据（如纯摘要降级场景由调用方决定）；函数不凭空拦截
    assert check_narrative_fields({"method": "准确率 99.9%"}, {}) == []
