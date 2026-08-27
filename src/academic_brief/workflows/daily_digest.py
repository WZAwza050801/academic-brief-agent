"""每日快报工作流（Epic G2/G3/G4/G6，设计文档 §14.2、§21 Phase 4）。

select_last_window → exclude_already_reported → analyze（单篇失败不阻塞）
→ verify_claims → assemble → quality_gate → publish_html → 飞书三段式发送
（intent→send→commit，S5：发送前提交 sending 意图行，send 后回写结果；
崩溃残留的 sending 行 = 结果未知，绝不自动重发——§13.1 无重复发送硬门禁，
标记 degraded 待人工补发 §13.2）。

幂等（§13.1 无重复发送 / §17.3 幂等键重试）：
  渠道键 = daily+{date}+{channel}+{destination}+{template_version}（含日期，
  跨日自然轮换）；当日已 sent 的渠道直接跳过，重跑零重复。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..agents.factory import get_analyzer
from ..agents.rule_analyzer import AnalysisError, SpanRef, WorkMeta
from ..config import Settings, load_settings
from ..delivery.feishu import FeishuChannel, Poster, webhook_fingerprint
from ..models import DeliveryAttempt, Digest, DigestItem, EvidenceSpan, Work, WorkTopic
from ..rendering.html import HtmlRenderer
from ..schemas.validation import validate_content
from ..verification.quality_gate import quality_gate
from ..verification.verify_claims import verify_claims

log = structlog.get_logger("daily_digest")

FEATURED_MAX = 3
WINDOW_HOURS = 24


@dataclass
class DailyDigestResult:
    date_key: str
    digest_id: str | None = None
    items: int = 0
    html_path: str | None = None
    published_url: str | None = None
    feishu: str = "not_attempted"  # sent | failed | skipped | not_attempted
    dropped_works: list[str] = field(default_factory=list)
    skipped_rerun: bool = False


def _channel_keys(date_key: str, template_version: str, feishu_dest: str | None, html_dest: str):
    return {
        "html": f"daily+{date_key}+html+{html_dest}+{template_version}",
        "feishu": f"daily+{date_key}+feishu+{feishu_dest or 'unconfigured'}+{template_version}",
    }


def _upsert_attempt(session: Session, key: str, **fields) -> None:
    """按幂等键 upsert：已有行就地更新（重试/重跑），否则插入。"""
    row = session.execute(
        select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == key)
    ).scalar_one_or_none()
    if row is None:
        session.add(DeliveryAttempt(idempotency_key=key, **fields))
    else:
        for k, v in fields.items():
            setattr(row, k, v)


def _load_meta(session: Session, work: Work) -> tuple[WorkMeta, list[SpanRef], float]:
    topics = session.execute(
        select(WorkTopic.topic_id, WorkTopic.score).where(
            WorkTopic.work_id == work.id, WorkTopic.assignment_source == "rule-prefilter"
        )
    ).all()
    topic_ids = [t for t, _ in topics]
    top_score = max((float(s) for _, s in topics), default=0.0)
    spans = (
        session.execute(select(EvidenceSpan).where(EvidenceSpan.work_id == work.id)).scalars().all()
    )
    meta = WorkMeta(
        work_id=str(work.id),
        title=work.title,
        abstract=work.abstract,
        peer_review_status=work.peer_review_status,
        canonical_doi=work.canonical_doi,
        topics=topic_ids,
    )
    span_refs = [SpanRef(str(s.id), s.section, s.content) for s in spans]
    # 分析器以 meta.abstract 兜底生成 one_sentence 等字段（无 Abstract span 行时），
    # 摘要本身是来源记录的真实材料——必须进入核验/门禁的授权证据集，
    # 否则 verify_claims 会把摘要里的数字误判为不可核验（S4 实证）。
    abstract = (work.abstract or "").strip()
    has_abstract_span = any((s.section or "").lower() == "abstract" for s in span_refs)
    if abstract and not has_abstract_span:
        span_refs.append(SpanRef("abstract-synthetic", "Abstract", abstract))
    return meta, span_refs, top_score


def _select_candidates(session: Session, window_start: datetime, limit: int = 10):
    """窗口内、已过预筛、未进过日报的 work，按预筛分排序。"""
    reported = (
        select(DigestItem.work_id)
        .join(Digest, Digest.id == DigestItem.digest_id)
        .where(Digest.digest_type == "daily")
        .scalar_subquery()
    )
    rows = (
        session.execute(
            select(Work, WorkTopic.score)
            .join(
                WorkTopic,
                (WorkTopic.work_id == Work.id) & (WorkTopic.assignment_source == "rule-prefilter"),
            )
            .where(Work.created_at >= window_start, Work.id.not_in(reported))
            .order_by(WorkTopic.score.desc())
            .limit(limit * 2)
        )
        .unique()
        .all()
    )
    seen: dict[str, tuple[Work, float]] = {}
    for work, score in rows:
        seen.setdefault(str(work.id), (work, float(score)))
    return sorted(seen.values(), key=lambda kv: kv[1], reverse=True)[:limit]


def _assemble(
    digest_id: str, now: datetime, briefs: list[tuple[dict, str, float]], settings: Settings
) -> dict:
    """briefs: (brief, topic_id, score) → digest 对象（先过契约）。"""
    window_from = now - timedelta(hours=WINDOW_HOURS)
    featured_ids = {
        b["paper_id"]
        for b, _t, _s in sorted(briefs, key=lambda x: x[2], reverse=True)[:FEATURED_MAX]
    }
    items = []
    sections: dict[str, list[dict]] = {}
    for brief, topic_id, score in briefs:
        tier = "featured" if brief["paper_id"] in featured_ids else "topic"
        items.append(
            {
                "paper_brief": brief,
                "tier": tier,
                "reason_selected": f"预筛分 {score:g}（命中专题 {topic_id}）",
            }
        )
        sections.setdefault(topic_id, []).append(
            {"paper_brief": brief, "tier": tier, "reason_selected": f"预筛分 {score:g}"}
        )

    digest = {
        "digest_id": digest_id,
        "digest_type": "daily",
        "generated_at": now.isoformat(),
        "coverage_window": {"from": window_from.isoformat(), "to": now.isoformat()},
        "situation_summary": f"窗口内 {len(briefs)} 篇通过预筛；重点 {min(len(featured_ids), FEATURED_MAX)} 篇。",
        "topic_sections": [
            {"topic_id": t, "title": t, "entries": entries, "trend_note": None}
            for t, entries in sorted(sections.items())
        ],
        "items": items,
        "rising_community_items": [],
        "provenance": settings.provenance,
        "auto_generated_notice": (
            "本快报由自动系统基于公开学术来源生成，可能存在遗漏；预印本内容未经同行评审。"
            "发现错误请回复反馈。"
        ),
    }
    validate_content("digest", digest)
    return digest


def run_daily_digest(
    session_factory: sessionmaker[Session],
    settings: Settings | None = None,
    webhook_url: str | None = None,
    poster: Poster | None = None,
    run_id: str | None = None,
    now: datetime | None = None,
) -> DailyDigestResult:
    s = settings or load_settings()
    now = now or datetime.now(UTC)
    date_key = now.date().isoformat()
    html_dest = str(s.output_dir / "site")
    keys = _channel_keys(
        date_key,
        s.provenance["template_version"],
        webhook_fingerprint(webhook_url) if webhook_url else None,
        html_dest,
    )

    # 幂等语义：当日 HTML 已发布（html=sent）→ 日报封闭。
    # 重跑只允许一件事：重试此前失败/未配置的飞书发送（§17.3）。
    # 晚到条目不产生当日第二期，等次日窗口（§13.2 排除已报道自然衔接）。
    with session_factory() as session:
        html_attempt = session.execute(
            select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == keys["html"])
        ).scalar_one_or_none()
        feishu_attempt = session.execute(
            select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == keys["feishu"])
        ).scalar_one_or_none()

    if html_attempt is not None and html_attempt.status == "sent":
        result = DailyDigestResult(
            date_key=date_key,
            digest_id=str(html_attempt.digest_id),
            html_path=html_attempt.published_url,
            published_url=html_attempt.published_url if s.public_base_url else None,
        )
        # S5 崩溃残留：sending = 意图已提交但结果未知。绝不自动重发
        # （§13.1 无重复发送硬门禁），标记 degraded 待人工补发（§13.2）。
        if feishu_attempt is not None and feishu_attempt.status == "sending":
            with session_factory() as session:
                row = session.execute(
                    select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == keys["feishu"])
                ).scalar_one()
                row.error = (
                    "send outcome unknown after crash (intent committed, no outcome) "
                    "— manual resend required"
                )
                digest_residue = session.get(Digest, row.digest_id)
                if digest_residue is not None:
                    digest_residue.status = "degraded"
                session.commit()
            result.feishu = "skipped"
            result.skipped_rerun = True
            log.error("daily_digest.feishu_crash_residue", date=date_key, run_id=run_id)
            return result
        if (feishu_attempt is not None and feishu_attempt.status == "sent") or not webhook_url:
            result.feishu = (
                "sent" if (feishu_attempt and feishu_attempt.status == "sent") else "skipped"
            )
            result.skipped_rerun = True
            log.info("daily_digest.rerun_skip", date=date_key, run_id=run_id)
            return result
        # 飞书此前失败/未配置 → 用已发布 digest 补发（S5 三段式 intent→send→commit）
        with session_factory() as session:
            digest_row = session.get(Digest, html_attempt.digest_id)
        if digest_row is None:  # pragma: no cover
            result.skipped_rerun = True
            return result
        # intent：先提交 sending 意图行
        with session_factory() as session:
            _upsert_attempt(
                session,
                keys["feishu"],
                digest_id=digest_row.id,
                channel="feishu",
                destination=webhook_fingerprint(webhook_url),
                status="sending",
                attempted_at=now,
            )
            row = session.execute(
                select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == keys["feishu"])
            ).scalar_one()
            row.retry_count = (row.retry_count or 0) + 1
            session.commit()
        # send：事务外发送（崩溃时 DB 已有 sending 意图行，重跑不重发）
        retry = FeishuChannel(webhook_url, poster=poster).send_daily(
            digest_row.payload, result.published_url
        )
        result.feishu = "sent" if retry.ok else "failed"
        # commit：回写结果
        with session_factory() as session:
            _upsert_attempt(
                session,
                keys["feishu"],
                digest_id=digest_row.id,
                channel="feishu",
                destination=webhook_fingerprint(webhook_url),
                status="sent" if retry.ok else "failed",
                provider_response_id=retry.provider_response_id,
                error=retry.error,
                attempted_at=now,
            )
            if not retry.ok:
                d = session.get(Digest, digest_row.id)
                if d is not None:
                    d.status = "degraded"  # §13.2：记录待补发
            session.commit()
        log.info("daily_digest.feishu_retry", date=date_key, ok=retry.ok, run_id=run_id)
        return result

    result = DailyDigestResult(date_key=date_key)
    html_status = html_attempt.status if html_attempt else None
    feishu_status = feishu_attempt.status if feishu_attempt else None

    # 1) 选择 + 排除已报道
    window_start = now - timedelta(hours=WINDOW_HOURS)
    with session_factory() as session:
        candidates = _select_candidates(session, window_start)
    if not candidates:
        log.info("daily_digest.no_candidates", date=date_key, run_id=run_id)
        return result

    # 2) 逐篇分析：单篇失败移除，不阻塞整期（§13.2）
    # 分析器整期只构造一次（P3-24），真实版本记入溯源（S3：不恒写 rule-analyzer.v1）
    selection = get_analyzer()
    log.info(
        "daily_digest.analyzer", model=selection.model_version, prompt=selection.prompt_version
    )
    briefs: list[tuple[dict, str, float]] = []
    spans_by_work: dict[str, dict[str, str]] = {}
    with session_factory() as session:
        for work, score in candidates:
            try:
                meta, spans, _ = _load_meta(session, work)
                brief = selection.analyze(meta, spans)
            except AnalysisError as exc:
                result.dropped_works.append(str(work.id))
                log.warning(
                    "daily_digest.item_dropped", work_id=str(work.id), error=str(exc), run_id=run_id
                )
                continue
            spans_by_work[meta.work_id] = {s.span_id: s.content for s in spans}
            briefs.append((brief, (meta.topics or ["uncategorized"])[0], score))
    if not briefs:
        log.info("daily_digest.no_analyzable_items", date=date_key, run_id=run_id)
        return result

    # 2b) verify_claims 独立 DAG 步骤（§14.2；审查 P1-3）：rule 路径空真也执行
    verdicts = verify_claims({b["paper_id"]: b for b, _t, _s in briefs}, spans_by_work)
    rejected = {v.work_id for v in verdicts if not v.ok}
    for v in verdicts:
        if not v.ok:
            result.dropped_works.append(v.work_id)
            log.warning(
                "daily_digest.claim_violation",
                work_id=v.work_id,
                violations=[f"{x.number!r} in {x.evidence_ref}" for x in v.violations[:3]],
                run_id=run_id,
            )
    briefs = [entry for entry in briefs if entry[0]["paper_id"] not in rejected]
    if not briefs:
        log.info("daily_digest.no_verifiable_items", date=date_key, run_id=run_id)
        return result

    # 3) 组装 + 门禁（evidence 引用按授权 span 集核验，§13.1）
    digest_id = str(uuid.uuid4())
    digest_payload = _assemble(digest_id, now, briefs, s)
    quality_gate(digest_payload, evidence_span_ids=spans_by_work)
    result.digest_id = digest_id
    result.items = len(briefs)

    # 4) HTML 发布（先发布后发消息，§15.2）
    renderer = HtmlRenderer(s)
    html_path = s.output_dir / "site" / f"daily-{date_key}.html"
    renderer.write_daily(digest_payload, html_path)
    result.html_path = str(html_path)
    if s.public_base_url:
        result.published_url = f"{s.public_base_url.rstrip('/')}/daily-{date_key}.html"

    # 5) 持久化 + 审计：意图先行（S5 三段式 intent→send→commit）
    with session_factory() as session:
        digest_row = Digest(
            id=uuid.UUID(digest_id),
            digest_type="daily",
            status="published",
            coverage_from=now - timedelta(hours=WINDOW_HOURS),
            coverage_to=now,
            payload=digest_payload,
            template_version=s.provenance["template_version"],
            prompt_versions={
                **s.provenance["prompt_versions"],
                "analyzer": selection.prompt_version,
            },
            model_versions={**s.provenance["model_versions"], "analysis": selection.model_version},
            run_id=uuid.UUID(run_id) if run_id else None,
        )
        session.add(digest_row)
        for brief, _t, score in briefs:
            tier = (
                "featured"
                if brief["paper_id"]
                in {
                    b["paper_id"]
                    for b, _tt, _ss in sorted(briefs, key=lambda x: x[2], reverse=True)[
                        :FEATURED_MAX
                    ]
                }
                else "topic"
            )
            session.add(
                DigestItem(
                    digest_id=digest_row.id,
                    work_id=uuid.UUID(brief["paper_id"]),
                    tier=tier,
                    reason_selected=f"预筛分 {score:g}",
                    paper_brief=brief,
                )
            )

        # html 渠道审计（重跑场景就地更新，幂等键唯一索引保护）
        if html_status != "sent":
            _upsert_attempt(
                session,
                keys["html"],
                digest_id=digest_row.id,
                channel="html",
                destination=html_dest,
                status="sent",
                published_url=result.published_url or str(html_path),
                attempted_at=now,
            )

        # 6) 飞书意图：先提交 sending（发送前落库），崩溃后可辨识、不重发
        # （feishu=sending 而 html 未 sent 的事务上不可达——html 与飞书意图
        # 同事务提交；防御性排除以防手工改库引入重发窗口）
        if feishu_status not in ("sent", "sending"):
            if webhook_url:
                _upsert_attempt(
                    session,
                    keys["feishu"],
                    digest_id=digest_row.id,
                    channel="feishu",
                    destination=webhook_fingerprint(webhook_url),
                    status="sending",
                    attempted_at=now,
                )
            else:
                result.feishu = "skipped"
                _upsert_attempt(
                    session,
                    keys["feishu"],
                    digest_id=digest_row.id,
                    channel="feishu",
                    destination="unconfigured",
                    status="skipped",
                    error="webhook not configured",
                    attempted_at=now,
                )
        else:
            result.feishu = "sent"
        session.commit()

    # 7) 发送（事务外；S5：send 成功后崩溃 → DB 停留在 sending，重跑不重发）
    feishu_result = None
    feishu_dest: str | None = None
    if feishu_status not in ("sent", "sending") and webhook_url:
        feishu_dest = webhook_fingerprint(webhook_url)
        channel = FeishuChannel(webhook_url, poster=poster)
        feishu_result = channel.send_daily(digest_payload, result.published_url)
        result.feishu = "sent" if feishu_result.ok else "failed"

    # 8) 回写结果
    if feishu_result is not None:
        with session_factory() as session:
            _upsert_attempt(
                session,
                keys["feishu"],
                digest_id=uuid.UUID(digest_id),
                channel="feishu",
                destination=feishu_dest,
                status="sent" if feishu_result.ok else "failed",
                provider_response_id=feishu_result.provider_response_id,
                error=feishu_result.error,
                attempted_at=now,
            )
            if not feishu_result.ok:
                d = session.get(Digest, uuid.UUID(digest_id))
                if d is not None:
                    d.status = "degraded"  # §13.2：记录待补发
            session.commit()

    log.info(
        "daily_digest.done",
        date=date_key,
        items=result.items,
        feishu=result.feishu,
        dropped=len(result.dropped_works),
        run_id=run_id,
    )
    return result
