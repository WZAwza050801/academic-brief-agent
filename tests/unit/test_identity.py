"""身份归一纯函数测试（§7.1）。"""

from __future__ import annotations

import pytest

from academic_brief.normalization.identity import (
    dedup_priority,
    normalize_arxiv_id,
    normalize_doi,
    normalize_pmid,
    title_key,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://doi.org/10.1038/S41592-026-09999-9", "10.1038/s41592-026-09999-9"),
        ("DOI:10.1038/S41592-026-09999-9", "10.1038/s41592-026-09999-9"),
        ("10.1038/s41592-026-09999-9", "10.1038/s41592-026-09999-9"),
        (None, None),
        ("", None),
        ("not-a-doi", None),  # 不合法即拒绝，不猜（§3.1 失败显式）
        ("11.1038/s41592-026-09999-9", None),
    ],
)
def test_normalize_doi(raw, expected):
    assert normalize_doi(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2608.12345", "2608.12345"),
        ("2608.12345v2", "2608.12345v2"),
        ("2608.123", None),
        (None, None),
    ],
)
def test_normalize_arxiv(raw, expected):
    assert normalize_arxiv_id(raw) == expected


def test_normalize_pmid():
    assert normalize_pmid("40123456") == "40123456"
    assert normalize_pmid(" 40123456 ") == "40123456"
    assert normalize_pmid("PMC123") is None
    assert normalize_pmid(None) is None


def test_title_key_collapses_whitespace_and_case():
    assert title_key("Deep   Learning, for Splicing!") == title_key("deep learning for splicing")


def test_dedup_priority_extracts_first_author_and_year():
    norm = dedup_priority(
        {
            "title": "  Some   Title ",
            "canonical_doi": "https://doi.org/10.1038/X",
            "authors": [{"display_name": "  Alice   Chen "}],
            "dates": {"published_online_at": "2026-08-26"},
        }
    )
    assert norm["canonical_doi"] == "10.1038/x"
    assert norm["title"] == "Some Title"
    assert norm["first_author_lower"] == "alice chen"
    assert norm["year"] == "2026"


def test_match_sql_priority_order():
    norm = dedup_priority(
        {
            "title": "T",
            "canonical_doi": "10.1038/x",
            "pmid": "1",
            "authors": [{"display_name": "A"}],
            "dates": {},
        }
    )
    rules = [rule for rule, _ in match_sql_safe(norm)]
    assert rules[0] == "doi"
    assert "external_id" in rules


def match_sql_safe(norm):
    from academic_brief.normalization.identity import match_sql

    return match_sql(norm)
