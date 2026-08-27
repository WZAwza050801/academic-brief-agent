"""Tavily 增强搜索适配器（§5.1C，Epic B 后期）。

铁律（设计文档）：
- Tavily 结果**不能**单独建立论文主记录——必须解析出 DOI/PMID/PMCID/arXiv ID
  才能与 work 关联；无法关联的网页只进 community_items（community signal），
  绝不伪装成论文；
- 用途：为已知论文补充实时网页信号（代码、解读、争议、新闻稿）；
- POST /search + Bearer；key 只从环境变量进（§18.1）。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from .base import AdapterError

TAVILY_API = "https://api.tavily.com/search"
PARSER_VERSION = "tavily-search.v1"

_GITHUB_REPO = re.compile(r"github\.com/([A-Za-z0-9_.\-]+)/([A-Za-z0-9_.\-]+)")
_DOI_URL = re.compile(r"(?:doi\.org/|dx\.doi\.org/)(10\.\S+?)(?=[\s\"'<>)]|$)")
_ARXIV_URL = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?")


class PostTransport:
    """POST JSON 传输（Tavily 需要）；可注入 fake。"""

    def post_json(self, url: str, headers: dict[str, str], payload: dict) -> tuple[int, str]:
        import httpx

        try:
            resp = httpx.post(url, headers=headers, json=payload, timeout=60)
            return resp.status_code, resp.text
        except httpx.HTTPError as exc:
            return 0, f"transport-error: {exc}"


@dataclass(frozen=True)
class TavilyHit:
    title: str
    url: str
    content: str
    score: float
    kind: str  # github | doi | arxiv | web
    extracted_id: str | None  # github full_name / doi / arxiv id


def classify_result(r: dict) -> TavilyHit:
    url = r.get("url", "")
    content = f"{r.get('title', '')}\n{r.get('content', '')}"
    if gh := _GITHUB_REPO.search(url):
        repo = f"{gh.group(1)}/{gh.group(2)}"
        if repo.endswith((".git", ".png", ".svg")):
            repo = repo.rsplit(".", 1)[0]
        return TavilyHit(r.get("title", ""), url, content, float(r.get("score", 0)), "github", repo)
    if doi := _DOI_URL.search(url) or _DOI_URL.search(content):
        return TavilyHit(
            r.get("title", ""), url, content, float(r.get("score", 0)), "doi", doi.group(1)
        )
    if arx := _ARXIV_URL.search(url):
        return TavilyHit(
            r.get("title", ""), url, content, float(r.get("score", 0)), "arxiv", arx.group(1)
        )
    return TavilyHit(r.get("title", ""), url, content, float(r.get("score", 0)), "web", None)


class TavilyAdapter:
    source_id = "tavily"
    parser_version = PARSER_VERSION

    def __init__(self, api_key: str, transport: PostTransport | None = None):
        self._key = api_key
        self._transport = transport or PostTransport()

    def search(
        self, query: str, max_results: int = 5, search_depth: str = "basic"
    ) -> list[TavilyHit]:
        payload = {
            "query": query,
            "max_results": max_results,
            "search_depth": search_depth,
            "include_answer": False,
        }
        status, body = self._transport.post_json(
            TAVILY_API,
            {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
            payload,
        )
        if status != 200:
            raise AdapterError(f"tavily http {status}: {body[:200]}")
        try:
            doc = json.loads(body)
        except json.JSONDecodeError as exc:
            raise AdapterError(f"tavily json error: {exc}") from exc
        return [classify_result(r) for r in doc.get("results", [])]

    def observe_for_title(self, title: str, observed_at: datetime | None = None) -> list[dict]:
        """与 github_signals.GithubSignalAdapter 同名接口（工作流统一调用形态）。"""
        return self.observe_for_work(title, now=observed_at)

    def observe_for_work(self, title: str, now: datetime | None = None) -> list[dict]:
        """按论文标题搜代码/讨论信号 → §9.3 community payload 列表。

        GitHub 命中 = code_availability 信号（讨论广度证据）；普通网页 =
        discussion 信号。全部带 evidence_url，不建 work（§5.1C）。
        """
        now = now or datetime.now(UTC)
        hits = self.search(f"{title[:120]} github code dataset", max_results=5)
        payloads: list[dict] = []
        for hit in hits:
            if hit.kind == "github":
                payloads.append(
                    {
                        "source": "tavily-github",
                        "external_id": hit.extracted_id,
                        "title": hit.title,
                        "observed_at": now.isoformat(),
                        "window_hours": 0.0,
                        "raw_value": {
                            "url": hit.url,
                            "score": hit.score,
                            "content": hit.content[:300],
                        },
                        "evidence_url": hit.url,
                        "confidence": "medium" if hit.score >= 0.5 else "low",
                    }
                )
            elif hit.kind == "web" and hit.score >= 0.6:
                payloads.append(
                    {
                        "source": "tavily-web",
                        "external_id": None,
                        "title": hit.title,
                        "observed_at": now.isoformat(),
                        "window_hours": 0.0,
                        "raw_value": {
                            "url": hit.url,
                            "score": hit.score,
                            "content": hit.content[:300],
                        },
                        "evidence_url": hit.url,
                        "confidence": "low",
                    }
                )
        return payloads
