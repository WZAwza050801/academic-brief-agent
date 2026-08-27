"""arXiv Atom API 适配器（Epic B3）。sortBy=submittedDate 增量。"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime

from .base import AdapterError, DiscoveryBatch, HttpTransport, RawWork, today_utc

BASE = "https://export.arxiv.org/api/query"
NS = {"a": "http://www.w3.org/2005/Atom", "ar": "http://arxiv.org/schemas/atom"}
PARSER_VERSION = "arxiv-atom.v1"


def parse_arxiv_entry(entry: ET.Element) -> dict:
    def t(path: str) -> str:
        return (entry.findtext(path, default="", namespaces=NS) or "").strip()

    raw_id = t("a:id")  # http://arxiv.org/abs/2004.08443v1
    arxiv_id = raw_id.split("/abs/")[-1] if "/abs/" in raw_id else raw_id

    authors = []
    for a in entry.findall("a:author", NS):
        name = (a.findtext("a:name", default="", namespaces=NS) or "").strip()
        if name:
            authors.append({"display_name": name})

    dates: dict[str, str | int | None] = {}
    for key, path in (("preprint_date", "a:published"), ("updated_at_source", "a:updated")):
        val = t(path)
        if val:
            try:
                dates[key] = datetime.fromisoformat(val).date().isoformat()
            except ValueError:
                dates[key] = val[:10]

    return {
        "arxiv_id": arxiv_id,
        "doi": t("ar:doi") or None,
        "title": " ".join(t("a:title").split()) or "(untitled)",
        "abstract": " ".join(t("a:summary").split()) or None,
        "authors": authors,
        "venue": {"name": "arXiv", "publisher": None},
        "dates": dates,
        "categories": [c.get("term") for c in entry.findall("a:category", NS) if c.get("term")],
        "is_preprint": True,
    }


class ArxivAdapter:
    source_id = "arxiv"
    parser_version = PARSER_VERSION

    def __init__(self, transport: HttpTransport, search_query: str, max_results: int = 50):
        self._transport = transport
        self._search_query = search_query
        self._max_results = max_results

    def discover(self, cursor: str | None) -> DiscoveryBatch:
        resp = self._transport.get(
            BASE,
            {
                "search_query": self._search_query,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
                "max_results": str(self._max_results),
            },
        )
        if not resp.ok:
            raise AdapterError(f"arxiv HTTP {resp.status}")
        try:
            root = ET.fromstring(resp.text)
        except ET.ParseError as exc:
            raise AdapterError(f"arxiv XML parse error: {exc}") from exc

        items = []
        for entry in root.findall("a:entry", NS):
            payload = parse_arxiv_entry(entry)
            if not payload["arxiv_id"]:
                continue
            # 增量：游标日之后的条目才进批次
            if cursor:
                pub = str(payload["dates"].get("preprint_date") or "")
                if pub and pub <= cursor:
                    continue
            items.append(RawWork(self.source_id, payload["arxiv_id"], payload))
        return DiscoveryBatch(self.source_id, items, next_cursor=today_utc().isoformat())

    def healthcheck(self) -> bool:
        return self._transport.get(BASE, {"search_query": "all:test", "max_results": "1"}).ok
