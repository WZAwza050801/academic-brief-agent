"""§14.2 `verify_claims` 独立 DAG 步骤（对抗性审查 2026-08-28 P1-3）。

此前数值核验只在 LLM 分析器内联执行（`llm_analyzer._post_validate`）；默认
`ANALYZER=rule` 的 daily 链路与 alert 链路完全不执行任何核验——rule 路径
只是「findings 恰为 span 原文切片」从而空真。独立成 DAG 步骤后：即使对
rule 路径为空真也每次执行，防止将来分析器演化后出现无人核验的 drift。

违规处理遵循 §13.2「个别论文分析失败 → 从本期移除，不阻塞整期」：
本函数只返回裁决（ClaimVerdict），由调用方决定移除/告警。
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .numeric_check import NumericViolation, check_findings, check_narrative_fields

__all__ = ["ClaimVerdict", "verify_claims"]


@dataclass(frozen=True)
class ClaimVerdict:
    """单篇 brief 的核验裁决。ok=False 时 violations 至少一条。"""

    work_id: str
    violations: tuple[NumericViolation, ...]

    @property
    def ok(self) -> bool:
        return not self.violations


def _span_contents(spans: Mapping[str, str] | Iterable[Any] | None) -> dict[str, str]:
    """接受 {span_id: content} 或 SpanRef 列表（分析循环里两者都顺手）。"""
    if isinstance(spans, Mapping):
        return dict(spans)
    if spans is None:
        return {}
    return {s.span_id: s.content for s in list(spans)}


def verify_claims(
    briefs: Mapping[str, dict],
    spans_by_work: Mapping[str, Mapping[str, str] | Iterable[Any] | None],
) -> list[ClaimVerdict]:
    """对每篇 brief 执行数值核验（findings 逐字 + 叙事字段任一 span）。

    briefs: work_id → PaperBrief（dict）。
    spans_by_work: work_id → {span_id: content} 或 SpanRef 列表（授权证据）。
    缺 work 的 spans 视为无证据：含非平凡数字的陈述必然违规（诚实失败）。
    """
    verdicts: list[ClaimVerdict] = []
    for work_id, brief in briefs.items():
        spans = _span_contents(spans_by_work.get(work_id))
        violations = list(check_findings(brief.get("main_findings") or [], spans))
        limitations_text = " ".join(
            str(x.get("statement") if isinstance(x, dict) else x)
            for x in (brief.get("limitations") or [])
        )
        narrative = {
            "one_sentence": str(brief.get("one_sentence") or ""),
            "problem": str(brief.get("problem") or ""),
            "method": str(brief.get("method") or ""),
            "data_and_evaluation": str(brief.get("data_and_evaluation") or ""),
            "why_now": str(brief.get("why_now") or ""),
            "limitations": limitations_text,
        }
        violations.extend(check_narrative_fields(narrative, spans))
        verdicts.append(ClaimVerdict(work_id, tuple(violations)))
    return verdicts
