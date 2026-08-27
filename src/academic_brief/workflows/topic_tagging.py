"""主题标注工作流（§14.1 topic_prefilter 步骤，Epic F1）。

对"尚无该专题规则评分"的 work 执行确定性预筛：
- work_topics：幂等 upsert（同 work × topic × source 覆盖分数）；
- assessments：append-only 记录每次评分（含命中词表，可解释）。

语义评分（相关性 Agent）是第二阶段，不改写规则标签，只并行补充。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal

import structlog
from sqlalchemy import exists, select
from sqlalchemy.orm import Session, sessionmaker

from ..config import PREFILTER_MODEL_VERSION, PROMPT_VERSION
from ..models import Assessment, SourceRecord, Work, WorkTopic
from ..ranking.prefilter import PrefilterResult, TopicPack, load_packs, score_work

log = structlog.get_logger("topic_tagging")


@dataclass
class TaggingReport:
    scored: int = 0
    tagged: int = 0
    by_topic: dict[str, int] = field(default_factory=dict)
    packs: list[str] = field(default_factory=list)


def _has_rule_assessment(session: Session, work_id: uuid.UUID, topic_id: str) -> bool:
    stmt = select(
        exists().where(
            Assessment.work_id == work_id,
            Assessment.topic_id == topic_id,
            Assessment.assessment_type == "relevance",
            Assessment.model_version == PREFILTER_MODEL_VERSION,
        )
    )
    return bool(session.execute(stmt).scalar())


def _score_one_work(work: Work, packs: list[TopicPack]) -> list[tuple[TopicPack, PrefilterResult]]:
    venue_name = (work.venue or {}).get("name")
    return [
        (pack, score_work(pack, title=work.title, abstract=work.abstract, venue_name=venue_name))
        for pack in packs
    ]


def run_topic_tagging(
    session_factory: sessionmaker[Session],
    packs: list[TopicPack] | None = None,
    limit: int = 200,
    run_id: str | None = None,
) -> TaggingReport:
    """幂等：已有规则评分的 work×topic 跳过；新评分 append-only 入库。"""
    packs = packs or load_packs()
    report = TaggingReport(packs=[f"{p.id}.v{p.version}" for p in packs])

    with session_factory() as session:
        works = (
            session.execute(select(Work).order_by(Work.created_at).limit(limit * 5)).scalars().all()
        )
        pending = [
            w for w in works if any(not _has_rule_assessment(session, w.id, p.id) for p in packs)
        ][:limit]

    for work in pending:
        with session_factory() as session:
            fresh = session.get(Work, work.id)
            if fresh is None:  # pragma: no cover
                continue
            results = _score_one_work(fresh, packs)
            report.scored += 1
            for pack, result in results:
                if _has_rule_assessment(session, fresh.id, pack.id):
                    continue
                session.add(
                    Assessment(
                        work_id=fresh.id,
                        topic_id=pack.id,
                        assessment_type="relevance",
                        score=Decimal(str(result.score)),
                        dimensions={
                            "positive_hits": result.positive_hits,
                            "negative_hits": result.negative_hits,
                            "matched_positive": result.matched_positive,
                            "matched_negative": result.matched_negative,
                            "venue_matched": result.venue_matched,
                            "passed": result.passed,
                            "pack_version": pack.version,
                        },
                        rationale=result.rationale,
                        model_version=PREFILTER_MODEL_VERSION,
                        prompt_version=PROMPT_VERSION,
                        run_id=uuid.UUID(run_id) if run_id else None,
                    )
                )
                if result.passed:
                    session.add(
                        WorkTopic(
                            work_id=fresh.id,
                            topic_id=pack.id,
                            score=Decimal(str(result.score)),
                            matched_terms=result.matched_positive,
                            assignment_source="rule-prefilter",
                            pack_version=pack.version,
                            model_version=PREFILTER_MODEL_VERSION,
                        )
                    )
                    report.tagged += 1
                    report.by_topic[pack.id] = report.by_topic.get(pack.id, 0) + 1
            session.commit()
        log.info("topic_tagging.work", work_id=str(fresh.id), run_id=run_id)

    log.info("topic_tagging.done", scored=report.scored, tagged=report.tagged, run_id=run_id)
    return report


def topics_for_work(session: Session, work_id: uuid.UUID) -> list[str]:
    """读取某 work 的规则标签（多标签，§2.1）。"""
    rows = (
        session.execute(
            select(WorkTopic.topic_id).where(
                WorkTopic.work_id == work_id, WorkTopic.assignment_source == "rule-prefilter"
            )
        )
        .scalars()
        .all()
    )
    return sorted(rows)


__all__ = ["SourceRecord", "TaggingReport", "run_topic_tagging", "topics_for_work"]
