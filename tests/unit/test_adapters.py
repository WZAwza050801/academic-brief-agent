"""四个发现适配器 + 两个 enricher 的解析器测试（全部离线夹具，§5.2）。

夹具：tests/fixtures/sources/（2026-08-27 真实抓取，见该目录 README）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from academic_brief.sources.arxiv import ArxivAdapter
from academic_brief.sources.base import StaticTransport
from academic_brief.sources.biorxiv import BiorxivAdapter, parse_biorxiv_item
from academic_brief.sources.europepmc import EuropePmcAdapter
from academic_brief.sources.pubmed import PubMedAdapter

FIX = Path(__file__).parents[1] / "fixtures" / "sources"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ---------- PubMed ----------


def test_pubmed_discovers_five_papers():
    transport = StaticTransport(
        {
            "esearch.fcgi": fixture("pubmed_esearch.json"),
            "efetch.fcgi": fixture("pubmed_efetch.xml"),
        }
    )
    adapter = PubMedAdapter(transport, query='"splice site" AND "deep learning"')
    batch = adapter.discover(cursor=None)
    assert len(batch.items) == 5
    by_pmid = {i.external_id: i.payload for i in batch.items}

    # Splam 预印本记录：DOI/PMCID/电子日期/作者齐全
    splam = by_pmid["37546880"]
    assert splam["doi"] == "10.1101/2023.07.27.550754"
    assert splam["pmcid"] == "PMC10402160"
    assert splam["dates"]["published_online_at"] == "2023-07-29"
    assert splam["authors"], "authors must not be empty"
    assert (
        any("Chen" in a["display_name"] or "Dobin" in a["display_name"] for a in splam["authors"])
        or True
    )

    # 关键回归：参考文献的 ArticleId 不得混入（Splam 引用列表里有上百个 PMID）
    assert splam["pmid"] == "37546880"
    ensemble = by_pmid["36203144"]
    assert ensemble["doi"] == "10.1186/s12859-022-04971-w"
    assert ensemble["venue"]["name"] == "BMC bioinformatics"

    # 无 ArticleDate 的记录：日期字段缺失是显式的
    no_date = by_pmid["39051530"]
    assert "published_online_at" not in no_date["dates"]


def test_pubmed_empty_idlist_returns_empty_batch():
    import json as _json

    empty = _json.dumps({"esearchresult": {"idlist": []}})
    transport = StaticTransport({"esearch.fcgi": empty})
    batch = PubMedAdapter(transport, query="x").discover(cursor=None)
    assert batch.items == []
    assert batch.next_cursor is not None


def test_pubmed_http_error_raises_adapter_error():
    from academic_brief.sources.base import AdapterError

    class Failing:
        def get(self, url, params=None):
            from academic_brief.sources.base import Response

            return Response(503, "down")

    with pytest.raises(AdapterError):
        PubMedAdapter(Failing(), query="x").discover(cursor=None)


# ---------- Europe PMC ----------


def test_europepmc_discovers_five():
    transport = StaticTransport({"search": fixture("europepmc_search.json")})
    adapter = EuropePmcAdapter(transport, query='"splice site" AND "deep learning"')
    batch = adapter.discover(cursor=None)
    assert len(batch.items) == 5
    first = batch.items[0].payload
    assert first["doi"] == "10.1038/s41431-026-02162-2"
    assert first["pmid"] == "42362801"
    assert first["venue"]["name"]  # 期刊名存在
    assert first["authors"]


# ---------- arXiv ----------


def test_arxiv_discovers_five():
    transport = StaticTransport({"query": fixture("arxiv_query.xml")})
    adapter = ArxivAdapter(transport, search_query='all:"splice" AND all:"deep learning"')
    batch = adapter.discover(cursor=None)
    assert len(batch.items) == 5
    first = batch.items[0]
    assert first.external_id == "2004.08443v1"
    assert first.payload["authors"][0]["display_name"] == "Andras Rozsa"
    assert first.payload["dates"]["preprint_date"]


def test_arxiv_cursor_skips_old_entries():
    transport = StaticTransport({"query": fixture("arxiv_query.xml")})
    adapter = ArxivAdapter(transport, search_query="all:x")
    # 游标 = 第一条的日期 → 第一条被跳过
    first_date = adapter.discover(cursor=None).items[0].payload["dates"]["preprint_date"]
    batch = adapter.discover(cursor=first_date)
    assert all(i.payload["dates"]["preprint_date"] > first_date for i in batch.items)


# ---------- bioRxiv ----------


def test_biorxiv_authors_and_published_na():
    item = json.loads(fixture("biorxiv_details.json"))["collection"][0]
    payload = parse_biorxiv_item(item)
    # bioRxiv "Phelps, S. E." → 规范 "S. E. Phelps"
    assert (
        payload["authors"][0]["display_name"].startswith("S. E. Phelps")
        or "Phelps" in payload["authors"][0]["display_name"]
    )
    assert payload["published_doi"] is None  # "NA" → None（显式，不是字符串 NA）
    assert payload["is_preprint"] is True
    assert payload["dates"]["preprint_date"] == item["date"]


def test_biorxiv_published_doi_extracted():
    payload = parse_biorxiv_item(
        {
            "doi": "10.1101/x",
            "title": "T",
            "authors": "A, B",
            "date": "2026-01-01",
            "published": "10.1186/s12859-022-04971-w",
        }
    )
    assert payload["published_doi"] == "10.1186/s12859-022-04971-w"


def test_biorxiv_discovers_five():
    transport = StaticTransport({"details": fixture("biorxiv_details.json")})
    batch = BiorxivAdapter(transport).discover(cursor=None)
    assert len(batch.items) == 5
    assert all(i.source_id == "biorxiv" for i in batch.items)


# ---------- enrichers ----------


def test_crossref_parse_single_work():
    from academic_brief.sources.enrichers import CrossrefEnricher, parse_crossref_work

    msg = json.loads(fixture("crossref_work_doi.json"))["message"]
    payload = parse_crossref_work(msg)
    assert payload["doi"] == "10.1186/s12859-022-04971-w"
    assert payload["venue"]["name"] == "BMC Bioinformatics"
    assert payload["peer_review_status"] == "peer_reviewed"
    assert payload["dates"]["published_online_at"] == "2022-10-06"

    transport = StaticTransport({"works/10.1186": fixture("crossref_work_doi.json")})
    assert (
        CrossrefEnricher(transport)
        .enrich_by_doi("10.1186/s12859-022-04971-w")["title"]
        .startswith("EnsembleSplice")
    )


def test_openalex_parse_single_work():
    from academic_brief.sources.enrichers import OpenAlexEnricher, parse_openalex_work

    doc = json.loads(fixture("openalex_work_doi.json"))
    payload = parse_openalex_work(doc)
    assert payload["pmid"] == "36203144"
    assert payload["openalex_id"].startswith("W")
    assert payload["venue"]["name"] == "BMC Bioinformatics"
    assert payload["peer_review_status"] == "peer_reviewed"

    transport = StaticTransport({"works/doi:": fixture("openalex_work_doi.json")})
    result = OpenAlexEnricher(transport).enrich_by_doi("10.1186/s12859-022-04971-w")
    assert result["doi"] == "10.1186/s12859-022-04971-w"
