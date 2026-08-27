"""高优先级提醒门禁（Epic F5，设计文档 §10.3）。

默认拒绝：任何一条硬条件不满足即拒绝（宁可漏发不可滥发——
全自动发布系统的信任来自克制）。

§10.3 条款映射（v1 可执行子集，其余条款随 Agent 成熟度启用）：
1. 主题相关性达到专题阈值          → relevance_score >= TOPIC_THRESHOLD
2. 至少有摘要，且关键元数据完整    → abstract + (DOI|PMID|arXiv)
3. 核验未发现严重事实问题          → v1: 分析器只引用真实 span（rule-analyzer 保证）
4. confidence_score 达标           → brief.confidence != low 或社区匹配 high
5. 学术价值或社区热度至少一个突出  → v1: 社区分 >= 0.7 为突出（学术价值 Agent 待 E 系列）
6. 不处于撤稿/更正/冲突状态        → retraction_status == normal
7. 24 小时内没有发过同一工作       → 查 major_alert digest_items

措辞纪律：默认"高优先级论文提醒"；仅当社区分高且分析置信度非 low 时
才允许"重大进展"；模板禁止"突破/颠覆"（§10.3 末段）。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Digest, DigestItem, Work, WorkVersion

TOPIC_RELEVANCE_THRESHOLD = 2.0  # 预筛分：≥2 命中词或 1 命中+期刊
COMMUNITY_HIGHLIGHT = 0.7
BANNED_WORDS = ("突破", "颠覆", "breakthrough", "revolutionary", "disruptive")
ALERT_REPEAT_WINDOW = timedelta(hours=24)


@dataclass
class GateDecision:
    passed: bool
    title_word: str  # 高优先级论文提醒 | 重大进展
    reasons: list[str] = field(default_factory=list)

    @property
    def rationale_text(self) -> str:
        return "; ".join(self.reasons)


def _related_work_ids(session: Session, work_id: uuid.UUID) -> list[uuid.UUID]:
    """同一工作的其他版本（预印本/正式/重复，§7.2 两侧保留的实体）。"""
    rows = session.execute(
        select(WorkVersion.work_id, WorkVersion.related_work_id).where(
            (WorkVersion.work_id == work_id) | (WorkVersion.related_work_id == work_id)
        )
    ).all()
    ids: set[uuid.UUID] = set()
    for a, b in rows:
        ids.add(a)
        ids.add(b)
    ids.discard(work_id)
    return sorted(ids)


def _alerted_recently(session: Session, work_id: uuid.UUID, now: datetime) -> bool:
    """同一工作（含其版本对端）24h 内已提醒 → 视为重复。"""
    cutoff = now - ALERT_REPEAT_WINDOW
    same_work_ids = [work_id, *_related_work_ids(session, work_id)]
    row = (
        session.execute(
            select(DigestItem.id)
            .join(Digest, Digest.id == DigestItem.digest_id)
            .where(
                Digest.digest_type == "major_alert",
                DigestItem.work_id.in_(same_work_ids),
                Digest.generated_at >= cutoff,
            )
        )
        .scalars()
        .first()
    )
    return row is not None


def major_alert_gate(
    session: Session,
    work: Work,
    *,
    brief: dict,
    relevance_score: float,
    community_score: float,
    community_band: str,
    now: datetime | None = None,
) -> GateDecision:
    now = now or datetime.now(UTC)
    reasons: list[str] = []

    if relevance_score < TOPIC_RELEVANCE_THRESHOLD:
        reasons.append(f"相关性 {relevance_score:g} < 阈值 {TOPIC_RELEVANCE_THRESHOLD:g}")
    if not (work.abstract or "").strip():
        reasons.append("无摘要（§10.3 条款 2）")
    if brief.get("confidence") == "low":
        reasons.append("分析置信度 low（仅摘要级材料，不足以支撑提醒，§10.3 条款 4）")
    if not (work.canonical_doi or work.pmid or work.arxiv_id):
        reasons.append("关键标识符缺失（DOI/PMID/arXiv 全无）")
    if work.retraction_status != "normal":
        reasons.append(f"状态异常：{work.retraction_status}")
    if _alerted_recently(session, work.id, now):
        reasons.append("24 小时内已提醒过同一工作（含其预印本/正式版对端）")

    highlight = community_score >= COMMUNITY_HIGHLIGHT
    if not highlight:
        reasons.append(
            f"社区分 {community_score:g} 未达突出线 {COMMUNITY_HIGHLIGHT:g}（学术价值 Agent 未上线，v1 仅社区维度）"
        )

    if reasons:
        return GateDecision(False, "高优先级论文提醒", reasons)

    # 措辞纪律（§10.3）：默认"高优先级论文提醒"；仅社区信号显著突出
    # （≥0.85，远超 0.7 门槛）且材料置信（非摘要级）才可"重大进展"
    strong = community_score >= 0.85 and brief.get("confidence") in ("medium", "high")
    title_word = "重大进展" if strong else "高优先级论文提醒"
    return GateDecision(
        True,
        title_word,
        [
            f"相关性 {relevance_score:g}",
            f"社区分 {community_score:g}（{community_band}）",
            f"分析置信度 {brief.get('confidence')}",
        ],
    )


def assert_no_banned_words(text: str) -> None:
    """模板措辞门禁：出现禁用词直接抛错（防模板腐化）。"""
    for w in BANNED_WORDS:
        if w in text:
            raise ValueError(f"alert wording violates §10.3: banned word {w!r}")
