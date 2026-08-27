"""Tavily 适配器（§5.1C）：分类、ID 提取、不建论文。全离线夹具。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from academic_brief.sources.tavily import TavilyAdapter, classify_result

FIX = Path(__file__).parents[1] / "fixtures" / "community"


class FakePost:
    def __init__(self, body: str):
        self.body = body
        self.calls: list[dict] = []

    def post_json(self, url, headers, payload):
        self.calls.append(payload)
        return 200, self.body


def test_classify_github_doi_web():
    gh = classify_result(
        {"url": "https://github.com/Kuanhao-Chao/splam", "title": "t", "content": "c", "score": 0.9}
    )
    assert gh.kind == "github" and gh.extracted_id == "Kuanhao-Chao/splam"
    doi = classify_result(
        {
            "url": "https://doi.org/10.1186/s12859-022-04971-w",
            "title": "t",
            "content": "",
            "score": 0.5,
        }
    )
    assert doi.kind == "doi" and doi.extracted_id.startswith("10.1186/")
    web = classify_result(
        {"url": "https://khchao.com/posts/splam", "title": "t", "content": "", "score": 0.7}
    )
    assert web.kind == "web" and web.extracted_id is None


def test_observe_for_work_offline_fixture():
    body = (FIX / "tavily_search_splam.json").read_text()
    adapter = TavilyAdapter("tvly-test", transport=FakePost(body))
    payloads = adapter.observe_for_work(
        "Splam: a deep-learning-based splice site predictor",
        now=datetime(2026, 8, 27, tzinfo=UTC),
    )
    assert payloads, "real fixture should yield github/web signals"
    githubs = [p for p in payloads if p["source"] == "tavily-github"]
    assert githubs and githubs[0]["external_id"]  # repo full_name
    # §9.3 字段齐全；§5.1C：payload 是 community signal，不含 work 语义
    for p in payloads:
        assert p["evidence_url"].startswith("http") and p["observed_at"]
    # 只有 URL 没有论文身份——永不变成 work（结构上无 doi/pmid/arxiv 字段）
    assert "doi" not in payloads[0] and "pmid" not in payloads[0]


def test_http_error_raises():
    class Failing:
        def post_json(self, url, headers, payload):
            return 432, "quota exceeded"

    import pytest

    from academic_brief.sources.base import AdapterError

    with pytest.raises(AdapterError, match="432"):
        TavilyAdapter("k", transport=Failing()).search("x")
