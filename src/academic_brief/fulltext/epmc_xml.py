"""Europe PMC fullTextXML 解析器（Epic D2/D3，设计文档 §8.2）。

产出章节 → 段落两级锚点（evidence span 的定位基础，§6.5）。
确定性纯函数：同 XML 同输出（离线夹具可测）。
表格/图注/参考文献 v1 不进证据池（避免引用定位误报）。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from xml.etree import ElementTree as ET

_WS = re.compile(r"\s+")


def _clean(text: str | None) -> str:
    return _WS.sub(" ", text or "").strip()


@dataclass
class Paragraph:
    section_index: int
    paragraph_index: int
    section_title: str | None
    sec_type: str | None
    text: str
    anchor: str  # 例: "sec:2/p:3" —— evidence 定位用

    @property
    def content_hash(self) -> str:
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


@dataclass
class ParsedFulltext:
    license: str | None
    doi: str | None
    pmcid: str | None
    article_type: str | None
    sections: list[dict] = field(default_factory=list)
    paragraphs: list[Paragraph] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)

    @property
    def parse_quality(self) -> float:
        """粗质量分：有正文段落 + 有 Methods/Results 类章节加分（§8.2 解析质量评分 lite）。"""
        if not self.paragraphs:
            return 0.0
        q = 0.5
        sec_types = {(s.get("sec_type") or s.get("title") or "").lower() for s in self.sections}
        if any("method" in t for t in sec_types):
            q += 0.25
        if any(("result" in t) or ("finding" in t) for t in sec_types):
            q += 0.15
        if len(self.paragraphs) >= 10:
            q += 0.10
        return round(min(q, 1.0), 3)


_CC_URL = re.compile(r"creativecommons\.org/licenses/([a-z\-]+)/", re.IGNORECASE)


def _extract_license(root: ET.Element) -> str | None:
    """ali:license_ref（NISO ALI，URL 形式）→ SPDX 风格代码；退化读 license 文本。"""
    for el in root.iter():
        if el.tag.endswith("license_ref"):
            url = _clean(el.text)
            m = _CC_URL.search(url)
            if m:
                return f"cc-{m.group(1).lower()}"
            if url:
                return url.rsplit("/", 1)[-1] or url
    # 退化：<license> 直接文本
    license_el = root.find(".//permissions/license")
    if license_el is not None and _clean(license_el.text):
        return _clean(license_el.text)
    return None


def _section_paragraphs(sec: ET.Element) -> list[str]:
    """段落在 <sec> 直接子级 <p>；嵌套 <sec> 的段落归属嵌套节，不重复计。"""
    paras = []
    for p in sec.findall("p"):
        text = _clean("".join(p.itertext()))
        if text:
            paras.append(text)
    return paras


def parse_epmc_fulltext(xml_text: str) -> ParsedFulltext:
    """解析 EPMC fullTextXML。结构异常显式抛 ValueError（§3.1 失败显式）。"""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"epmc fulltext XML parse error: {exc}") from exc
    if root.tag != "article":
        raise ValueError(f"unexpected root element {root.tag!r}, expected 'article'")

    parsed = ParsedFulltext(
        license=None, doi=None, pmcid=None, article_type=root.get("article-type")
    )

    # front-matter：DOI / PMCID / license
    for aid in root.findall(".//article-id"):
        if aid.get("pub-id-type") == "doi":
            parsed.doi = _clean(aid.text)
        elif aid.get("pub-id-type") == "pmcid":
            parsed.pmcid = _clean(aid.text)
    parsed.license = _extract_license(root)

    body = root.find(".//body")
    if body is None:
        parsed.parse_warnings.append("no <body> — degraded to metadata")
        return parsed

    sec_index = 0
    for sec in body.iter("sec"):
        # 只处理嵌套树内的顺序；iter 是文档序，锚点稳定
        title = _clean(sec.findtext("title"))
        sec_type = sec.get("sec-type")
        texts = _section_paragraphs(sec)
        if not texts and not title:
            continue
        parsed.sections.append(
            {
                "index": sec_index,
                "title": title or None,
                "sec_type": sec_type,
                "paragraphs": len(texts),
            }
        )
        for p_idx, text in enumerate(texts):
            parsed.paragraphs.append(
                Paragraph(
                    section_index=sec_index,
                    paragraph_index=p_idx,
                    section_title=title or None,
                    sec_type=sec_type,
                    text=text,
                    anchor=f"sec:{sec_index}/p:{p_idx}",
                )
            )
        sec_index += 1

    if not parsed.paragraphs:
        parsed.parse_warnings.append("body present but no paragraphs extracted")
    return parsed


def abstract_as_paragraph(abstract: str) -> Paragraph:
    """摘要降级路径的伪锚点（§8.3）：摘要整体作为唯一证据段。"""
    return Paragraph(
        section_index=-1,
        paragraph_index=0,
        section_title="Abstract",
        sec_type="abstract",
        text=_clean(abstract),
        anchor="abstract/p:0",
    )
