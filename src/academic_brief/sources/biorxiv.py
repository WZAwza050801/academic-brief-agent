"""bioRxiv/medRxiv details API 适配器（Epic B3）。

published 字段 = 正式发表版 DOI（"NA" 表示未发表）——这是 B7
预印本—正式论文关联的关键输入（设计文档 §6.2）。
"""

from __future__ import annotations

import json
from datetime import date, timedelta

from .base import AdapterError, DiscoveryBatch, HttpTransport, RawWork, today_utc

BASE = "https://api.biorxiv.org/details"
PARSER_VERSION = "biorxiv-details-json.v1"


def parse_biorxiv_item(item: dict) -> dict:
    def split_authors(raw: str) -> list[dict]:
        authors = []
        for part in (raw or "").split(";"):
            name = part.strip()
            if name:
                # bioRxiv 格式 "Phelps, S. E." → 规范 "S. E. Phelps"
                if "," in name:
                    last, _, fore = name.partition(",")
                    name = f"{fore.strip()} {last.strip()}".strip()
                authors.append({"display_name": name})
        return authors

    published = item.get("published")
    published_doi = published if published and published != "NA" else None

    dates: dict[str, str | int | None] = {"preprint_date": item.get("date")}
    if item.get("version") is not None:
        dates["version_number"] = int(item["version"])

    return {
        "doi": item.get("doi"),
        "title": (item.get("title") or "(untitled)").strip(),
        "abstract": (item.get("abstract") or None),
        "authors": split_authors(item.get("authors") or ""),
        "venue": {"name": item.get("server", "bioRxiv"), "publisher": None},
        "dates": dates,
        "license": item.get("license"),
        "category": item.get("category"),
        "published_doi": published_doi,  # B7 版本关联
        "is_preprint": True,
    }


class BiorxivAdapter:
    source_id = "biorxiv"
    parser_version = PARSER_VERSION

    def __init__(self, transport: HttpTransport, server: str = "biorxiv", page: int = 50):
        self._transport = transport
        self._server = server
        self._page = page

    def discover(self, cursor: str | None) -> DiscoveryBatch:
        to_date = today_utc()
        from_date = (cursor and date.fromisoformat(cursor)) or to_date - timedelta(days=1)
        from_date = min(from_date, to_date)
        resp = self._transport.get(
            f"{BASE}/{self._server}/{from_date.isoformat()}/{to_date.isoformat()}/{self._page}/json",
            {},
        )
        if not resp.ok:
            raise AdapterError(f"biorxiv HTTP {resp.status}")
        data = json.loads(resp.text)
        collection = data.get("collection", [])
        items = [
            RawWork(self.source_id, i["doi"], parse_biorxiv_item(i))
            for i in collection
            if i.get("doi")
        ]
        return DiscoveryBatch(self.source_id, items, next_cursor=to_date.isoformat())

    def healthcheck(self) -> bool:
        to_date = today_utc()
        from_date = to_date - timedelta(days=1)
        resp = self._transport.get(
            f"{BASE}/{self._server}/{from_date.isoformat()}/{to_date.isoformat()}/1/json", {}
        )
        return resp.ok
