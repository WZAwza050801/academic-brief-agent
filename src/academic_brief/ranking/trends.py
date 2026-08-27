"""周度趋势检测（Phase 6，设计文档 §12.3、§21 验收）。

确定性方法：趋势 = 专题词表中的词汇在一周内 ≥2 篇**不同论文**的
标题/方法/摘要中共现。每个趋势都天然带多篇证据（§21：跨论文判断
必须多证据来源——本模块用 MIN_PAPERS 硬门槛强制）。

不做的事（诚实边界）：分歧检测与方法迁移判断需要语义理解，留给
Agent D（Epic E5）；v1 的 trend_note 明确写"共现趋势"。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..ranking.prefilter import TopicPack

MIN_PAPERS_PER_TREND = 2
MAX_TRENDS_PER_TOPIC = 3


@dataclass(frozen=True)
class PaperLite:
    work_id: str
    title: str
    method: str
    abstract: str | None


@dataclass
class Trend:
    term: str
    topic_id: str
    papers: list[PaperLite] = field(default_factory=list)

    @property
    def size(self) -> int:
        return len(self.papers)

    def render_note(self) -> str:
        titles = "；".join(p.title[:40] for p in self.papers[:4])
        return (
            f"共现趋势：本周 {self.size} 篇论文共同涉及「{self.term}」"
            f"（{titles}{'…' if self.size > 4 else ''}）"
        )


def _term_pattern(term: str) -> re.Pattern[str]:
    return re.compile(re.escape(term) + r"(?:s|es)?", re.IGNORECASE)


def detect_trends(topic_pack: TopicPack, papers: list[PaperLite]) -> list[Trend]:
    """检测某专题内的共现趋势。papers 为该专题本周的论文。"""
    if len(papers) < MIN_PAPERS_PER_TREND:
        return []

    term_papers: dict[str, list[PaperLite]] = {}
    for paper in papers:
        text = f"{paper.title}\n{paper.method}"
        if paper.abstract:
            text += f"\n{paper.abstract}"
        for term in topic_pack.positive_terms:
            if _term_pattern(term).search(text):
                term_papers.setdefault(term, []).append(paper)

    trends = [
        Trend(term=term, topic_id=topic_pack.id, papers=sorted(papers, key=lambda p: p.title))
        for term, papers in term_papers.items()
        if len({p.work_id for p in papers}) >= MIN_PAPERS_PER_TREND
    ]
    # 热度排序：覆盖论文多的优先；同数按词序稳定
    trends.sort(key=lambda t: (-t.size, t.term))
    return trends[:MAX_TRENDS_PER_TOPIC]


def executive_summary(
    total: int,
    by_topic: dict[str, int],
    featured: int,
    trend_count: int,
    community_count: int,
) -> str:
    topic_parts = "、".join(f"{tid} {n} 篇" for tid, n in sorted(by_topic.items()) if n > 0)
    return (
        f"本周收录 {total} 篇相关论文（{topic_parts or '无专题命中'}）；"
        f"重点深读 {featured} 篇；识别 {trend_count} 个共现趋势方向；"
        f"社区信号观测 {community_count} 条。"
    )
