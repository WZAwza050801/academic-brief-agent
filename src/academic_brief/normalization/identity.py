"""身份归一与去重优先级（设计文档 §7，Epic B5/B6 的确定性内核）。

优先级：DOI 精确 > 外部 ID 映射 > 标准化标题+一作+年份 >（后续 embedding）。
Phase 0 提供纯函数内核 + 数据库查重；模型边界案例 Phase 1 再接。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_WS = re.compile(r"\s+")
_NONWORD = re.compile(r"[^\w\s]")
_DOI = re.compile(r"^10\.\d{4,9}/\S+$")
_ARXIV = re.compile(r"^(\d{4}\.\d{4,5})(v\d+)?$")


def normalize_doi(doi: str | None) -> str | None:
    """小写、去首尾空白、去 doi.org 前缀；不合法返回 None（不猜）。"""
    if not doi:
        return None
    d = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        d = d.removeprefix(prefix)
    return d if _DOI.match(d) else None


def normalize_arxiv_id(arxiv_id: str | None) -> str | None:
    """保留版本号；不合法返回 None。"""
    if not arxiv_id:
        return None
    a = arxiv_id.strip().lower()
    return a if _ARXIV.match(a) else None


def normalize_pmid(pmid: str | None) -> str | None:
    if not pmid:
        return None
    p = str(pmid).strip()
    return p if p.isdigit() else None


def title_key(title: str) -> str:
    """标准化标题键：小写、去标点、压空白。用于第三优先级去重。"""
    t = _NONWORD.sub(" ", title.lower())
    return _WS.sub(" ", t).strip()


@dataclass(frozen=True)
class IdentityMatch:
    """查重结果：matched=False 时 reason 说明依据哪一级没有命中。"""

    matched: bool
    rule: str  # doi | external_id | title_first_author_year | none
    existing_work_id: str | None = None


def dedup_priority(record: dict) -> dict:
    """把来源记录归一为 works 字段；只做确定性变换。"""
    first_author = ""
    authors = record.get("authors") or []
    if authors and isinstance(authors, list):
        name = authors[0].get("display_name") or authors[0].get("name") or ""
        first_author = _WS.sub(" ", name).strip().lower()
    year = None
    for key in ("published_online_at", "preprint_date", "issue_date"):
        v = (record.get("dates") or {}).get(key)
        if v:
            year = str(v)[:4]
            break
    return {
        "canonical_doi": normalize_doi(record.get("canonical_doi")),
        "pmid": normalize_pmid(record.get("pmid")),
        "pmcid": (record.get("pmcid") or "").strip() or None if record.get("pmcid") else None,
        "arxiv_id": normalize_arxiv_id(record.get("arxiv_id")),
        "title": _WS.sub(" ", record.get("title", "")).strip(),
        "title_key": title_key(record.get("title", "")),
        "first_author_lower": first_author,
        "year": year,
    }
