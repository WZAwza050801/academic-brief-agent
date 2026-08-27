"""Semantic Scholar 引用信号适配器（§9.1"短期引用增长"，Epic F）。

设计文档指定的社区信号源；比 OpenCitations 稳定（后者本机 403，注册表
标 BLOCKED_PENDING）。匿名限流宽松（100 req/5min），有 key 可再提升。

观测字段：citationCount / influentialCitationCount / publicationDate。
速度 = 引用数 / 论文月龄（学术侧速度，镜像 GitHub stars/天，§9.3 速度铁律）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

from .base import AdapterError, HttpTransport

S2_API = "https://api.semanticscholar.org/graph/v1/paper"
PARSER_VERSION = "s2-citations.v1"
FIELDS = "citationCount,influentialCitationCount,publicationDate,title"


@dataclass(frozen=True)
class CitationObservation:
    doi: str
    title: str | None
    citation_count: int
    influential_citation_count: int
    publication_date: str | None

    def to_community_payload(self, observed_at: datetime) -> dict:
        return {
            "source": "semantic_scholar",
            "external_id": self.doi,
            "title": self.title,
            "observed_at": observed_at.isoformat(),
            "window_hours": 0.0,  # 累计快照；速度由评分层按论文年龄归一
            "raw_value": {
                "citation_count": self.citation_count,
                "influential_citation_count": self.influential_citation_count,
                "publication_date": self.publication_date,
                "parser_version": PARSER_VERSION,
            },
            "evidence_url": f"https://www.semanticscholar.org/search?q={self.doi}",
            "confidence": "high",
        }


def parse_s2_paper(doc: dict, doi: str) -> CitationObservation:
    return CitationObservation(
        doi=doi,
        title=doc.get("title"),
        citation_count=int(doc.get("citationCount") or 0),
        influential_citation_count=int(doc.get("influentialCitationCount") or 0),
        publication_date=doc.get("publicationDate"),
    )


class SemanticScholarAdapter:
    source_id = "semantic_scholar"
    parser_version = PARSER_VERSION

    def __init__(self, transport: HttpTransport):
        self._transport = transport  # api_key 经 transport extra_headers 注入（同 GitHub 模式）

    def observe_for_doi(self, doi: str) -> CitationObservation | None:
        """404 = S2 未收录（显式无信号）；其他错误抛 AdapterError。"""
        resp = self._transport.get(f"{S2_API}/DOI:{doi}", {"fields": FIELDS})
        if resp.status == 404:
            return None
        if not resp.ok:
            raise AdapterError(f"semantic scholar http {resp.status}")
        try:
            return parse_s2_paper(json.loads(resp.text), doi)
        except (json.JSONDecodeError, ValueError) as exc:
            raise AdapterError(f"s2 parse error: {exc}") from exc
