"""数值核验（E4-lite，设计文档 §11.3 事实核验器的确定性子集）。

规则：分析陈述中的每个数字（整数/小数/百分数）必须逐字出现在其引用的
证据段原文中。这是发布硬门禁的一部分（§13.1：所有精确数字均有 evidence
ref——且 ref 真的包含该数字）。

纯函数、零依赖；规则分析器天然满足（陈述即 span 摘录），LLM 分析器
必须过此关。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_STRIP = re.compile(r"[^0-9.]")
# 无信息量数字（列表序号、"one-hot"里的 1、版本号等常见噪声，白名单化）
_TRIVIAL = {"1", "2", "3", "0", "one"}
# 叙事字段（one_sentence/problem/…）另放宽年份：年份是上下文数字而非精确度量
# （§13.1 针对精确数字）；main_findings 中的数字（含年份）仍逐字严格核验。
_NARRATIVE_TRIVIAL = _TRIVIAL | {str(y) for y in range(1900, 2100)}


@dataclass(frozen=True)
class NumericViolation:
    statement: str
    number: str
    evidence_ref: str
    span_excerpt: str


def _normalize(text: str) -> set[str]:
    """文本中出现的数字集合（原样 + 去前导零两种形态）。"""
    out: set[str] = set()
    for m in _NUMBER.finditer(text):
        raw = m.group(0)
        out.add(raw)
        if raw.startswith("0") and "." in raw or "." not in raw and raw != "0":
            out.add(raw.lstrip("0") or "0")
    return out


def check_findings(findings: list[dict], spans_by_id: dict[str, str]) -> list[NumericViolation]:
    """校验 findings。返回违规清单（空=通过）。

    引用了不存在的 span → 视为违规（编号为 "<missing>"）。
    """
    violations: list[NumericViolation] = []
    for f in findings or []:
        statement = str(f.get("statement", ""))
        ref = str(f.get("evidence_ref", ""))
        span_text = spans_by_id.get(ref)
        if span_text is None:
            violations.append(
                NumericViolation(statement[:80], ref, "<missing-span>", "(span 不存在)")
            )
            continue
        allowed = _normalize(span_text)
        for num in _NUMBER.findall(statement):
            if num in _TRIVIAL:
                continue
            if num not in allowed and num.lstrip("0") not in allowed:
                violations.append(NumericViolation(statement[:80], num, ref, span_text[:100]))
    return violations


def check_narrative_fields(
    texts: dict[str, str], spans_by_id: dict[str, str]
) -> list[NumericViolation]:
    """校验叙事字段中的数字（§13.1：所有精确数字均须可在证据中找到）。

    与 findings 不同，叙事字段（one_sentence/problem/method/data_and_evaluation/
    why_now/limitations）在 PaperBrief 契约中没有逐字段 evidence_ref，因此规则是：
    字段中的每个非平凡数字必须逐字出现在**至少一个**授权证据段中。
    年份（1900–2099）视为上下文数字豁免（精确度量仍严格）。
    """
    if not spans_by_id:
        return []
    allowed: set[str] = set()
    for span_text in spans_by_id.values():
        allowed |= _normalize(span_text)
    violations: list[NumericViolation] = []
    for field, text in texts.items():
        if not text:
            continue
        for num in _NUMBER.findall(text):
            if num in _NARRATIVE_TRIVIAL:
                continue
            if num not in allowed and num.lstrip("0") not in allowed:
                violations.append(
                    NumericViolation(text[:80], num, f"<field:{field}>", "(不在任何授权证据段)")
                )
    return violations
