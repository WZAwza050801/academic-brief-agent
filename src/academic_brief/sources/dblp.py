"""DBLP 会议文献发现适配器（§5.1B 会议覆盖，Epic B）。

OpenReview 被封后的会议元数据现实来源（MICCAI/NeurIPS/ICML/ICLR——
medical_imaging_cv 与 medical_llm_clinical 专题的重点 venue）。
无 DOI 的会议条目靠 标题+一作+年份 走 §7.1 三级去重。
"""

from __future__ import annotations

import json
from datetime import date

from .base import AdapterError, DiscoveryBatch, HttpTransport, RawWork

DBLP_API = "https://dblp.org/search/publ/api"
PARSER_VERSION = "dblp-publ.v1"


def _norm_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    d = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        d = d.removeprefix(prefix)
    return d or None


def parse_dblp_hit(info: dict) -> dict | None:
    """DBLP info → 规范候选字段；无 title 的行返回 None。"""
    title = (info.get("title") or "").strip()
    if not title:
        return None
    year = str(info.get("year") or "").strip()[:4]

    authors_raw = info.get("authors", {}).get("author", [])
    if isinstance(authors_raw, dict):
        authors_raw = [authors_raw]
    authors = [
        {"display_name": str(a.get("text", "")).strip()}
        for a in authors_raw
        if str(a.get("text", "")).strip()
    ]

    venue = (info.get("venue") or "").strip()
    return {
        "doi": _norm_doi(info.get("doi")),
        "title": title,
        "authors": authors,
        "venue": {"name": venue or None, "publisher": None},
        "dates": {"issue_date": year} if year else {},
        "peer_review_status": "peer_reviewed" if venue else "unknown",
        "work_type": "article",
        "dblp_key": info.get("key"),
        "dblp_type": info.get("type"),
    }


class DblpAdapter:
    source_id = "dblp"
    parser_version = PARSER_VERSION

    def __init__(self, transport: HttpTransport, query: str, hits: int = 20):
        self._transport = transport
        self._query = query
        self._hits = hits

    def discover(self, cursor: str | None) -> DiscoveryBatch:
        resp = self._transport.get(
            DBLP_API, {"q": self._query, "format": "json", "h": str(self._hits)}
        )
        if not resp.ok:
            raise AdapterError(f"dblp http {resp.status}")
        try:
            doc = json.loads(resp.text)
        except json.JSONDecodeError as exc:
            raise AdapterError(f"dblp json error: {exc}") from exc
        hits = doc.get("result", {}).get("hits", {}).get("hit", []) or []
        items: list[RawWork] = []
        for h in hits:
            info = h.get("info", {})
            payload = parse_dblp_hit(info)
            if payload is None:
                continue
            external = payload.get("dblp_key") or payload["title"][:80]
            items.append(RawWork(self.source_id, str(external), payload))
        return DiscoveryBatch(self.source_id, items, next_cursor=date.today().isoformat())

    def healthcheck(self) -> bool:
        return self._transport.get(DBLP_API, {"q": "test", "format": "json", "h": "1"}).ok
