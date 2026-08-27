"""规则分析器（Epic E3 前身）：证据引用、契约、失败显式。"""

from __future__ import annotations

import pytest

from academic_brief.agents.rule_analyzer import AnalysisError, SpanRef, WorkMeta, analyze_paper


def meta(**kw) -> WorkMeta:
    base: dict = {
        "work_id": "00000000-0000-0000-0000-000000000001",
        "title": "EnsembleSplice: ensemble deep learning model for splice site prediction",
        "abstract": "Splice site prediction is a key problem. We ensemble CNNs and achieve 98% accuracy.",
        "peer_review_status": "peer_reviewed",
        "canonical_doi": "10.1186/s12859-022-04971-w",
        "topics": ["ai_rna_splicing"],
    }
    base.update(kw)
    return WorkMeta(**base)


def spans_full() -> list[SpanRef]:
    return [
        SpanRef(
            "11111111-1111-1111-1111-111111111111",
            "Abstract",
            "Splice site prediction is a key problem. We ensemble CNNs and achieve 98% accuracy.",
        ),
        SpanRef(
            "22222222-2222-2222-2222-222222222222",
            "Background",
            "Splice site identification is a longstanding challenge in gene prediction.",
        ),
        SpanRef(
            "33333333-3333-3333-3333-333333333333",
            "Datasets",
            "We used HS3D with 140 nucleotides and the C. elegans dataset.",
        ),
        SpanRef(
            "44444444-4444-4444-4444-444444444444",
            "Deep learning",
            "Our ensemble combines CNN and LSTM components trained with Adam.",
        ),
        SpanRef(
            "55555555-5555-5555-5555-555555555555",
            "Performance evaluation",
            "The proposed model achieved 98.7% accuracy on HS3D, outperforming baselines.",
        ),
        SpanRef(
            "66666666-6666-6666-6666-666666666666",
            "Conclusion",
            "Our method improves splice site prediction; however, a limitation is the lack of tissue-specific validation, which we defer to future work.",
        ),
    ]


def test_analyze_full_text_produces_contract_valid_brief():
    brief = analyze_paper(meta(), spans_full())
    assert brief["publication_status"] == "peer_reviewed"
    assert brief["one_sentence"].startswith("Splice site prediction")
    assert brief["confidence"] == "medium"
    # 关键：finding 带证据引用，指向真实 span
    assert brief["main_findings"], "findings from performance sections with digits"
    finding = brief["main_findings"][0]
    assert finding["evidence_ref"] == "55555555-5555-5555-5555-555555555555"
    assert "98.7" in finding["statement"]
    # evidence_refs 去重引用了 problem/method/data 段
    ref_ids = {r["span_id"] for r in brief["evidence_refs"]}
    assert {
        "22222222-2222-2222-2222-222222222222",
        "33333333-3333-3333-3333-333333333333",
    } <= ref_ids
    assert brief["limitations"], "limitation sentence extracted"


def test_analyze_abstract_only_degrades_gracefully():
    brief = analyze_paper(
        meta(),
        [
            SpanRef(
                "aaaa1111-0000-0000-0000-000000000000",
                "Abstract",
                "Only abstract. We do X for Y achieving 95% F1.",
            )
        ],
    )
    assert brief["confidence"] == "low"
    assert brief["main_findings"] == []  # 摘要段不进 finding 池
    assert (
        brief["method"].startswith("Only abstract") or brief["method"] == "(全文未获取，方法段缺失)"
    )


def test_analyze_no_material_raises():
    with pytest.raises(AnalysisError, match="metadata-only"):
        analyze_paper(meta(abstract=None), [])


def test_one_sentence_length_cap():
    long_abs = "A very long sentence " * 30 + "end."
    brief = analyze_paper(
        meta(abstract=long_abs),
        [SpanRef("bbbb2222-0000-0000-0000-000000000000", "Abstract", long_abs)],
    )
    assert len(brief["one_sentence"]) <= 200
    assert brief["one_sentence"].endswith("…")


def test_preprint_status_and_topics_fallback():
    brief = analyze_paper(
        meta(peer_review_status="preprint", topics=[]),
        [SpanRef("cccc3333-0000-0000-0000-000000000000", "Abstract", "Preprint abstract here.")],
    )
    assert brief["publication_status"] == "preprint"
    assert brief["topics"] == ["uncategorized"]
