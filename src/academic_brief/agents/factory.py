"""分析器工厂（Epic E1 运行时选择，§4.1 模型可替换）。

ANALYZER=llm（需 LLM_API_KEY）| rule（默认，确定性基线）。
llm 模式 key 缺失 → 显式警告 + 回退 rule（配置错误不该让整期断供，
但会在日志/报告中记录 fallback 事实）。
"""

from __future__ import annotations

import os
from collections.abc import Callable

import structlog

from .llm_analyzer import from_env as _llm_from_env
from .rule_analyzer import SpanRef, WorkMeta, analyze_paper

log = structlog.get_logger("analyzer_factory")

Analyzer = Callable[[WorkMeta, list[SpanRef]], dict]


def get_analyzer() -> tuple[Analyzer, str]:
    """返回 (analyze 函数, model_version)。"""
    mode = os.environ.get("ANALYZER", "rule").lower()
    if mode == "llm":
        llm = _llm_from_env()
        if llm is not None:
            return llm.analyze, "llm-analyzer.v1"
        log.warning("analyzer.fallback_to_rule", reason="ANALYZER=llm but LLM_API_KEY missing")
    return analyze_paper, "rule-analyzer.v1"
