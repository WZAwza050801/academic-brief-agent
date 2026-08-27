"""传输层：退避计算（纯函数）与 StaticTransport 行为。"""

from __future__ import annotations

from academic_brief.sources.base import StaticTransport, backoff_delay


def test_backoff_exponential_capped():
    assert backoff_delay(0) == 1.0
    assert backoff_delay(1) == 2.0
    assert backoff_delay(6) == 60.0  # cap


def test_backoff_respects_retry_after():
    assert backoff_delay(0, retry_after="7") == 7.0
    assert backoff_delay(0, retry_after="999") == 60.0  # 封顶
    assert backoff_delay(3, retry_after="garbage") == 8.0  # 回退指数


def test_static_transport_matches_substring_and_records():
    t = StaticTransport({"esearch": '{"ok":1}'})
    resp = t.get("https://x/entrez/eutils/esearch.fcgi", {"db": "pubmed"})
    assert resp.ok and resp.text == '{"ok":1}'
    assert len(t.requests) == 1


def test_static_transport_unknown_url_returns_404():
    t = StaticTransport({})
    resp = t.get("https://unknown.example/api")
    assert resp.status == 404 and not resp.ok
