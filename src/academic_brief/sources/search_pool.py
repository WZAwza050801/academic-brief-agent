"""网页搜索后备池（§5.1C 配额韧性，用户拍板的池化策略）。

目的：Tavily 免费额度（1000 credits/月）耗尽或故障时自动降级到
Linkup → SerpAPI，搜索能力不断供。池内有序回退，不并行消耗。

三家结果统一走 tavily.classify_result（github/web 分类），payload 的
source 字段带真实提供商（tavily-*/linkup-*/serpapi-*），社区信号
审计可追溯。仍是 §5.1C 铁律：只进 community_items，绝不建论文。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Protocol

import structlog

from .base import AdapterError
from .tavily import PostTransport, classify_result

log = structlog.get_logger("search_pool")


class LinkupAdapter:
    source_id = "linkup"

    def __init__(self, api_key: str, transport: PostTransport | None = None):
        self._key = api_key
        self._transport = transport or PostTransport()

    def observe_for_title(self, title: str, observed_at: datetime | None = None) -> list[dict]:
        now = observed_at or datetime.now(UTC)
        payload = {
            "q": f"{title[:120]} github code dataset",
            "outputType": "searchResults",
            "depth": "fast",
        }
        status, body = self._transport.post_json(
            "https://api.linkup.so/v1/search",
            {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"},
            payload,
        )
        if status != 200:
            raise AdapterError(f"linkup http {status}: {body[:150]}")
        doc = json.loads(body)
        hits = [
            classify_result(
                {
                    "url": r.get("url", ""),
                    "title": r.get("name", ""),
                    "content": r.get("content", ""),
                    "score": 0.5,
                }
            )
            for r in doc.get("results", [])
        ][:5]
        return _hits_to_payloads(hits, "linkup", now)


class SerpApiAdapter:
    source_id = "serpapi"

    def __init__(self, api_key: str, transport=None):
        self._key = api_key
        self._get = transport or _httpx_get

    def observe_for_title(self, title: str, observed_at: datetime | None = None) -> list[dict]:
        now = observed_at or datetime.now(UTC)
        from urllib.parse import quote

        url = f"https://serpapi.com/search.json?q={quote(title[:100])}+github&engine=google&num=5&api_key={self._key}"
        status, body = self._get(url)
        if status != 200:
            raise AdapterError(f"serpapi http {status}: {body[:150]}")
        doc = json.loads(body)
        hits = [
            classify_result(
                {
                    "url": r.get("link", ""),
                    "title": r.get("title", ""),
                    "content": r.get("snippet", ""),
                    "score": 0.5,
                }
            )
            for r in doc.get("organic_results", [])
        ][:5]
        return _hits_to_payloads(hits, "serpapi", now)


def _httpx_get(url: str) -> tuple[int, str]:
    import httpx

    try:
        resp = httpx.get(url, timeout=60)
        return resp.status_code, resp.text
    except httpx.HTTPError as exc:
        return 0, f"transport-error: {exc}"


def _hits_to_payloads(hits: list, provider: str, now: datetime) -> list[dict]:
    payloads = []
    for hit in hits:
        if hit.kind == "github":
            payloads.append(
                {
                    "source": f"{provider}-github",
                    "external_id": hit.extracted_id,
                    "title": hit.title,
                    "observed_at": now.isoformat(),
                    "window_hours": 0.0,
                    "raw_value": {"url": hit.url, "score": hit.score, "content": hit.content[:300]},
                    "evidence_url": hit.url,
                    "confidence": "medium" if hit.score >= 0.5 else "low",
                }
            )
        elif hit.kind == "web" and hit.score >= 0.5:
            payloads.append(
                {
                    "source": f"{provider}-web",
                    "external_id": None,
                    "title": hit.title,
                    "observed_at": now.isoformat(),
                    "window_hours": 0.0,
                    "raw_value": {"url": hit.url, "score": hit.score, "content": hit.content[:300]},
                    "evidence_url": hit.url,
                    "confidence": "low",
                }
            )
    return payloads


class _Observes(Protocol):
    def observe_for_title(self, title: str, observed_at: datetime | None = None) -> list[dict]: ...


class SearchPool:
    """有序回退：providers = [(name, adapter), ...]；首个成功者胜出。"""

    def __init__(self, providers: list[tuple[str, _Observes]]):
        self._providers = providers

    @property
    def provider_names(self) -> list[str]:
        return [n for n, _ in self._providers]

    def observe_for_title(self, title: str, observed_at: datetime | None = None) -> list[dict]:
        last_error: Exception | None = None
        for name, adapter in self._providers:
            try:
                payloads = adapter.observe_for_title(title, observed_at)
                return payloads
            except Exception as exc:  # noqa: BLE001 - 后备池就是为吞故障而生
                last_error = exc
                log.warning(
                    "search_pool.fallback",
                    provider=name,
                    error=str(exc)[:150],
                    next=[n for n, _ in self._providers],
                )
        if last_error is not None:
            log.error("search_pool.exhausted", error=str(last_error)[:200])
        return []


def build_search_pool_from_env() -> SearchPool | None:
    """TAVILY → LINKUP → SERPAPI 顺序；一个 key 都没有返回 None。"""
    import os

    providers: list[tuple[str, _Observes]] = []
    tavily_key = os.environ.get("TAVILY_API_KEY")
    if tavily_key:
        from .tavily import TavilyAdapter

        providers.append(("tavily", TavilyAdapter(tavily_key)))
    linkup_key = os.environ.get("LINKUP_API_KEY")
    if linkup_key:
        providers.append(("linkup", LinkupAdapter(linkup_key)))
    serpapi_key = os.environ.get("SERPAPI_API_KEY")
    if serpapi_key:
        providers.append(("serpapi", SerpApiAdapter(serpapi_key)))
    if not providers:
        return None
    return SearchPool(providers)
