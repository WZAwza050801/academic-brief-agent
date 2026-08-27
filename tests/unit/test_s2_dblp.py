"""Semantic Scholar 引用信号 + DBLP 会议发现（§9.1/§5.1B）。全离线夹具。"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from academic_brief.ranking.community import (
    combine_signals,
    score_citations,
    score_github,
)
from academic_brief.sources.base import AdapterError, StaticTransport
from academic_brief.sources.dblp import DblpAdapter, parse_dblp_hit
from academic_brief.sources.github_signals import GithubObservation
from academic_brief.sources.s2_signals import SemanticScholarAdapter, parse_s2_paper

FIX = Path(__file__).parents[1] / "fixtures" / "sources"


# ---------- S2 引用信号 ----------


def test_s2_parse_and_payload():
    doc = json.loads((FIX / "s2_paper.json").read_text())
    obs = parse_s2_paper(doc, "10.1186/s12859-022-04971-w")
    assert obs.citation_count == 20 and obs.influential_citation_count == 2
    payload = obs.to_community_payload(datetime(2026, 8, 27, tzinfo=UTC))
    assert payload["source"] == "semantic_scholar"
    assert payload["raw_value"]["citation_count"] == 20
    assert payload["evidence_url"].startswith("https://")


def test_s2_adapter_404_is_no_signal():
    t = StaticTransport({})  # 未知 URL → 404
    assert SemanticScholarAdapter(t).observe_for_doi("10.9999/none") is None


def test_s2_adapter_fixture_path():
    t = StaticTransport({"graph/v1/paper": (FIX / "s2_paper.json").read_text()})
    obs = SemanticScholarAdapter(t).observe_for_doi("10.1186/s12859-022-04971-w")
    assert obs is not None and obs.citation_count == 20


def test_s2_http_error_raises():
    class Failing:
        def get(self, url, params=None):
            from academic_brief.sources.base import Response

            return Response(503, "down")

    with pytest.raises(AdapterError):
        SemanticScholarAdapter(Failing()).observe_for_doi("10.1/x")


# ---------- 引用速度评分 ----------


def test_citation_velocity_not_cumulative():
    now = datetime(2026, 8, 27, tzinfo=UTC)
    # 慢而多：4 年 48 引 ≈ 1/月 —— 快节奏；5 年 10 引 ≈ 0.17/月 —— 中等
    fast = score_citations(48, 3, "2022-08-01", now)
    slow = score_citations(10, 0, "2021-08-01", now)
    assert fast.score > slow.score
    assert fast.components["citations_per_month"] == pytest.approx(1.0, abs=0.05)


def test_combine_takes_strongest_and_confirms():
    now = datetime(2026, 8, 27, tzinfo=UTC)
    gh = score_github(
        GithubObservation(
            "a/b",
            "u",
            61,
            6,
            1,
            "2022-10-24T00:00:00Z",
            "2026-07-29T00:00:00Z",
            "d",
            "high",
            ["splam"],
        ),
        now,
    )
    cite = score_citations(20, 2, "2022-10-06", now)
    combined = combine_signals(gh, cite, confirmed=True)
    assert combined.score >= max(gh.score, cite.score)
    assert combined.components["cross_source_confirmation"] == 0.1


def test_combine_all_none():
    assert combine_signals(None, None, confirmed=False).score == 0.0


# ---------- DBLP 会议发现 ----------


def test_dblp_parse_hit_with_and_without_doi():
    with_doi = parse_dblp_hit(
        {
            "title": "SegQC: segmentation QC",
            "venue": "Medical Image Anal.",
            "year": "2025",
            "doi": "https://doi.org/10.1016/j.media.2025.1",
            "authors": {"author": [{"text": "Alice"}, {"text": "Bob"}]},
            "key": "j/media/1",
        }
    )
    assert with_doi["doi"] == "10.1016/j.media.2025.1"
    assert with_doi["peer_review_status"] == "peer_reviewed"
    assert with_doi["dates"]["issue_date"] == "2025"
    assert [a["display_name"] for a in with_doi["authors"]] == ["Alice", "Bob"]
    no_doi = parse_dblp_hit({"title": "Conf paper", "venue": "MICCAI", "year": "2024"})
    assert no_doi["doi"] is None and no_doi["venue"]["name"] == "MICCAI"


def test_dblp_discover_offline():
    t = StaticTransport({"publ/api": (FIX / "dblp_publ.json").read_text()})
    batch = DblpAdapter(t, query="medical image segmentation").discover(cursor=None)
    assert len(batch.items) >= 3
    assert all(i.source_id == "dblp" for i in batch.items)
    assert any(i.payload.get("doi") for i in batch.items)
    assert any(i.payload.get("venue", {}).get("name") for i in batch.items)


def test_dblp_malformed_title_skipped():
    assert parse_dblp_hit({"title": "  ", "year": "2024"}) is None
