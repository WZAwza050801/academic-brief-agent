"""周度趋势检测（Phase 6）：共现硬门槛、词表锚定、执行摘要。"""

from __future__ import annotations

from academic_brief.ranking.prefilter import PrefilterConfig, TopicPack
from academic_brief.ranking.trends import (
    MIN_PAPERS_PER_TREND,
    PaperLite,
    detect_trends,
    executive_summary,
)


def pack() -> TopicPack:
    return TopicPack(
        id="ai_rna_splicing",
        version=1,
        display_name="T",
        positive_terms=[
            "splice site prediction",
            "deep learning",
            "alternative splicing",
            "transformer",
        ],
        negative_terms=["mechanical splicing"],
        venues=["Bioinformatics"],
        prefilter=PrefilterConfig(),
    )


def papers() -> list[PaperLite]:
    return [
        PaperLite(
            "w1", "Splam: splice site prediction with deep learning", "CNN method", "abstract"
        ),
        PaperLite("w2", "EnsembleSplice: splice site prediction ensembles", "LSTM method", None),
        PaperLite(
            "w3", "AlphaGenome: alternative splicing regulation", "transformer method", "abstract"
        ),
    ]


def test_trend_requires_multiple_papers():
    trends = detect_trends(pack(), papers())
    terms = {t.term for t in trends}
    assert "splice site prediction" in terms  # w1+w2 共现 → 趋势
    assert all(t.size >= MIN_PAPERS_PER_TREND for t in trends)
    # "deep learning" 只在 w1 出现（w2 method 无、abstract None）→ 不构成趋势
    assert "deep learning" not in terms


def test_trend_note_is_explainable():
    trends = detect_trends(pack(), papers())
    t = next(x for x in trends if x.term == "splice site prediction")
    note = t.render_note()
    assert "2 篇" in note and "splice site prediction" in note
    assert "Splam" in note and "EnsembleSplice" in note  # 引用具体论文（多证据 §21）


def test_no_trend_with_single_paper():
    trends = detect_trends(pack(), [papers()[0]])
    assert trends == []


def test_max_trends_capped():
    many = [
        PaperLite(
            f"w{i}",
            f"paper {i} on splice site prediction and alternative splicing and deep learning benchmark",
            "m",
            "a",
        )
        for i in range(10)
    ]
    trends = detect_trends(pack(), many)
    assert len(trends) <= 3


def test_executive_summary():
    s = executive_summary(12, {"ai_rna_splicing": 10, "medical_imaging_cv": 2}, 5, 3, 7)
    assert "12 篇" in s and "3 个共现趋势" in s and "7 条" in s
