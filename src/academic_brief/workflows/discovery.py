"""发现工作流（Epic B/H1，设计文档 §14.1 高频发现流前半）。

source_discovery → normalize → deduplicate（ingest 一体完成）。

关键验收（§21 Phase 1）：
- 固定时间窗重跑得到同一规范结果（幂等）；
- 来源故障隔离：单来源 AdapterError 只记 source_state 失败，
  不中断、不回滚其他来源的批次（§13.2 精神：来源故障不污染其他来源）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import structlog
from sqlalchemy.orm import Session, sessionmaker

from ..models import SourceState
from ..normalization.ingest import IngestStats, ingest_batch, now_utc
from ..sources.base import DiscoveryBatch

log = structlog.get_logger("discovery")


@dataclass
class SourceOutcome:
    source_id: str
    ok: bool
    items: int = 0
    error: str | None = None


@dataclass
class DiscoveryReport:
    outcomes: list[SourceOutcome] = field(default_factory=list)
    stats: IngestStats = field(default_factory=IngestStats)

    @property
    def failed_sources(self) -> list[str]:
        return [o.source_id for o in self.outcomes if not o.ok]

    @property
    def ok_sources(self) -> list[str]:
        return [o.source_id for o in self.outcomes if o.ok]


def _load_state(session: Session, source_id: str) -> SourceState:
    state = session.get(SourceState, source_id)
    if state is None:
        state = SourceState(source_id=source_id)
        session.add(state)
        session.flush()
    return state


def run_discovery(
    session_factory: sessionmaker[Session],
    adapters: list[Any],
    run_id: str | None = None,
) -> DiscoveryReport:
    """对所有适配器执行发现→归一→去重→入库。来源级故障隔离。"""
    report = DiscoveryReport()

    for adapter in adapters:
        source_id = adapter.source_id
        # 每个来源独立事务：成功即提交，失败只记状态，不拖垮别的来源
        try:
            with session_factory() as session:
                state = _load_state(session, source_id)
                cursor = state.cursor
                batch: DiscoveryBatch = adapter.discover(cursor)
                stats = ingest_batch(
                    session,
                    [(i.source_id, i.external_id, i.payload) for i in batch.items],
                    parser_version=adapter.parser_version,
                    run_id=run_id,
                )
                state.cursor = batch.next_cursor or cursor
                state.last_success_at = now_utc()
                state.consecutive_failures = 0
                state.last_error = None
                session.commit()
            report.outcomes.append(SourceOutcome(source_id, True, items=len(batch.items)))
            report.stats.created += stats.created
            report.stats.matched += stats.matched
            report.stats.source_records_written += stats.source_records_written
            report.stats.links_created += stats.links_created
            log.info(
                "discovery.source_ok",
                source=source_id,
                items=len(batch.items),
                created=stats.created,
                matched=stats.matched,
                run_id=run_id,
            )
        except Exception as exc:  # noqa: BLE001 - 故障隔离必须捕获一切来源错误
            with session_factory() as session:
                state = _load_state(session, source_id)
                state.consecutive_failures += 1
                state.last_error = f"{type(exc).__name__}: {exc}"[:2000]
                session.commit()
            report.outcomes.append(SourceOutcome(source_id, False, error=str(exc)[:500]))
            log.error("discovery.source_failed", source=source_id, error=str(exc), run_id=run_id)

    return report
