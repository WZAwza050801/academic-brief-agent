"""邮件渠道（Epic G5，设计文档 §15.1：周报和归档）。

smtp://user:pass@host:port 配置（SMTP_URL）；未配置 → 优雅 skipped
（与飞书渠道同语义）。发送函数可注入（测试用 fake）。
"""

from __future__ import annotations

import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from urllib.parse import urlparse

import structlog

log = structlog.get_logger("email")


@dataclass
class EmailResult:
    ok: bool
    error: str | None


def _smtp_send(smtp_url: str, sender: str, recipient: str, msg: EmailMessage) -> str | None:
    """标准库 SMTP 发送。返回错误信息或 None（成功）。"""
    parsed = urlparse(smtp_url)
    host = parsed.hostname or "localhost"
    port = parsed.port or 587
    try:
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            smtp.starttls()
            if parsed.username:
                import urllib.parse

                userinfo = urllib.parse.unquote(parsed.username)
                if parsed.password:
                    userinfo += ":" + urllib.parse.unquote(parsed.password)
                smtp.login(*userinfo.split(":", 1))
            smtp.send_message(msg, from_addr=sender, to_addrs=[recipient])
        return None
    except (smtplib.SMTPException, OSError) as exc:
        return f"{type(exc).__name__}: {exc}"


class EmailChannel:
    def __init__(self, smtp_url: str, sender: str, recipient: str, send_func=None):
        self._smtp_url = smtp_url
        self._sender = sender
        self._recipient = recipient
        self._send = send_func or (lambda m: _smtp_send(smtp_url, sender, recipient, m))

    def send_weekly(self, digest: dict, published_url: str | None) -> EmailResult:
        date = digest["generated_at"][:10]
        msg = EmailMessage()
        msg["Subject"] = f"学术快报·周报 {date}"
        msg["From"] = self._sender
        msg["To"] = self._recipient
        featured = [i for i in digest["items"] if i.get("tier") == "featured"]
        lines = [digest.get("situation_summary") or "本周周报", ""]
        for i, item in enumerate(featured, 1):
            b = item["paper_brief"]
            lines.append(f"{i}. {b['title']}")
            lines.append(f"   {b['one_sentence']}")
        lines.append("")
        if published_url:
            lines.append(f"完整周报：{published_url}")
        lines.append(digest.get("auto_generated_notice", ""))
        msg.set_content("\n".join(lines))
        error = self._send(msg)
        if error:
            log.error("email.send_failed", error=error)
        return EmailResult(ok=error is None, error=error)
