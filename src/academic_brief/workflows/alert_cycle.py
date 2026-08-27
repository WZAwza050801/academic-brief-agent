"""提醒周期工作流（§14.1 高频发现流后半 + Epic F5）。

对窗口内候选执行：GitHub 观测 → 社区评分 → 门禁 → major_alert 发布
（HTML 先发布、飞书后提醒，§15.2）→ 审计。

幂等：门禁自带 24h 同工作去重；渠道键 alert+{work短id}+{date}+channel…。
作者自宣不能单独触发提醒（§21 验收）：单一 GitHub 源的自身热度不是
"讨论广度"，cross_source_confirmation 恒 0 已显式建模。
"""

from __future__ import annotations

import uuid
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..agents.factory import get_analyzer
from ..agents.rule_analyzer import AnalysisError, SpanRef, WorkMeta
from ..config import Settings, load_settings
from ..delivery.feishu import FeishuChannel, Poster, webhook_fingerprint
from ..models import (
    CommunityItem,
    DeliveryAttempt,
    Digest,
    DigestItem,
    EvidenceSpan,
    Work,
    WorkTopic,
)
from ..ranking.community import CommunityScore, no_signal_score, score_github
from ..rendering.html import HtmlRenderer
from ..schemas.validation import validate_content
from ..sources.github_signals import GithubSignalAdapter
from ..verification.quality_gate import quality_gate
from ..verification.verify_claims import verify_claims

log = structlog.get_logger("alert_cycle")

CANDIDATE_LIMIT = 10
_TAVILY: object | None = None
_TAVILY_LOADED = False


def build_s2_adapter():
    """Semantic Scholar 引用信号（匿名可用；S2_API_KEY 可选）。
    由生产调用方构造注入；测试传 None 或 fixture 适配器（§5.2 离线）。"""
    import os

    from ..sources.base import RateLimitedTransport
    from ..sources.s2_signals import SemanticScholarAdapter

    key = os.environ.get("S2_API_KEY")
    headers = {"x-api-key": key} if key else None
    return SemanticScholarAdapter(RateLimitedTransport(min_interval=1.05, extra_headers=headers))


def _get_search_pool():
    """惰性单例：tavily → linkup → serpapi 有序后备池（§5.1C 配额韧性）。"""
    global _TAVILY, _TAVILY_LOADED
    if not _TAVILY_LOADED:
        _TAVILY_LOADED = True
        from ..sources.search_pool import build_search_pool_from_env

        _TAVILY = build_search_pool_from_env()
    return _TAVILY if _TAVILY is not None else None


@dataclass
class AlertCycleReport:
    considered: int = 0
    observed_signals: int = 0
    alerts_sent: int = 0
    gate_rejected: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    feishu: str = "not_attempted"

    def render_text(self) -> str:
        lines = [
            (
                f"alert cycle: considered={self.considered} signals={self.observed_signals} "
                f"sent={self.alerts_sent} rejected={len(self.gate_rejected)} feishu={self.feishu}"
            )
        ]
        for r in self.gate_rejected[:5]:
            lines.append(f"  rejected: {r}")
        for e in self.errors[:5]:
            lines.append(f"  error: {e}")
        return "\n".join(lines)


def _candidates(session: Session, window_start: datetime) -> list[tuple[Work, float]]:
    """窗口内、已过预筛、未被提醒过的工作（排除已报道留给门禁细节判断）。"""
    rows = (
        session.execute(
            select(Work, WorkTopic.score)
            .join(
                WorkTopic,
                (WorkTopic.work_id == Work.id) & (WorkTopic.assignment_source == "rule-prefilter"),
            )
            .where(Work.created_at >= window_start)
            .order_by(WorkTopic.score.desc())
            .limit(CANDIDATE_LIMIT * 2)
        )
        .unique()
        .all()
    )
    seen: dict[str, tuple[Work, float]] = {}
    for work, score in rows:
        seen.setdefault(str(work.id), (work, float(score)))
    return sorted(seen.values(), key=lambda kv: kv[1], reverse=True)[:CANDIDATE_LIMIT]


def _build_alert_digest(
    digest_id: str,
    now: datetime,
    work: Work,
    brief: dict,
    decision,
    community: CommunityScore,
    settings: Settings,
    span_ids: Collection[str] | None = None,
) -> dict:
    """§12.4 提醒结构：标题/一句话/触发原因/状态置信/关键点/链接。"""
    window_from = now - timedelta(hours=24)
    digest = {
        "digest_id": digest_id,
        "digest_type": "major_alert",
        "generated_at": now.isoformat(),
        "coverage_window": {"from": window_from.isoformat(), "to": now.isoformat()},
        "situation_summary": f"【{decision.title_word}】{brief['one_sentence']}",
        "topic_sections": [],
        "items": [
            {
                "paper_brief": brief,
                "tier": "featured",
                "reason_selected": f"触发：{decision.rationale_text}；社区证据：{', '.join(community.evidence_urls)}",
            }
        ],
        "rising_community_items": [
            {
                "source": "github",
                "observed_at": now.isoformat(),
                "evidence_url": community.evidence_urls[0] if community.evidence_urls else None,
                "note": f"community_score={community.score} method={community.method}",
            }
        ],
        "provenance": {**settings.provenance, "alert_gate": "major-alert-gate.v1"},
        "auto_generated_notice": (
            f"{decision.title_word}：由自动系统基于公开学术来源触发（{decision.rationale_text}）。"
            "预印本未经同行评审；发现错误请回复反馈。"
        ),
    }
    validate_content("digest", digest)
    quality_gate(
        digest, evidence_span_ids={str(work.id): span_ids} if span_ids is not None else None
    )
    assert decision.title_word not in ("突破", "颠覆")
    return digest


def run_alert_cycle(
    session_factory: sessionmaker[Session],
    settings: Settings | None = None,
    github_adapter: GithubSignalAdapter | None = None,
    s2_adapter=None,
    webhook_url: str | None = None,
    poster: Poster | None = None,
    run_id: str | None = None,
    now: datetime | None = None,
) -> AlertCycleReport:
    s = settings or load_settings()
    now = now or datetime.now(UTC)
    report = AlertCycleReport()
    if github_adapter is None:
        report.errors.append("github adapter not provided")
        return report

    selection = get_analyzer()  # 真实版本记入溯源（S3）
    with session_factory() as session:
        candidates = _candidates(session, now - timedelta(hours=48))
    report.considered = len(candidates)

    for work, relevance in candidates:
        work_id_str = str(work.id)
        try:
            # 1) GitHub 观测（诚实：无匹配 → 无信号）
            obs = github_adapter.observe_for_title(work.title, observed_at=now)
            if obs is not None:
                community = score_github(obs, now)
                payload = obs.to_community_payload(now)
                with session_factory() as session:
                    fresh = session.get(Work, work.id)
                    if fresh is not None:
                        session.add(
                            CommunityItem(
                                source=payload["source"],
                                external_id=payload["external_id"],
                                work_id=fresh.id,
                                observed_at=now,
                                window_hours=str(payload["window_hours"]),
                                raw_value=payload["raw_value"],
                                normalized_value=str(community.score),
                                evidence_url=payload["evidence_url"],
                                confidence=payload["confidence"],
                            )
                        )
                        session.commit()
                report.observed_signals += 1
            else:
                community = no_signal_score()

            # 1a2) Semantic Scholar 引用信号（§9.1 学术侧速度）
            citation_score = None
            if s2_adapter is not None and work.canonical_doi:
                try:
                    from ..ranking.community import score_citations

                    cite_obs = s2_adapter.observe_for_doi(work.canonical_doi)
                except Exception as exc:  # noqa: BLE001 - 信号源故障不阻塞
                    log.warning("alert.s2_failed", error=str(exc), run_id=run_id)
                    cite_obs = None
                if cite_obs is not None:
                    citation_score = score_citations(
                        cite_obs.citation_count,
                        cite_obs.influential_citation_count,
                        cite_obs.publication_date,
                        now,
                    )
                    cite_payload = cite_obs.to_community_payload(now)
                    with session_factory() as session:
                        fresh_c = session.get(Work, work.id)
                        if fresh_c is not None:
                            session.add(
                                CommunityItem(
                                    source=cite_payload["source"],
                                    external_id=cite_payload["external_id"],
                                    work_id=fresh_c.id,
                                    observed_at=now,
                                    window_hours=str(cite_payload["window_hours"]),
                                    raw_value=cite_payload["raw_value"],
                                    normalized_value=str(citation_score.score),
                                    evidence_url=cite_payload["evidence_url"],
                                    confidence=cite_payload["confidence"],
                                )
                            )
                            session.commit()
                    report.observed_signals += 1

            # 1b) Tavily 网页信号（env 门控；双源印证 §9.3）
            tavily_confirmed = False
            search_pool = _get_search_pool()
            if search_pool is not None and obs is not None:
                try:
                    tavily_payloads = search_pool.observe_for_title(work.title, observed_at=now)
                except Exception as exc:  # noqa: BLE001 - 增强源故障不阻塞主流程
                    log.warning("alert.tavily_failed", error=str(exc), run_id=run_id)
                    tavily_payloads = []
                if tavily_payloads:
                    tavily_confirmed = True
                    with session_factory() as session:
                        fresh_t = session.get(Work, work.id)
                        if fresh_t is not None:
                            for tp in tavily_payloads:
                                session.add(
                                    CommunityItem(
                                        source=tp["source"],
                                        external_id=tp["external_id"],
                                        title=tp["title"],
                                        work_id=fresh_t.id,
                                        observed_at=now,
                                        window_hours=str(tp["window_hours"]),
                                        raw_value=tp["raw_value"],
                                        normalized_value=None,
                                        evidence_url=tp["evidence_url"],
                                        confidence=tp["confidence"],
                                    )
                                )
                            session.commit()
                    report.observed_signals += len(tavily_payloads)
            # 多源合并（§9.3）：最强源 + ≥2 源印证加分
            from ..ranking.community import combine_signals

            observed_sources = (
                (1 if obs is not None else 0)
                + (1 if citation_score is not None else 0)
                + (1 if tavily_confirmed else 0)
            )
            community = combine_signals(
                community if obs is not None else None,
                citation_score,
                confirmed=observed_sources >= 2,
            )
            if community.score == 0.0 and citation_score is None:
                community = no_signal_score()

            # 2) 分析 + 门禁（需要 session 查重）
            with session_factory() as session:
                fresh = session.get(Work, work.id)
                if fresh is None:
                    continue
                spans = (
                    session.execute(select(EvidenceSpan).where(EvidenceSpan.work_id == fresh.id))
                    .scalars()
                    .all()
                )
                topics = (
                    session.execute(
                        select(WorkTopic.topic_id).where(
                            WorkTopic.work_id == fresh.id,
                            WorkTopic.assignment_source == "rule-prefilter",
                        )
                    )
                    .scalars()
                    .all()
                )
                meta = WorkMeta(
                    work_id=str(fresh.id),
                    title=fresh.title,
                    abstract=fresh.abstract,
                    peer_review_status=fresh.peer_review_status,
                    canonical_doi=fresh.canonical_doi,
                    topics=list(topics),
                )
                # 分析器以 meta.abstract 兜底（无 Abstract span 行时），摘要本身是
                # 来源记录的真实材料——进入核验/门禁的授权证据集（与 daily 一致）。
                span_refs = [SpanRef(str(sp.id), sp.section, sp.content) for sp in spans]
                abstract = (fresh.abstract or "").strip()
                if abstract and not any((s.section or "").lower() == "abstract" for s in span_refs):
                    span_refs.append(SpanRef("abstract-synthetic", "Abstract", abstract))
                try:
                    brief = selection.analyze(meta, span_refs)
                except AnalysisError as exc:
                    report.gate_rejected.append(f"{work_id_str}: {exc}")
                    continue

                # verify_claims 独立 DAG 步骤（§14.2；审查 P1-3：alert 链原先零核验）
                span_ids = {s.span_id for s in span_refs}
                verdict = verify_claims(
                    {work_id_str: brief}, {work_id_str: {s.span_id: s.content for s in span_refs}}
                )[0]
                if not verdict.ok:
                    report.gate_rejected.append(
                        f"{work_id_str}: numeric claim unverifiable: "
                        + "; ".join(
                            f"{v.number!r} in {v.evidence_ref}" for v in verdict.violations[:3]
                        )
                    )
                    continue

                from ..verification.alert_gate import major_alert_gate

                decision = major_alert_gate(
                    session,
                    fresh,
                    brief=brief,
                    relevance_score=relevance,
                    community_score=community.score,
                    community_band=community.band,
                    now=now,
                )
                if not decision.passed:
                    report.gate_rejected.append(f"{work_id_str}: {decision.rationale_text}")
                    continue

                # 3) 构建 + 发布（HTML 先行，§15.2）
                digest_id = str(uuid.uuid4())
                digest_payload = _build_alert_digest(
                    digest_id, now, fresh, brief, decision, community, s, span_ids=span_ids
                )
                digest_row = Digest(
                    id=uuid.UUID(digest_id),
                    digest_type="major_alert",
                    status="published",
                    coverage_from=now - timedelta(hours=24),
                    coverage_to=now,
                    payload=digest_payload,
                    template_version=s.provenance["template_version"],
                    prompt_versions={
                        **s.provenance["prompt_versions"],
                        "analyzer": selection.prompt_version,
                    },
                    model_versions={
                        **s.provenance["model_versions"],
                        "analysis": selection.model_version,
                    },
                    run_id=uuid.UUID(run_id) if run_id else None,
                )
                session.add(digest_row)
                session.add(
                    DigestItem(
                        digest_id=digest_row.id,
                        work_id=fresh.id,
                        tier="featured",
                        reason_selected=decision.rationale_text,
                        paper_brief=brief,
                    )
                )
                session.commit()

            renderer = HtmlRenderer(s)
            short = work_id_str[:8]
            html_path = s.output_dir / "site" / f"alert-{now.date().isoformat()}-{short}.html"
            renderer.write_daily(digest_payload, html_path)
            published_url = (
                f"{s.public_base_url.rstrip('/')}/alert-{now.date().isoformat()}-{short}.html"
                if s.public_base_url
                else None
            )

            # 4) 飞书提醒（每 work 独立幂等键；S5 三段式 intent→send→commit）
            if webhook_url:
                key = f"alert+{short}+{now.date().isoformat()}+feishu+{webhook_fingerprint(webhook_url)}+{s.provenance['template_version']}"
                # intent：发送前先提交 sending 意图行
                with session_factory() as session:
                    existing = session.execute(
                        select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == key)
                    ).scalar_one_or_none()
                    if existing is not None and existing.status == "sent":
                        report.gate_rejected.append(f"{work_id_str}: 已提醒（幂等键命中）")
                        continue
                    if existing is not None and existing.status == "sending":
                        # 崩溃残留：发送结果未知。绝不自动重发（§13.1 无重复
                        # 发送），永久保留 sending 供人工裁决（§13.2 待补发）。
                        existing.error = (
                            "send outcome unknown after crash (intent committed, no outcome) "
                            "— manual resend required"
                        )
                        report.gate_rejected.append(
                            f"{work_id_str}: 发送结果未知（崩溃残留）——不自动重发，待人工补发"
                        )
                        session.commit()
                        continue
                    if existing is None:
                        session.add(
                            DeliveryAttempt(
                                digest_id=uuid.UUID(digest_id),
                                channel="feishu",
                                destination=webhook_fingerprint(webhook_url),
                                idempotency_key=key,
                                status="sending",
                                published_url=published_url or str(html_path),
                                attempted_at=now,
                            )
                        )
                    else:
                        existing.status = "sending"
                        existing.retry_count = (existing.retry_count or 0) + 1
                    session.commit()
                # send：事务外发送（崩溃时 DB 已有 sending 意图行，重跑不重发）
                fr = FeishuChannel(webhook_url, poster=poster).send_daily_alert(
                    digest_payload, published_url
                )
                report.feishu = "sent" if fr.ok else "failed"
                if fr.ok:
                    report.alerts_sent += 1
                # commit：回写结果
                with session_factory() as session:
                    row = session.execute(
                        select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == key)
                    ).scalar_one()
                    row.status = "sent" if fr.ok else "failed"
                    row.provider_response_id = fr.provider_response_id
                    row.error = fr.error
                    session.commit()
                log.info(
                    "alert.sent",
                    work_id=work_id_str,
                    title_word=decision.title_word,
                    ok=fr.ok,
                    run_id=run_id,
                )
            else:
                report.alerts_sent += 1  # HTML 已发布即计数；飞书未配置记录在案
                log.info("alert.html_only", work_id=work_id_str, html=str(html_path), run_id=run_id)
        except Exception as exc:  # noqa: BLE001 - 单篇失败不阻塞其他候选
            report.errors.append(f"{work_id_str}: {exc}"[:300])
            log.error("alert.item_failed", work_id=work_id_str, error=str(exc), run_id=run_id)

    log.info(
        "alert_cycle.done",
        considered=report.considered,
        signals=report.observed_signals,
        sent=report.alerts_sent,
        run_id=run_id,
    )
    return report
