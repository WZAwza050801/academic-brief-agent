"""GitHub 信号与社区评分（Epic F2/F4，全部离线夹具）。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from academic_brief.ranking.community import (
    CommunityScore,
    no_signal_score,
    score_github,
    velocity_bucket,
)
from academic_brief.sources.github_signals import GithubSignalAdapter, parse_search_response

FIX = Path(__file__).parents[1] / "fixtures" / "community"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_search_match_splam_high_confidence():
    import json

    obs = parse_search_response(
        json.loads(fixture("gh_search_splam.json")),
        "Splam: a deep-learning-based splice site predictor that improves spliced alignments",
    )
    assert obs is not None
    assert obs.repo_full_name == "Kuanhao-Chao/splam"
    assert obs.stars >= 50
    assert "splam" in obs.matched_terms
    assert obs.confidence in ("high", "medium")


def test_search_nomatch_returns_none():
    import json

    obs = parse_search_response(
        json.loads(fixture("gh_search_nomatch.json")),
        "Decoding splicing variants in high-throughput sequencing",
    )
    assert obs is None


def test_adapter_offline_via_static_transport():
    from academic_brief.sources.base import StaticTransport

    t = StaticTransport({"search/repositories": fixture("gh_search_splam.json")})
    adapter = GithubSignalAdapter(t)
    obs = adapter.observe_for_title(
        "Splam: a deep-learning-based splice site predictor",
        observed_at=datetime(2026, 8, 27, tzinfo=UTC),
    )
    assert obs is not None and obs.repo_full_name == "Kuanhao-Chao/splam"
    payload = obs.to_community_payload(datetime(2026, 8, 27, tzinfo=UTC))
    # §9.3 全字段
    for key in ("source", "observed_at", "window_hours", "raw_value", "evidence_url", "confidence"):
        assert key in payload
    assert payload["window_hours"] > 24 * 365  # 2022 年建的仓库


def test_velocity_bucket_bands():
    assert velocity_bucket(2.0) == 1.0
    assert velocity_bucket(0.3) == 0.8
    assert velocity_bucket(0.03) == 0.5
    assert velocity_bucket(0.01) == 0.25
    assert velocity_bucket(0) == 0.0


def test_score_github_velocity_not_cumulative():
    """§9.3 铁律：速度而非累计——老仓库高 star 不等于高社区分。"""
    from academic_brief.sources.github_signals import GithubObservation

    now = datetime(2026, 8, 27, tzinfo=UTC)
    old_slow = GithubObservation(
        "a/old",
        "https://github.com/a/old",
        stars=800,
        forks=80,
        open_issues=2,
        created_at="2018-01-01T00:00:00Z",
        pushed_at="2018-06-01T00:00:00Z",
        description="old tool",
        confidence="high",
        matched_terms=["old"],
    )
    new_fast = GithubObservation(
        "a/new",
        "https://github.com/a/new",
        stars=30,
        forks=5,
        open_issues=3,
        created_at="2026-08-01T00:00:00Z",
        pushed_at="2026-08-26T00:00:00Z",
        description="new tool",
        confidence="high",
        matched_terms=["new"],
    )
    s_old = score_github(old_slow, now)
    s_new = score_github(new_fast, now)
    assert s_new.score > s_old.score, (
        "new fast repo must outrank old dormant one despite fewer stars"
    )
    # components 可解释
    assert "stars_per_day" in s_new.components and "match_confidence" in s_new.components


def test_score_medium_match_discounted():
    from academic_brief.sources.github_signals import GithubObservation

    now = datetime(2026, 8, 27, tzinfo=UTC)
    high = GithubObservation(
        "a/x",
        "u",
        30,
        3,
        1,
        "2026-08-01T00:00:00Z",
        "2026-08-26T00:00:00Z",
        "d",
        confidence="high",
        matched_terms=["x"],
    )
    med = GithubObservation(
        "a/x",
        "u",
        30,
        3,
        1,
        "2026-08-01T00:00:00Z",
        "2026-08-26T00:00:00Z",
        "d",
        confidence="medium",
        matched_terms=["x"],
    )
    assert score_github(high, now).score > score_github(med, now).score


def test_no_signal_explicit_zero():
    s = no_signal_score()
    assert s.score == 0.0 and s.band == "low"
    assert "no community signal" in str(s.components)


def test_bands():
    assert CommunityScore(0.8, {}, []).band == "high"
    assert CommunityScore(0.5, {}, []).band == "medium"
    assert CommunityScore(0.1, {}, []).band == "low"
