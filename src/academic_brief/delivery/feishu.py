"""飞书自定义机器人渠道（Epic G4，设计文档 §15）。

- 卡片消息（interactive）；链接只在 HTML 已发布且配置了公网基址时携带
  （§15.2：消息不得指向未成功发布的页面）；
- webhook URL 是密钥：不入库、不入日志——destination 只存指纹（sha256 前 8 位）；
- 429/飞书 9499 限流码 → 指数退避重试（§17.3）。
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Protocol


class Poster(Protocol):
    def post_json(self, url: str, payload: dict) -> tuple[int, str]: ...


class UrllibPoster:
    """标准库实现；超时 15s。"""

    def post_json(self, url: str, payload: dict) -> tuple[int, str]:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status, resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8", errors="replace")
        except urllib.error.URLError as exc:
            return 0, f"transport-error: {exc}"


def webhook_fingerprint(webhook_url: str) -> str:
    return "feishu-webhook:" + hashlib.sha256(webhook_url.encode()).hexdigest()[:8]


def build_daily_card(digest: dict, published_url: str | None) -> dict:
    """日报 interactive 卡片。digest 为通过契约的 digest 对象。"""
    date = digest["generated_at"][:10]
    featured = [i for i in digest["items"] if i.get("tier") == "featured"]
    status_badge = {
        "peer_reviewed": "🟢 同行评审",
        "preprint": "🟡 预印本",
        "unknown": "⚪ 状态未知",
    }

    elements: list[dict] = [
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": f"**今日一句话态势**\n{digest.get('situation_summary') or '见完整日报'}",
            },
        },
        {"tag": "hr"},
    ]
    for idx, item in enumerate(featured, start=1):
        b = item["paper_brief"]
        badge = status_badge.get(b["publication_status"], "⚪ 状态未知")
        lines = [
            f"**{idx}. {b['title']}**",
            b["one_sentence"],
            f"{badge} · 置信度 {b['confidence']} · 专题 {'/'.join(b['topics'])}",
        ]
        if b.get("main_findings"):
            f0 = b["main_findings"][0]
            lines.append(f"关键发现（证据 {f0['evidence_ref'][:8]}）：{f0['statement'][:80]}…")
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content": "\n".join(lines)}})

    elements.append({"tag": "hr"})
    if published_url:
        elements.append(
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "📖 阅读完整日报"},
                        "url": published_url,
                        "type": "primary",
                    }
                ],
            }
        )
    else:
        elements.append(
            {
                "tag": "note",
                "elements": [
                    {
                        "tag": "plain_text",
                        "content": "完整 HTML 已生成（未配置公网基址，暂不附链接）",
                    }
                ],
            }
        )
    elements.append(
        {
            "tag": "note",
            "elements": [
                {"tag": "plain_text", "content": digest.get("auto_generated_notice", "自动生成")}
            ],
        }
    )

    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": f"📚 学术快报 · {date}"},
                "template": "blue",
            },
            "elements": elements,
        },
    }


@dataclass
class FeishuResult:
    ok: bool
    provider_response_id: str | None
    error: str | None


_RATE_LIMIT_CODES = {9499, 11251}  # 飞书限流/频率限制业务码


class FeishuChannel:
    """发送 + 限流退避。重试由幂等键保护（§17.3）。"""

    def __init__(
        self,
        webhook_url: str,
        poster: Poster | None = None,
        max_retries: int = 3,
        sleeper=time.sleep,
    ):
        self._url = webhook_url
        self._poster = poster or UrllibPoster()
        self._max_retries = max_retries
        self._sleep = sleeper

    def send_daily(self, digest: dict, published_url: str | None) -> FeishuResult:
        payload = build_daily_card(digest, published_url)
        return self._send_payload(payload)

    def send_daily_alert(self, digest: dict, published_url: str | None) -> FeishuResult:
        payload = build_alert_card(digest, published_url)
        return self._send_payload(payload)

    def _send_payload(self, payload: dict) -> FeishuResult:
        error: str | None = None
        for attempt in range(self._max_retries + 1):
            status, body = self._poster.post_json(self._url, payload)
            if status == 200:
                try:
                    data = json.loads(body)
                except json.JSONDecodeError:
                    return FeishuResult(False, None, f"invalid response body: {body[:200]}")
                if data.get("code") == 0:
                    return FeishuResult(
                        True, str(data.get("data", {}).get("message_id", "")) or None, None
                    )
                if data.get("code") in _RATE_LIMIT_CODES and attempt < self._max_retries:
                    self._sleep(min(2.0**attempt, 30.0))
                    continue
                return FeishuResult(
                    False, None, f"feishu code={data.get('code')} msg={data.get('msg')}"
                )
            if (status == 429 or status >= 500) and attempt < self._max_retries:
                self._sleep(min(2.0**attempt, 30.0))
                continue
            error = f"HTTP {status}: {body[:200]}"
        return FeishuResult(False, None, error or "exhausted retries")


def build_alert_card(digest: dict, published_url: str | None) -> dict:
    """major_alert 卡片（§12.4：30–60 秒可读完）。措辞纪律由门禁保证。"""
    summary = digest.get("situation_summary") or "高优先级论文提醒"
    title_word = summary.split("】")[0].lstrip("【") if "】" in summary else "高优先级论文提醒"
    item = digest["items"][0]
    b = item["paper_brief"]
    badge = {
        "peer_reviewed": "🟢 同行评审",
        "preprint": "🟡 预印本",
        "unknown": "⚪ 状态未知",
    }.get(b["publication_status"], "⚪ 状态未知")

    lines = [
        f"**{b['title']}**",
        b["one_sentence"],
        f"{badge} · 置信度 {b['confidence']} · 触发原因：{item.get('reason_selected', '')[:120]}",
    ]
    for f in b.get("main_findings", [])[:2]:
        lines.append(f"· {f['statement'][:90]}")
    elements: list[dict] = [
        {"tag": "div", "text": {"tag": "lark_md", "content": "\n".join(lines)}},
        {"tag": "hr"},
    ]
    if published_url:
        elements.append(
            {
                "tag": "action",
                "actions": [
                    {
                        "tag": "button",
                        "text": {"tag": "plain_text", "content": "📄 查看完整分析"},
                        "url": published_url,
                        "type": "danger",
                    }
                ],
            }
        )
    elements.append(
        {
            "tag": "note",
            "elements": [
                {"tag": "plain_text", "content": digest.get("auto_generated_notice", "自动生成")}
            ],
        }
    )
    return {
        "msg_type": "interactive",
        "card": {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": f"🚨 {title_word} · 学术快报"},
                "template": "red",
            },
            "elements": elements,
        },
    }
