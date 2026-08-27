"""开放全文解析链（Epic D1/D5，设计文档 §8.1、§8.3）。

OA-first 顺序（v1 子集，GROBID PDF 解析属 D2 后续）：
  1. Europe PMC fullTextXML（有 PMCID 且 OA 子集）→ 可解析 XML；
  2. Unpaywall best_oa_location（有 DOI）→ 记录 PDF 资产，parse_status=pending
     （无 GROBID 前分析仍降级摘要级——显式，不假装能读 PDF）；
  3. 均失败 → abstract_only 降级。

许可：EPMC XML 内嵌 <license>；Unpaywall best_oa_location.license；其余 None。
许可不明 → 不永久保存原始文件（§8.3），只存解析产物与哈希。
不绕过登录/验证码/付费墙（§18.3）：Unpaywall 指向的 URL 只作为资产记录，
本层不下载非开放内容。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from ..sources.base import HttpTransport

EPMC_REST = "https://www.ebi.ac.uk/europepmc/webservices/rest"
UNPAYWALL = "https://api.unpaywall.org/v2"

ACCESS_OPEN = "open_access"
ACCESS_ABSTRACT = "abstract_only"


@dataclass
class FulltextResolution:
    """一次解析的结果：链路走到哪一级、拿到什么，全部显式。"""

    origin: str  # epmc_xml | unpaywall | abstract
    access_type: str  # open_access | abstract_only
    source_url: str
    content_type: str | None  # xml | pdf | None
    raw_text: str | None  # XML 原文（仅开放许可时暂存供解析）
    license: str | None
    content_hash: str | None
    note: str | None = None

    @property
    def parseable(self) -> bool:
        return self.origin == "epmc_xml" and self.raw_text is not None


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def resolve_fulltext(
    *,
    pmcid: str | None,
    doi: str | None,
    abstract: str | None,
    transport: HttpTransport,
    unpaywall_email: str,
) -> FulltextResolution:
    """§8.1 OA-first 链。参数取自规范 Work 实体。"""
    # 1) Europe PMC XML —— 唯一 v1 可解析路径
    if pmcid:
        resp = transport.get(f"{EPMC_REST}/{pmcid}/fullTextXML")
        # 只认 <article 根的 JATS 正文（允许 <!DOCTYPE/<?xml 头）；错误页不算，
        # 根元素再由 parser 二次校验
        if resp.ok and "<article" in resp.text[:1000]:
            return FulltextResolution(
                origin="epmc_xml",
                access_type=ACCESS_OPEN,
                source_url=f"{EPMC_REST}/{pmcid}/fullTextXML",
                content_type="xml",
                raw_text=resp.text,
                license=None,  # 由解析器从 <license> 元素提取后回填
                content_hash=_sha256(resp.text),
                note="Europe PMC OA subset",
            )

    # 2) Unpaywall —— 只记录合法 OA 位置；PDF 解析（GROBID）属 D2
    if doi:
        resp = transport.get(f"{UNPAYWALL}/{doi}", {"email": unpaywall_email})
        if resp.ok:
            data = json.loads(resp.text)
            best = data.get("best_oa_location") or {}
            license_code = best.get("license") or None
            if data.get("is_oa") and best.get("url_for_pdf"):
                return FulltextResolution(
                    origin="unpaywall",
                    access_type=ACCESS_OPEN,
                    source_url=best["url_for_pdf"],
                    content_type="pdf",
                    raw_text=None,
                    license=license_code,
                    content_hash=None,  # 未下载文件，无体哈希
                    note="OA PDF located via Unpaywall; parser pending (Epic D2)",
                )
            if data.get("is_oa") and best.get("url"):
                return FulltextResolution(
                    origin="unpaywall",
                    access_type=ACCESS_OPEN,
                    source_url=best["url"],
                    content_type="html",
                    raw_text=None,
                    license=license_code,
                    content_hash=None,
                    note="OA landing page; HTML 解析后续版本",
                )

    # 3) 降级：摘要级分析（§8.3 表格第 1/5 行）
    if abstract:
        return FulltextResolution(
            origin="abstract",
            access_type=ACCESS_ABSTRACT,
            source_url=doi and f"https://doi.org/{doi}" or "",
            content_type=None,
            raw_text=None,
            license=None,
            content_hash=_sha256(abstract),
            note="abstract-level analysis (degraded per §8.3)",
        )
    return FulltextResolution(
        origin="abstract",
        access_type=ACCESS_ABSTRACT,
        source_url="",
        content_type=None,
        raw_text=None,
        license=None,
        content_hash=None,
        note="no abstract available — metadata-only card (§8.3)",
    )
