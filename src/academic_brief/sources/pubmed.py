"""PubMed / NCBI E-utilities 增量适配器（Epic B1，设计文档 §5.1A）。

esearch(term + mdat 时间窗) → efetch(XML)。增量游标 = 上次窗口截止日。
注意：efetch 的 retmode=json 不返回正文（只回显 ID），必须用 XML；
自身 ArticleId 只取 PubmedData/ArticleIdList，避免把参考文献 ID 混进来。
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from .base import AdapterError, DiscoveryBatch, HttpTransport, RawWork, Response, today_utc

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
PARSER_VERSION = "pubmed-efetch-xml.v1"


def _text(el: ET.Element | None) -> str:
    return (el.text or "").strip() if el is not None else ""


def parse_pubmed_article(art: ET.Element) -> dict:
    """单个 PubmedArticle → 规范候选字段。确定性纯函数（夹具单测对象）。"""
    pmid = _text(art.find("./MedlineCitation/PMID"))
    article = art.find("./MedlineCitation/Article")
    if article is None:
        raise AdapterError(f"pubmed {pmid}: no Article element")
    title = _text(article.find("ArticleTitle")) or "(untitled)"

    abstract_parts = [_text(t) for t in article.findall("./Abstract/AbstractText") if _text(t)]
    if abstract_parts:
        abstract = "\n".join(abstract_parts)
    else:
        abstract = None  # 缺摘要显式为 None，不猜

    authors = []
    for author in article.findall("./AuthorList/Author"):
        last = _text(author.find("LastName"))
        fore = _text(author.find("ForeName"))
        collective = _text(author.find("CollectiveName"))
        name = f"{fore} {last}".strip() or collective
        if name:
            authors.append({"display_name": name})

    journal = article.find("./Journal")
    venue = {}
    if journal is not None:
        venue = {
            "name": _text(journal.find("Title")) or _text(journal.find("ISOAbbreviation")) or None,
            "issn": _text(journal.find("ISSN")) or None,
        }

    # 自己的 ArticleId 只在 PubmedData/ArticleIdList；MedlineCitation 下也可能有
    ids: dict[str, str] = {}
    for idlist in ("./PubmedData/ArticleIdList", "./MedlineCitation/ArticleIdList"):
        node = art.find(idlist)
        if node is None:
            continue
        for aid in node.findall("ArticleId"):
            idtype, val = aid.get("IdType"), _text(aid)
            if idtype and val and idtype not in ids:
                ids[idtype] = val

    dates: dict[str, str | int | None] = {}
    electronic = article.find("./ArticleDate[@DateType='Electronic']")
    if electronic is not None:
        y, m, d = (
            _text(electronic.find("Year")),
            _text(electronic.find("Month")),
            _text(electronic.find("Day")),
        )
        if y and m and d:
            dates["published_online_at"] = f"{y}-{int(m):02d}-{int(d):02d}"

    pub_status = _text(art.find("./PubmedData/PublicationStatus"))

    return {
        "pmid": pmid or None,
        "pmcid": ids.get("pmc"),
        "doi": ids.get("doi"),
        "title": title,
        "abstract": abstract,
        "authors": authors,
        "venue": venue,
        "dates": dates,
        "publication_status": pub_status or None,
        "language": _text(article.find("./Language")) or None,
    }


class PubMedAdapter:
    source_id = "pubmed"
    parser_version = PARSER_VERSION

    def __init__(self, transport: HttpTransport, query: str, retmax: int = 50):
        self._transport = transport
        self._query = query
        self._retmax = retmax

    def discover(self, cursor: str | None) -> DiscoveryBatch:
        # cursor = 窗口起点日（YYYY-MM-DD）；增量按修改日期 mdat
        mindate = cursor or today_utc().isoformat()
        maxdate = today_utc().isoformat()
        esearch = self._transport.get(
            f"{EUTILS}esearch.fcgi",
            {
                "db": "pubmed",
                "term": self._query,
                "retmode": "json",
                "retmax": str(self._retmax),
                "datetype": "mdat",
                "mindate": mindate.replace("-", "/"),
                "maxdate": maxdate.replace("-", "/"),
            },
        )
        if not esearch.ok:
            raise AdapterError(f"pubmed esearch HTTP {esearch.status}")
        import json

        idlist = json.loads(esearch.text).get("esearchresult", {}).get("idlist", [])
        if not idlist:
            return DiscoveryBatch(self.source_id, [], next_cursor=maxdate)

        efetch = self._transport.get(
            f"{EUTILS}efetch.fcgi",
            {"db": "pubmed", "id": ",".join(idlist), "retmode": "xml"},
        )
        if not efetch.ok:
            raise AdapterError(f"pubmed efetch HTTP {efetch.status}")

        try:
            root = ET.fromstring(efetch.text)
        except ET.ParseError as exc:
            raise AdapterError(f"pubmed efetch XML parse error: {exc}") from exc

        items = []
        for art in root.findall("./PubmedArticle"):
            payload = parse_pubmed_article(art)
            if payload.get("pmid"):
                items.append(RawWork(self.source_id, payload["pmid"], payload))
        return DiscoveryBatch(self.source_id, items, next_cursor=maxdate)

    def healthcheck(self) -> bool:
        resp: Response = self._transport.get(f"{EUTILS}einfo.fcgi", {"db": "pubmed"})
        return resp.ok
