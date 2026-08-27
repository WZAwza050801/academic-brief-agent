"""数值核验（E4-lite）。"""

from __future__ import annotations

from academic_brief.verification.numeric_check import check_findings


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
