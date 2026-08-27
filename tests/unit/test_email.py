"""邮件渠道（G5）：消息构造、fake 发送、失败记录。"""
from __future__ import annotations

from academic_brief.delivery.email import EmailChannel


def _digest() -> dict:
    return {
        "digest_id": "d",
        "digest_type": "weekly",
        "generated_at": "2026-08-31T08:00:00+00:00",
        "situation_summary": "本周收录 5 篇。",
        "items": [
            {"paper_brief": {"title": "Paper A", "one_sentence": "does A"}, "tier": "featured"},
            {"paper_brief": {"title": "Paper B", "one_sentence": "does B"}, "tier": "topic"},
        ],
        "auto_generated_notice": "自动生成声明",
    }


def test_send_ok_with_fake():
    sent: list = []

    def fake(msg):
        sent.append(msg)
        return None

    ch = EmailChannel("smtp://u:p@smtp.test:587", "brief@x", "boss@y", send_func=fake)
    r = ch.send_weekly(_digest(), "https://example.com/weekly.html")
    assert r.ok and len(sent) == 1
    msg = sent[0]
    assert msg["Subject"] == "学术快报·周报 2026-08-31"
    assert msg["To"] == "boss@y"
    body = msg.get_content()
    assert "Paper A" in body and "does B" not in body  # 邮件只列重点
    assert "https://example.com/weekly.html" in body


def test_send_failure_reported():
    def failing(msg):
        return "SMTPException: relay denied"

    r = EmailChannel("smtp://x", "a@b", "c@d", send_func=failing).send_weekly(_digest(), None)
    assert not r.ok and "relay denied" in (r.error or "")
