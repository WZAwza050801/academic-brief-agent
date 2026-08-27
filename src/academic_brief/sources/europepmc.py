"""Europe PMC REST 适配器（Epic B2）。开放全文 XML 优先源（§8.1）。"""

from __future__ import annotations

import json

from .base import AdapterError, DiscoveryBatch, HttpTransport, RawWork, today_utc

BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest/"
PARSER_VERSION = "europepmc-search-json.v1"


def parse_epmc_result(r: dict) -> dict:
    """Europe PMC core 记录 → 规范候选字段。"""
    authors = []
    for a in r.get("authorList", {}).get("author", []) or []:
        name = (a.get("fullName") or a.get("collectiveName") or "").strip()
        if name:
            authors.append({"display_name": name, "orcid": a.get("orcid") or None})

    journal_info = r.get("journalInfo") or {}
    journal = journal_info.get("journal") or {}
    venue = {
        "name": journal.get("title") or journal.get("journalTitle"),
        "issn": journal.get("essn") or journal.get("issn"),
        "publisher": None,
        "volume": journal_info.get("volume"),
        "issue": journal_info.get("issue"),
    }

    pub_types = r.get("pubTypeList", {}).get("pubType", []) or []
    pub_types = [p if isinstance(p, str) else p.get("name", "") for p in pub_types]
    is_preprint = any("preprint" in p.lower() for p in pub_types)

    dates: dict[str, str | int | None] = {}
    fpd = r.get("firstPublicationDate")
    if fpd:
        dates["published_online_at" if not is_preprint else "preprint_date"] = fpd
    if journal_info.get("yearOfPublication"):
        dates["issue_year"] = journal_info["yearOfPublication"]

    return {
        "pmid": str(r["pmid"]) if r.get("pmid") else None,
        "pmcid": r.get("pmcid"),
        "doi": r.get("doi"),
        "title": (r.get("title") or "(untitled)").strip(),
        "abstract": (r.get("abstractText") or None),
        "authors": authors,
        "venue": venue,
        "dates": dates,
        "is_preprint": is_preprint,
        "source": r.get("source"),
        "language": r.get("language") or None,
    }


class EuropePmcAdapter:
    source_id = "europe_pmc"
    parser_version = PARSER_VERSION

    def __init__(self, transport: HttpTransport, query: str, pagesize: int = 50):
        self._transport = transport
        self._query = query
        self._pagesize = pagesize

    def discover(self, cursor: str | None) -> DiscoveryBatch:
        from_date = cursor or today_utc().isoformat()
        to_date = today_utc().isoformat()
        query = f"({self._query}) AND (FIRST_PDATE:[{from_date} TO {to_date}])"
        resp = self._transport.get(
            f"{BASE}search",
            {
                "query": query,
                "format": "json",
                "resultType": "core",
                "pageSize": str(self._pagesize),
            },
        )
        if not resp.ok:
            raise AdapterError(f"europepmc HTTP {resp.status}")
        data = json.loads(resp.text)
        results = data.get("resultList", {}).get("result", [])
        items = []
        for r in results:
            payload = parse_epmc_result(r)
            external = payload.get("pmid") or payload.get("pmcid") or payload.get("doi")
            if external:
                items.append(RawWork(self.source_id, str(external), payload))
        return DiscoveryBatch(self.source_id, items, next_cursor=to_date)

    def healthcheck(self) -> bool:
        return self._transport.get(
            f"{BASE}search", {"query": "test", "format": "json", "pageSize": "1"}
        ).ok
