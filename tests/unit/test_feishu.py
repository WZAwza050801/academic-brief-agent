"""飞书渠道：卡片构建、限流退避、密钥指纹。"""

from __future__ import annotations

import json

from academic_brief.delivery.feishu import FeishuChannel, build_daily_card, webhook_fingerprint


def _digest() -> dict:
    return {
        "digest_id": "d0",
        "digest_type": "daily",
        "generated_at": "2026-08-27T10:00:00+00:00",
        "situation_summary": "窗口内 2 篇通过预筛。",
        "items": [
            {
                "paper_brief": {
                    "title": "Paper A",
                    "one_sentence": "Does A.",
                    "publication_status": "peer_reviewed",
                    "confidence": "medium",
                    "topics": ["ai_rna_splicing"],
                    "main_findings": [
                        {
                            "statement": "Achieved 98.7% accuracy on HS3D benchmark.",
                            "evidence_ref": "55555555-5555-5555-5555-555555555555",
                        }
                    ],
                },
                "tier": "featured",
            },
            {
                "paper_brief": {
                    "title": "Paper B",
                    "one_sentence": "Does B.",
                    "publication_status": "preprint",
                    "confidence": "low",
                    "topics": ["medical_imaging_cv"],
                    "main_findings": [],
                },
                "tier": "topic",
            },
        ],
        "auto_generated_notice": "自动生成声明",
    }


class FakePoster:
    def __init__(self, responses: list[tuple[int, str]]):
        self.responses = responses
        self.calls: list[dict] = []

    def post_json(self, url, payload):
        self.calls.append(payload)
        return self.responses.pop(0)


def test_card_contains_featured_and_link_only_when_published():
    card = build_daily_card(_digest(), "https://example.com/daily-2026-08-27.html")
    assert card["msg_type"] == "interactive"
    content = json.dumps(card, ensure_ascii=False)
    assert "Paper A" in content and "Paper B" not in content  # 卡片只放重点
    assert "https://example.com/daily-2026-08-27.html" in content
    # 无公网链接 → 不携带失效入口（§15.2）
    card2 = build_daily_card(_digest(), None)
    assert "url" not in json.dumps(card2).replace("wide_screen_mode", "")


def test_send_success_first_try():
    poster = FakePoster(
        [(200, json.dumps({"code": 0, "msg": "success", "data": {"message_id": "om_123"}}))]
    )
    ch = FeishuChannel("https://open.feishu.cn/hook/SECRET", poster=poster)
    r = ch.send_daily(_digest(), None)
    assert r.ok and r.provider_response_id == "om_123"
    assert len(poster.calls) == 1


def test_send_retries_on_rate_limit_then_succeeds():
    poster = FakePoster(
        [
            (200, json.dumps({"code": 9499, "msg": "too many"})),
            (200, json.dumps({"code": 0, "msg": "success"})),
        ]
    )
    sleeps: list[float] = []
    ch = FeishuChannel("https://open.feishu.cn/hook/SECRET", poster=poster, sleeper=sleeps.append)
    r = ch.send_daily(_digest(), None)
    assert r.ok and len(poster.calls) == 2 and len(sleeps) == 1


def test_send_business_error_no_retry():
    poster = FakePoster([(200, json.dumps({"code": 19001, "msg": "bad request"}))])
    ch = FeishuChannel("https://x/hook/S", poster=poster, sleeper=lambda _s: None)
    r = ch.send_daily(_digest(), None)
    assert not r.ok and "19001" in (r.error or "")


def test_webhook_fingerprint_hides_secret():
    fp = webhook_fingerprint("https://open.feishu.cn/hook/SECRET_TOKEN")
    assert fp.startswith("feishu-webhook:") and "SECRET" not in fp
    assert len(fp) == len("feishu-webhook:") + 8
