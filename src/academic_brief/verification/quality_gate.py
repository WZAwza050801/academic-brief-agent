"""发布前硬门禁（§13.1）。

从 `workflows/phase0_smoke.py` 迁出（对抗性审查 2026-08-28 P1-4：生产门禁
不应住在 Phase 0 冒烟模块里被 daily/alert/weekly 跨模块导入），并按 §13.1
从两条扩充为五条：

1. JSON Schema 契约（digest items 里每个 paper_brief 复验）；
2. tier 合法性；
3. evidence_ref 可解析性：main_findings / evidence_refs 引用的 span id 必须
   在调用方提供的该 work 授权 span 集内（§13.1「论文身份和链接可解析」的
   证据维度）。提供映射时缺 work 视为空集（引用必然不可解析）；
   不提供映射则跳过本条（调用方负责）；
4. 密钥与内部信息泄漏（§13.1 第 10 条）：API key/令牌/私钥/飞书 webhook URL
   与系统提示词残留特征串扫描全部文本；内部绝对路径只扫系统书写字段
   （论文原文可能合法出现 `/home/` 等路径示例，属引用不是泄漏）；
5. 禁词（§10.3 措辞纪律）：扫描系统书写字段（auto_generated_notice /
   situation_summary / trend_note / reason_selected）。major_alert 的
   situation_summary 嵌入论文摘要首句（引用），只扫标题词以外的系统字段；
   论文 title 与证据切片不适用——我们只能约束自己的措辞，不能替论文改词。

§13.1 其余条款由各层承担：来源冲突（ingest 去重）、撤稿风险（works.
retraction_status + alert_gate）、重复发送（delivery 幂等键）、长度限制
（分析器 snippet 上限）、HTML 链接可访问性（渲染层，未发布不带链接 §15.2）。
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from typing import Any

from ..schemas.validation import validate_content
from .alert_gate import BANNED_WORDS

# 密钥/凭据形态（扫全部文本；学术文本几乎不可能合法出现这些形态）
_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), label)
    for pattern, label in (
        (r"sk-[A-Za-z0-9_-]{10,}", "api key (sk-)"),
        (r"ghp_[A-Za-z0-9]{20,}", "github token"),
        (r"github_pat_[A-Za-z0-9_]{20,}", "github fine-grained token"),
        (r"AKIA[0-9A-Z]{16}", "aws access key"),
        (r"xoxb-[A-Za-z0-9-]{10,}", "slack token"),
        (r"AIza[0-9A-Za-z_-]{20,}", "google api key"),
        (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key block"),
        (r"Bearer\s+[A-Za-z0-9._-]{15,}", "bearer token"),
        (r"open\.feishu\.cn/open-apis/bot/v2/hook/", "feishu webhook url"),
    )
)

# 系统提示词/修复指令残留（llm_analyzer 提示词特征串；出现即提示词泄漏）
_PROMPT_LEAK_MARKERS: tuple[str, ...] = (
    "证据段（授权材料",
    "重新输出完整 JSON",
    "上次输出被门禁拒绝",
)

# 内部绝对路径（仅扫系统书写字段；/Users/ 是开发机特征，/home/ 常见于论文示例）
_INTERNAL_PATH = re.compile(r"(?:/Users/|/home/)[A-Za-z0-9_.-]+")

_TIERS = ("featured", "topic", "scan")


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from _iter_strings(value)
    elif isinstance(obj, (list, tuple)):
        for value in obj:
            yield from _iter_strings(value)


def _system_authored_texts(digest: dict) -> list[str]:
    """系统自己书写的字段（区别于论文原文引用）：禁词与内部路径的扫描范围。"""
    texts = [str(digest.get("auto_generated_notice") or "")]
    # major_alert 的 situation_summary 嵌入论文摘要首句（引用），不扫禁词；
    # daily/weekly 的是纯系统文本，扫。
    if digest.get("digest_type") != "major_alert":
        texts.append(str(digest.get("situation_summary") or ""))
    for section in digest.get("topic_sections") or []:
        if section.get("trend_note"):
            texts.append(str(section["trend_note"]))
    for item in digest.get("items") or []:
        texts.append(str(item.get("reason_selected") or ""))
    return texts


def quality_gate(
    digest: dict,
    evidence_span_ids: Mapping[str, Collection[str]] | None = None,
) -> None:
    """§13.1 发布硬门禁。收集全部问题后统一 RuntimeError 拒绝（失败显式）。

    evidence_span_ids: work_id → 该 work 本次分析授权的 span id 集
    （set 或 {span_id: content} dict 均可，dict 按 key 判定成员）。
    提供时逐条核验引用可解析性（缺 work 视为空集）；None 表示跳过该条。
    """
    problems: list[str] = []
    # 提供 evidence_span_ids 时，缺 work 视为空授权集（引用必然不可解析）；
    # 整体不提供（None）才跳过可解析性检查（phase0/weekly 调用方负责）。
    if evidence_span_ids is None:
        span_map: Mapping[str, Collection[str]] | None = None
    else:
        span_map = {str(w): ids for w, ids in evidence_span_ids.items()}

    for item in digest.get("items") or []:
        brief = item.get("paper_brief") or {}
        try:
            validate_content("paper-brief", brief)
        except Exception as exc:  # noqa: BLE001 - 门禁收集所有问题后统一拒绝
            problems.append(str(exc))
        if item.get("tier") not in _TIERS:
            problems.append(f"invalid tier: {item.get('tier')!r}")

        work_id = str(brief.get("paper_id") or "?")
        authorized = span_map.get(work_id, frozenset()) if span_map is not None else None
        for f in brief.get("main_findings") or []:
            ref = str(f.get("evidence_ref") or "")
            if not ref:
                problems.append(f"{work_id}: finding without evidence_ref")
            elif authorized is not None and ref not in authorized:
                problems.append(f"{work_id}: evidence_ref {ref} not in authorized spans")
        for ref in brief.get("evidence_refs") or []:
            sid = str((ref or {}).get("span_id") or "")
            if sid and authorized is not None and sid not in authorized:
                problems.append(f"{work_id}: evidence_refs span {sid} not in authorized spans")

    # 4a) 密钥/提示词泄漏：全部文本（含论文引用——密钥形态不存在合法引用）
    for text in _iter_strings(digest):
        for pattern, label in _SECRET_PATTERNS:
            if pattern.search(text):
                problems.append(f"secret leak: {label}")
                break
        for marker in _PROMPT_LEAK_MARKERS:
            if marker in text:
                problems.append(f"prompt leak: {marker!r}")
                break

    # 5) 禁词 + 4b) 内部路径：系统书写字段
    for text in _system_authored_texts(digest):
        lowered = text.lower()
        for word in BANNED_WORDS:
            hit = word in lowered if word.isascii() else word in text
            if hit:
                problems.append(f"banned word in system text: {word!r}")
        path_match = _INTERNAL_PATH.search(text)
        if path_match:
            problems.append(f"internal path leak: {path_match.group(0)!r}")

    # 去重保序（同一问题会在多条文本上重复命中）
    unique: list[str] = []
    for p in problems:
        if p not in unique:
            unique.append(p)
    if unique:
        raise RuntimeError(f"quality gate rejected: {unique}")
