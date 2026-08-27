"""全文解析链与 XML 解析器（Epic D1/D3，全部离线夹具）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from academic_brief.fulltext.epmc_xml import abstract_as_paragraph, parse_epmc_fulltext
from academic_brief.fulltext.resolver import resolve_fulltext
from academic_brief.sources.base import StaticTransport

FIX = Path(__file__).parents[1] / "fixtures" / "fulltext"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


# ---------- resolver：§8.1 链 ----------


def test_chain_epmc_xml_first():
    t = StaticTransport({"fullTextXML": fixture("epmc_fulltext_pmc9535948.xml")})
    r = resolve_fulltext(
        pmcid="PMC9535948", doi="10.1186/x", abstract="abs", transport=t, unpaywall_email="a@b.c"
    )
    assert r.origin == "epmc_xml" and r.parseable
    assert r.access_type == "open_access" and r.content_type == "xml"
    assert r.content_hash


def test_chain_falls_to_unpaywall_pdf():
    t = StaticTransport({"api.unpaywall.org": fixture("unpaywall_oa.json")})
    r = resolve_fulltext(
        pmcid=None,
        doi="10.1186/s12859-022-04971-w",
        abstract="abs",
        transport=t,
        unpaywall_email="a@b.c",
    )
    assert r.origin == "unpaywall" and r.content_type == "pdf"
    assert r.license == "cc-by"
    assert not r.parseable  # GROBID 未接入，显式不可解析


def test_chain_degrades_to_abstract_when_closed():
    t = StaticTransport({"api.unpaywall.org": fixture("unpaywall_closed.json")})
    r = resolve_fulltext(
        pmcid=None,
        doi="10.1016/j.cell.2025.01.023",
        abstract="the abstract",
        transport=t,
        unpaywall_email="a@b.c",
    )
    assert r.origin == "abstract" and r.access_type == "abstract_only"
    assert r.note and "degraded" in r.note


def test_chain_no_doi_no_pmcid_still_abstract():
    r = resolve_fulltext(
        pmcid=None,
        doi=None,
        abstract="abs text",
        transport=StaticTransport({}),
        unpaywall_email="a@b.c",
    )
    assert r.origin == "abstract"


def test_epmc_non_xml_response_falls_through():
    """EPMC 404/HTML 错误页不得被当作 XML 解析（§3.1 失败显式）。"""

    class Weird:
        def get(self, url, params=None):
            from academic_brief.sources.base import Response

            return Response(200, "<html>error page</html>")

    r = resolve_fulltext(
        pmcid="PMC0000000", doi=None, abstract="abs", transport=Weird(), unpaywall_email="a@b.c"
    )
    assert r.origin == "abstract"  # 降级而非崩坏


# ---------- parser：D3 锚点 ----------


def test_parser_sections_and_anchors():
    parsed = parse_epmc_fulltext(fixture("epmc_fulltext_pmc9535948.xml"))
    assert parsed.doi == "10.1186/s12859-022-04971-w"
    assert parsed.pmcid == "PMC9535948"
    assert parsed.license == "cc-by"
    assert len(parsed.sections) >= 15
    assert len(parsed.paragraphs) >= 25
    assert parsed.parse_quality >= 0.9
    # 锚点唯一且稳定
    anchors = [p.anchor for p in parsed.paragraphs]
    assert len(anchors) == len(set(anchors))
    assert anchors[0].startswith("sec:")
    # 段落文本非空
    assert all(p.text for p in parsed.paragraphs)


def test_parser_deterministic():
    xml = fixture("epmc_fulltext_pmc9535948.xml")
    a, b = parse_epmc_fulltext(xml), parse_epmc_fulltext(xml)
    assert [p.content_hash for p in a.paragraphs] == [p.content_hash for p in b.paragraphs]


def test_parser_rejects_garbage():
    with pytest.raises(ValueError, match="parse error"):
        parse_epmc_fulltext("this is not xml <<<")
    with pytest.raises(ValueError, match="root element"):
        parse_epmc_fulltext("<html><body></body></html>")


def test_abstract_paragraph_anchor():
    para = abstract_as_paragraph("  Deep   learning  for splicing.  ")
    assert para.anchor == "abstract/p:0"
    assert para.text == "Deep learning for splicing."
    assert para.section_title == "Abstract"
