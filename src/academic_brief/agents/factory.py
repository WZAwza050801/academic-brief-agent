"""分析器工厂（Epic E1 运行时选择，§4.1 模型可替换）。

ANALYZER=llm（需 LLM_API_KEY）| rule（默认，确定性基线）。
llm 模式 key 缺失 → 显式警告 + 回退 rule（配置错误不该让整期断供，
但会在日志/报告中记录 fallback 事实）。

返回 AnalyzerSelection：调用方必须把 model_version/prompt_version 记入
digests 溯源字段（S3 修复：不再恒写 rule-analyzer.v1——那会让
"可审计"承诺在 LLM 开启时失效，对抗性审查 2026-08-28 P1-5）。
"""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass

import structlog

from .llm_analyzer import PROMPT_VERSION as LLM_PROMPT_VERSION
from .llm_analyzer import from_env as _llm_from_env
from .rule_analyzer import SpanRef, WorkMeta, analyze_paper

log = structlog.get_logger("analyzer_factory")

Analyzer = Callable[[WorkMeta, list[SpanRef]], dict]


@dataclass(frozen=True)
class AnalyzerSelection:
    """本次运行实际选中的分析器及其真实版本（进入审计溯源）。"""

    analyze: Analyzer
    model_version: str
    prompt_version: str


def get_analyzer() -> AnalyzerSelection:
    mode = os.environ.get("ANALYZER", "rule").lower()
    if mode == "llm":
        llm = _llm_from_env()
        if llm is not None:
            from .llm_analyzer import MODEL_VERSION as LLM_MODEL_VERSION

            return AnalyzerSelection(llm.analyze, LLM_MODEL_VERSION, LLM_PROMPT_VERSION)
        log.warning("analyzer.fallback_to_rule", reason="ANALYZER=llm but LLM_API_KEY missing")
    return AnalyzerSelection(analyze_paper, "rule-analyzer.v1", "none.v0")
