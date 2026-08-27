"""来源适配器框架（设计文档 §5.2，Epic B）。

每个适配器必须具备：增量游标或时间窗、请求限流和指数退避、原始响应快照、
API/解析器版本、幂等写入（由 ingest 层保证）、健康检查、固定夹具单测。

传输层抽象：适配器只依赖 HttpTransport；测试注入 StaticTransport（离线），
生产注入 RateLimitedTransport（限流 + 退避 + 尊重 Retry-After）。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Protocol
from urllib.parse import urlencode


@dataclass(frozen=True)
class Response:
    status: int
    text: str
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300


class HttpTransport(Protocol):
    """最小传输接口：GET + 参数。适配器不做其他 HTTP 动作。"""

    def get(self, url: str, params: dict[str, str] | None = None) -> Response: ...


class StaticTransport:
    """测试用离线传输：按 URL 关键字匹配夹具内容，不触网。"""

    def __init__(self, mapping: dict[str, str]):
        # mapping: {url_substring: body_text}
        self._mapping = mapping
        self.requests: list[str] = []

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        self.requests.append(url + ("?" + urlencode(params) if params else ""))
        for key, body in self._mapping.items():
            if key in url:
                return Response(200, body)
        return Response(404, "", {})  # 未知 URL = 来源侧 404，调用方按"无结果"处理


def today_utc() -> date:
    """UTC 今日（DTZ011：不用本地时区 date.today）。"""
    return datetime.now(UTC).date()


def backoff_delay(attempt: int, retry_after: str | None = None) -> float:
    """指数退避秒数（§17.3）：尊重 Retry-After，其次 2^n 封顶。"""
    if retry_after:
        try:
            return min(float(retry_after), 60.0)
        except ValueError:
            pass
    return min(2.0**attempt, 60.0)


class RateLimitedTransport:
    """生产传输：每主机最小间隔 + 429/5xx 指数退避重试。

    只用标准库 http.client（Phase 0 不引 httpx 依赖之外的复杂度）。
    max_retries 之后把最后一次响应原样交还，由适配器决定失败语义。
    """

    def __init__(
        self,
        min_interval: float = 1.0,
        max_retries: int = 3,
        timeout: float = 30.0,
        sleeper=time.sleep,
        clock=time.monotonic,
    ):
        self._min_interval = min_interval
        self._max_retries = max_retries
        self._timeout = timeout
        self._sleep = sleeper
        self._clock = clock
        self._last_request_at = 0.0

    def _throttle(self) -> None:
        elapsed = self._clock() - self._last_request_at
        if elapsed < self._min_interval:
            self._sleep(self._min_interval - elapsed)
        self._last_request_at = self._clock()

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        import http.client
        from urllib.parse import urlparse, urlunparse

        full = url + ("?" + urlencode(params) if params else "")
        parsed = urlparse(full)
        conn = (
            http.client.HTTPSConnection(parsed.netloc, timeout=self._timeout)
            if parsed.scheme == "https"
            else http.client.HTTPConnection(parsed.netloc, timeout=self._timeout)
        )
        path = urlunparse(parsed._replace(scheme="", netloc=""))
        last = Response(0, "")
        try:
            for attempt in range(self._max_retries + 1):
                self._throttle()
                try:
                    conn.request(
                        "GET",
                        path,
                        headers={
                            "User-Agent": "academic-brief-agent/0.1 (research digest; contact: local)"
                        },
                    )
                    resp = conn.getresponse()
                    body = resp.read().decode("utf-8", errors="replace")
                    headers = {k.lower(): v for k, v in resp.getheaders()}
                    last = Response(resp.status, body, headers)
                except OSError as exc:
                    last = Response(0, f"transport-error: {exc}")
                if (last.status == 429 or last.status >= 500) and attempt < self._max_retries:
                    self._sleep(backoff_delay(attempt, last.headers.get("retry-after")))
                    continue
                return last
        finally:
            conn.close()
        return last


@dataclass
class RawWork:
    """发现层原始记录：source 的原始表示，未归一。"""

    source_id: str
    external_id: str
    payload: dict[str, Any]


@dataclass
class DiscoveryBatch:
    """一次 discover 的产出 + 下次增量位置。"""

    source_id: str
    items: list[RawWork]
    next_cursor: str | None = None


class AdapterError(Exception):
    """来源故障：必须被 discovery 工作流隔离，不得污染其他来源（§21 验收三）。"""


class SourceAdapter(Protocol):
    source_id: str
    parser_version: str

    def discover(self, cursor: str | None) -> DiscoveryBatch: ...

    def healthcheck(self) -> bool: ...
