"""LLM 分析器（E1/E3）：证据纪律、修复机会、数值核验、退避重试、工厂回退。全离线。"""

from __future__ import annotations

import json

import pytest

from academic_brief.agents.factory import get_analyzer
from academic_brief.agents.llm_analyzer import LlmAnalyzer, LlmClient, _parse_jsonish
from academic_brief.agents.rule_analyzer import AnalysisError, SpanRef, WorkMeta


class FakeTransport:
    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.failures: list[tuple[int, str, dict[str, str]]] = []

    def post_json(self, url, headers, payload):
        self.calls.append(payload)
        if self.failures:
            return self.failures.pop(0)
        body = json.dumps({"choices": [{"message": {"content": self.replies.pop(0)}}]})
        return 200, body, {}


def meta() -> WorkMeta:
    return WorkMeta(
        work_id="00000000-0000-0000-0000-000000000001",
        title="EnsembleSplice: ensemble deep learning model for splice site prediction",
        abstract="Ensemble approach achieving 98.7% accuracy.",
        peer_review_status="peer_reviewed",
        canonical_doi="10.1186/s12859-022-04971-w",
        topics=["ai_rna_splicing"],
    )


def spans() -> list[SpanRef]:
    return [
        SpanRef(
            "aaaa0000-0000-0000-0000-000000000001",
            "Abstract",
            "Ensemble approach for splice site prediction.",
        ),
        SpanRef(
            "bbbb0000-0000-0000-0000-000000000002",
            "Methods",
            "We combine CNN and LSTM on HS3D dataset.",
        ),
        SpanRef(
            "cccc0000-0000-0000-0000-000000000003",
            "Performance evaluation",
            "The model achieved 98.7% accuracy and 97.1% specificity on HS3D.",
        ),
    ]


def _valid_fields() -> dict:
    return {
        "one_sentence": "提出集成深度学习模型预测剪接位点。",
        "why_now": None,
        "problem": "剪接位点预测精度受限。",
        "method": "集成 CNN 与 LSTM。",
        "data_and_evaluation": "在 HS3D 数据集评测。",
        "main_findings": [
            {
                "statement": "在 HS3D 上达到 98.7% 准确率。",
                "evidence_ref": "cccc0000-0000-0000-0000-000000000003",
            }
        ],
        "limitations": [],
        "confidence": "medium",
    }


def _analyzer(replies: list[str]) -> tuple[LlmAnalyzer, FakeTransport]:
    t = FakeTransport(replies)
    return LlmAnalyzer(LlmClient("sk-test", "https://fake/v1", "fake-model", transport=t)), t


def test_happy_path_valid_brief():
    az, t = _analyzer([json.dumps(_valid_fields(), ensure_ascii=False)])
    brief = az.analyze(meta(), spans())
    assert brief["confidence"] == "medium"
    assert brief["main_findings"][0]["evidence_ref"] == "cccc0000-0000-0000-0000-000000000003"
    assert len(t.calls) == 1
    # 证据纪律：prompt 只含授权 span id
    sent = json.dumps(t.calls[0], ensure_ascii=False)
    assert "cccc0000" in sent


def test_unknown_span_ref_rejected_then_repaired():
    bad = _valid_fields()
    bad["main_findings"] = [
        {"statement": "达到 99.9% 准确率。", "evidence_ref": "deadbeef-0000-0000-0000-00000000000x"}
    ]
    az, t = _analyzer(
        [json.dumps(bad, ensure_ascii=False), json.dumps(_valid_fields(), ensure_ascii=False)]
    )
    brief = az.analyze(meta(), spans())
    assert len(t.calls) == 2  # 一次修复机会（§17.3）
    assert brief["main_findings"][0]["evidence_ref"].startswith("cccc")


def test_fabricated_number_rejected():
    bad = _valid_fields()
    bad["main_findings"] = [
        {
            "statement": "在 HS3D 上达到 99.5% 准确率。",  # 数字不在 span 里
            "evidence_ref": "cccc0000-0000-0000-0000-000000000003",
        }
    ]
    az, _t = _analyzer([json.dumps(bad, ensure_ascii=False), json.dumps(bad, ensure_ascii=False)])
    with pytest.raises(AnalysisError, match="numeric check failed|failed validation"):
        az.analyze(meta(), spans())


def test_two_failures_drop_item():
    az, t = _analyzer(["不是 JSON", "也不是 JSON"])
    with pytest.raises(AnalysisError):
        az.analyze(meta(), spans())
    assert len(t.calls) == 2


def test_parse_jsonish_strips_fences():
    assert _parse_jsonish('```json\n{"a": 1}\n```') == {"a": 1}
    assert _parse_jsonish('{"a": 1}') == {"a": 1}


def test_factory_default_rule_and_llm_fallback(monkeypatch):
    sel = get_analyzer()
    assert sel.model_version == "rule-analyzer.v1"
    assert sel.prompt_version == "none.v0"
    monkeypatch.setenv("ANALYZER", "llm")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    sel = get_analyzer()  # key 缺失 → 回退 rule
    assert sel.model_version == "rule-analyzer.v1"
    monkeypatch.setenv("LLM_API_KEY", "sk-x")
    sel = get_analyzer()
    assert sel.model_version == "llm-analyzer.v1"
    assert sel.prompt_version == "analyze_paper.v1"


# ---- S3：429/5xx 指数退避重试（§17.3）----


def _retry_client(transport, sleeper) -> LlmClient:
    return LlmClient(
        "sk-test", "https://fake/v1", "fake-model", transport=transport, sleeper=sleeper
    )


def test_retry_429_then_success():
    t = FakeTransport([json.dumps(_valid_fields(), ensure_ascii=False)])
    t.failures = [
        (429, "rate limited", {}),
        (429, "rate limited", {"retry-after": "7"}),
        (500, "boom", {}),
    ]
    delays: list[float] = []
    client = _retry_client(t, delays.append)
    az = LlmAnalyzer(client)
    brief = az.analyze(meta(), spans())
    assert brief["confidence"] == "medium"
    assert len(t.calls) == 4  # 3 次失败 + 1 次成功
    assert delays[0] == 1.0  # 指数退避起步
    assert delays[1] == 7.0  # 尊重 Retry-After（≥ 指数值）
    assert delays[2] == 4.0  # 指数继续


def test_retry_transport_error_then_success():
    t = FakeTransport([json.dumps(_valid_fields(), ensure_ascii=False)])
    t.failures = [(0, "transport-error: x", {})]
    delays: list[float] = []
    az = LlmAnalyzer(_retry_client(t, delays.append))
    az.analyze(meta(), spans())
    assert len(t.calls) == 2
    assert delays == [1.0]


def test_non_retryable_4xx_fails_immediately():
    t = FakeTransport([])
    t.failures = [(400, "bad request", {})]
    delays: list[float] = []
    az = LlmAnalyzer(_retry_client(t, delays.append))
    with pytest.raises(AnalysisError, match="llm http 400"):
        az.analyze(meta(), spans())
    assert len(t.calls) == 1  # 不重试
    assert delays == []


def test_retry_exhaustion_raises():
    t = FakeTransport([])
    t.failures = [(503, "down", {})] * 10
    delays: list[float] = []
    az = LlmAnalyzer(_retry_client(t, delays.append))
    with pytest.raises(AnalysisError, match="after 4 attempts"):
        az.analyze(meta(), spans())
    assert len(t.calls) == 4
    assert len(delays) == 3


# ---- S3：叙事字段数值核验（§13.1 所有精确数字）----


def test_narrative_fabricated_number_rejected_then_repaired():
    bad = _valid_fields()
    bad["method"] = "集成 CNN 与 LSTM，参数量 1.7B。"  # 1.7 不在任何 span
    az, t = _analyzer(
        [json.dumps(bad, ensure_ascii=False), json.dumps(_valid_fields(), ensure_ascii=False)]
    )
    brief = az.analyze(meta(), spans())
    assert len(t.calls) == 2  # 一次修复
    assert "1.7" not in brief["method"]


def test_narrative_year_is_exempt_but_measure_is_not():
    """年份（上下文数字）豁免；精确度量（98.7 之外的新数字）仍拦截。"""
    fields = _valid_fields()
    fields["one_sentence"] = "2024 年提出的集成剪接位点预测模型，准确率 98.7%。"
    az, t = _analyzer([json.dumps(fields, ensure_ascii=False)])
    az.analyze(meta(), spans())  # 2024 豁免、98.7 在 span → 通过
    assert len(t.calls) == 1

    fields2 = _valid_fields()
    fields2["one_sentence"] = "2024 年提出的集成模型，准确率 96.3%。"  # 96.3 不在 span
    az2, _t2 = _analyzer(
        [json.dumps(fields2, ensure_ascii=False), json.dumps(fields2, ensure_ascii=False)]
    )
    with pytest.raises(AnalysisError, match="numeric check failed|failed validation"):
        az2.analyze(meta(), spans())
