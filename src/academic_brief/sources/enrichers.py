"""Crossref / OpenAlex 元数据补全（Epic B4，设计文档 §14.1 metadata_enrichment）。

Enricher 只做"按 DOI 取规范元数据"，统一走 ingest_raw 的补缺路径：
命中已有 work 只补缺失字段，绝不创建重复 work。
"""

from __future__ import annotations

import json

from .base import AdapterError, HttpTransport

CROSSREF = "https://api.crossref.org/works/"
OPENALEX = "https://api.openalex.org/works/"


def _date_parts_to_iso(parts: list) -> str | None:
    try:
        nums = [int(x) for x in parts]
    except (TypeError, ValueError):
        return None
    if not nums:
        return None
    iso = f"{nums[0]:04d}"
    if len(nums) >= 2:
        iso += f"-{nums[1]:02d}"
    if len(nums) >= 3:
        iso += f"-{nums[2]:02d}"
    return iso


def parse_crossref_work(msg: dict) -> dict:
    """Crossref works/{doi} 的 message → 规范候选字段。"""
    cr_type = msg.get("type") or ""
    is_preprint = "preprint" in cr_type or cr_type == "posted-content"
    authors = []
    for a in msg.get("author", []) or []:
        name = " ".join(x for x in (a.get("given"), a.get("family")) if x).strip()
        if name:
            authors.append({"display_name": name, "orcid": (a.get("ORCID") or None)})

    titles = msg.get("title") or []
    container = msg.get("container-title") or []
    issns = msg.get("ISSN") or []

    dates: dict[str, str | int | None] = {}
    for key, node in (
        ("published_online_at", msg.get("published") or msg.get("published-online")),
        ("issue_date", msg.get("published-print")),
        ("updated_at_source", msg.get("created")),
    ):
        iso = _date_parts_to_iso((node or {}).get("date-parts", [[]])[0] or [])
        if iso:
            dates[key] = iso

    return {
        "doi": msg.get("DOI"),
        "title": (titles[0] if titles else "(untitled)"),
        "authors": authors,
        "venue": {
            "name": container[0] if container else None,
            "issn": issns[0] if issns else None,
            "publisher": msg.get("publisher"),
        },
        "dates": dates,
        "is_preprint": is_preprint,
        "peer_review_status": None if is_preprint else "peer_reviewed",
        "crossref_type": cr_type,
    }


class CrossrefEnricher:
    source_id = "crossref"
    parser_version = "crossref-work-json.v1"

    def __init__(self, transport: HttpTransport):
        self._transport = transport

    def enrich_by_doi(self, doi: str) -> dict | None:
        resp = self._transport.get(f"{CROSSREF}{doi}")
        if resp.status == 404:
            return None  # DOI 未知：显式无结果，不是错误
        if not resp.ok:
            raise AdapterError(f"crossref HTTP {resp.status} for {doi}")
        return parse_crossref_work(json.loads(resp.text)["message"])

    def discover(self, cursor: str | None = None):  # pragma: no cover - enricher 不参与 discover
        raise NotImplementedError("CrossrefEnricher is enrichment-only")

    def healthcheck(self) -> bool:
        return self._transport.get(f"{CROSSREF}10.1038/nature12373").ok


def parse_openalex_work(w: dict) -> dict:
    """OpenAlex works/{doi} → 规范候选字段。"""
    ids = w.get("ids") or {}
    pmid_url = ids.get("pmid") or ""
    pmid = pmid_url.rstrip("/").split("/")[-1] if pmid_url else None

    authors = []
    for a in w.get("authorships", []) or []:
        name = (a.get("author") or {}).get("display_name")
        if name:
            authors.append({"display_name": name, "orcid": (a.get("author") or {}).get("orcid")})

    loc = w.get("primary_location") or {}
    source = loc.get("source") or {}
    oa = w.get("open_access") or {}

    is_preprint = w.get("type") == "preprint"
    dates: dict[str, str | int | None] = {}
    if w.get("publication_date"):
        dates["published_online_at" if not is_preprint else "preprint_date"] = w["publication_date"]

    return {
        "doi": (w.get("doi") or "").replace("https://doi.org/", "") or None,
        "openalex_id": (w.get("id") or "").replace("https://openalex.org/", "") or None,
        "pmid": pmid,
        "title": w.get("display_name") or w.get("title") or "(untitled)",
        "authors": authors,
        "venue": {
            "name": source.get("display_name"),
            "issn": None,
            "publisher": None,
        },
        "dates": dates,
        "is_preprint": is_preprint,
        "peer_review_status": None if is_preprint else "peer_reviewed",
        "open_access": bool(oa.get("is_oa")),
    }


class OpenAlexEnricher:
    source_id = "openalex"
    parser_version = "openalex-work-json.v1"

    def __init__(self, transport: HttpTransport):
        self._transport = transport

    def enrich_by_doi(self, doi: str) -> dict | None:
        resp = self._transport.get(f"{OPENALEX}doi:{doi}")
        if resp.status == 404:
            return None
        if not resp.ok:
            raise AdapterError(f"openalex HTTP {resp.status} for {doi}")
        return parse_openalex_work(json.loads(resp.text))

    def discover(self, cursor: str | None = None):  # pragma: no cover
        raise NotImplementedError("OpenAlexEnricher is enrichment-only")

    def healthcheck(self) -> bool:
        return self._transport.get(f"{OPENALEX}doi:10.1038/nature12373").ok
