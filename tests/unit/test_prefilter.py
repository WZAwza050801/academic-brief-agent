"""确定性预筛打分（§10.1 第一阶段）。"""

from __future__ import annotations

import pytest

from academic_brief.ranking.prefilter import PrefilterConfig, TopicPack, score_work


@pytest.fixture()
def pack() -> TopicPack:
    return TopicPack(
        id="t",
        version=1,
        display_name="T",
        positive_terms=["splice site prediction", "alternative splicing", "SpliceAI"],
        negative_terms=["mechanical splicing", "wire rope"],
        venues=["Bioinformatics"],
        prefilter=PrefilterConfig(min_positive_hits=1, negative_override_hits=3),
    )


def test_positive_passes_with_multiple_hits(pack):
    r = score_work(
        pack, title="SpliceAI-like tool for splice site prediction", abstract=None, venue_name=None
    )
    assert r.passed and r.score == 2.0
    assert sorted(r.matched_positive) == ["SpliceAI", "splice site prediction"]


def test_negative_dominates_and_rejects(pack):
    r = score_work(
        pack,
        title="Mechanical splicing of wire rope under load",
        abstract="rope splicing analysis",
        venue_name=None,
    )
    assert not r.passed and r.negative_hits >= 2


def test_negative_override_with_strong_positive(pack):
    # 正向命中 ≥3 压过一次负向碰撞（§配置）
    r = score_work(
        pack,
        title="SpliceAI improves alternative splicing and splice site prediction despite a mechanical splicing analogy",
        abstract=None,
        venue_name=None,
    )
    assert r.positive_hits >= 3
    assert r.passed


def test_venue_bonus_and_plural(pack):
    r = score_work(
        pack,
        title="Alternative splicings across tissues",
        abstract=None,
        venue_name="Bioinformatics",
    )
    # "alternative splicing" 复数匹配 + 期刊加分
    assert r.positive_hits == 1 and r.venue_matched and r.score == 1.5


def test_no_positive_no_pass(pack):
    r = score_work(
        pack, title="Totally unrelated paper on quantum computing", abstract=None, venue_name=None
    )
    assert not r.passed and r.score == 0.0


def test_abstract_none_does_not_crash(pack):
    r = score_work(pack, title="splicing", abstract=None, venue_name=None)
    assert r is not None  # 词不在表内（裸 splicing 不是 term）→ 不通过也必须显式
    assert not r.passed
