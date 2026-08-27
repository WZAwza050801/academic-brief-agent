"""搜索后备池：有序回退、故障吞掉、审计可追溯。全离线。"""

from __future__ import annotations

from datetime import UTC, datetime

from academic_brief.sources.base import AdapterError
from academic_brief.sources.search_pool import LinkupAdapter, SearchPool, _hits_to_payloads
from academic_brief.sources.tavily import TavilyHit


class _Ok:
    def __init__(self, payloads):
        self.payloads = payloads

    def observe_for_title(self, title, observed_at=None):
        return self.payloads


class _Boom:
    def observe_for_title(self, title, observed_at=None):
        raise AdapterError("quota exhausted")


def test_pool_falls_through_on_error():
    payloads = [{"source": "linkup-github", "evidence_url": "https://github.com/a/b"}]
    pool = SearchPool([("tavily", _Boom()), ("linkup", _Ok(payloads)), ("serpapi", _Ok([]))])
    result = pool.observe_for_title("T")
    assert result == payloads  # tavily 挂了 → linkup 顶上


def test_pool_exhausted_returns_empty():
    pool = SearchPool([("tavily", _Boom()), ("linkup", _Boom())])
    assert pool.observe_for_title("T") == []


def test_pool_first_success_wins():
    a = _Ok([{"source": "tavily-github"}])
    b = _Ok([{"source": "linkup-github"}])
    pool = SearchPool([("tavily", a), ("linkup", b)])
    assert pool.observe_for_title("T")[0]["source"] == "tavily-github"


def test_hits_to_payloads_namespacing():
    hits = [
        TavilyHit(
            title="a/b repo",
            url="https://github.com/a/b",
            content="code",
            score=0.9,
            kind="github",
            extracted_id="a/b",
        ),
        TavilyHit(
            title="a page",
            url="https://example.com/x",
            content="text",
            score=0.7,
            kind="web",
            extracted_id=None,
        ),
    ]
    payloads = _hits_to_payloads(hits, "linkup", datetime(2026, 8, 27, tzinfo=UTC))
    assert payloads[0]["source"] == "linkup-github" and payloads[0]["external_id"] == "a/b"
    assert payloads[1]["source"] == "linkup-web"


def test_linkup_adapter_parses_results():
    import json

    from academic_brief.sources.tavily import PostTransport

    class FakePost(PostTransport):
        def __init__(self, body):
            self.body = body

        def post_json(self, url, headers, payload):
            return 200, self.body

    body = json.dumps(
        {"results": [{"name": "repo", "url": "https://github.com/a/b", "content": "c"}]}
    )
    payloads = LinkupAdapter("k", transport=FakePost(body)).observe_for_title("T")
    assert payloads and payloads[0]["source"] == "linkup-github"
