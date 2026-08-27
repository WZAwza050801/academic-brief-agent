"""AnalysisRuntime 协议（Epic E1，设计文档 §4.1）。

业务代码只依赖此协议，不绑定任何模型供应商（§3.1 模型可替换）。
DeepSeek Harness 或任何 OpenAI 兼容实现都在该接口之后；实现在 Epic E2–E4
逐步接入（相关性评审 / 单篇分析 / 事实核验）。

协议约束：
- analyze 输入只包含"当前任务被授权的论文材料"（元数据 + 证据段），
  不给全库、不给网络、不给密钥（§11.6 插件边界）；
- 输出必须是结构化对象（PaperBrief 契约），非法输出由调用方按门禁拒绝；
- 证据引用只允许引用传入的 span_id —— 不允许凭空生成引用（§13.1）。
"""

from __future__ import annotations

from typing import Protocol

from ..models import Work


class AnalysisRuntime(Protocol):
    """§4.1 的 Python 化：模型可替换的分析节点协议。"""

    model_version: str

    def assess_relevance(self, work: Work, topic_ids: list[str]) -> dict: ...

    def analyze_paper(self, work: Work, evidence_spans: list[dict]) -> dict: ...

    def verify_analysis(self, analysis: dict, evidence_spans: list[dict]) -> dict: ...
