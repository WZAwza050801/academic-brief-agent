"""周报工作流（Phase 6，设计文档 §14.3、§12.3、§13.2）。

collect_weekly_passed_items → cluster_topics（按专题分组）→
identify_trends（共现趋势，多篇证据硬门槛）→ assemble → gate →
publish_html → export_pdf（Chrome headless，失败不发布损坏文件）→
send_email → 审计。

降级（§13.2）：趋势检测失败或零趋势 → 发布"结构化论文索引版"，
digest.status=degraded 并显式标注；不做低质量内容凑数。

幂等：weekly+{iso_week}+{channel}+{dest}+{template}；本周已发布即封闭。
"""

from __future__ import annotations

import subprocess
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..agents.factory import get_analyzer
from ..agents.rule_analyzer import AnalysisError, SpanRef, WorkMeta
from ..config import Settings, load_settings
from ..delivery.email import EmailChannel
from ..models import (
    CommunityItem,
    DeliveryAttempt,
    Digest,
    DigestItem,
    EvidenceSpan,
    Work,
    WorkTopic,
)
from ..ranking.prefilter import load_packs
from ..ranking.trends import PaperLite, Trend, detect_trends, executive_summary
from ..rendering.html import HtmlRenderer
from ..schemas.validation import validate_content
from ..verification.quality_gate import quality_gate

log = structlog.get_logger("weekly")

WEEK_DAYS = 7
FEATURED_MAX = 5
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


@dataclass
class WeeklyResult:
    iso_week: str  # 2026-W35
    digest_id: str | None = None
    papers: int = 0
    trends: int = 0
    html_path: str | None = None
    pdf_path: str | None = None
    published_url: str | None = None
    email: str = "not_attempted"
    degraded: bool = False
    skipped_rerun: bool = False
    errors: list[str] = field(default_factory=list)

    def render_text(self) -> str:
        parts = [
            (
                f"weekly[{self.iso_week}]: papers={self.papers} trends={self.trends} "
                f"email={self.email} html={self.html_path} pdf={self.pdf_path or '-'}"
            )
        ]
        if self.degraded:
            parts.append("（降级：索引版，趋势综合未成）")
        if self.skipped_rerun:
            parts.append("（本周已发布：幂等跳过）")
        return " ".join(parts) + ("".join(f" ERROR:{e}" for e in self.errors))


def _iso_week(now: datetime) -> str:
    y, w, _ = now.isocalendar()
    return f"{y}-W{w:02d}"


def _channel_keys(iso_week: str, template: str, email_dest: str | None):
    return {
        "html": f"weekly+{iso_week}+html+site+{template}",
        "pdf": f"weekly+{iso_week}+pdf+site+{template}",
        "email": f"weekly+{iso_week}+email+{email_dest or 'unconfigured'}+{template}",
    }


def _collect(session: Session, window_start: datetime) -> list[tuple[Work, float, list[str]]]:
    """本周论文：已过预筛，按分排序；返回 (work, 最高预筛分, 专题列表)。"""
    rows = (
        session.execute(
            select(Work, WorkTopic.topic_id, WorkTopic.score)
            .join(
                WorkTopic,
                (WorkTopic.work_id == Work.id) & (WorkTopic.assignment_source == "rule-prefilter"),
            )
            .where(Work.created_at >= window_start)
        )
        .unique()
        .all()
    )
    by_work: dict[str, tuple[Work, float, set[str]]] = {}
    for work, topic, score in rows:
        entry = by_work.setdefault(str(work.id), (work, 0.0, set()))
        merged = (entry[0], max(entry[1], float(score)), entry[2] | {topic})
        by_work[str(work.id)] = merged
    return sorted(
        [(w, s, sorted(t)) for w, s, t in by_work.values()], key=lambda kv: kv[1], reverse=True
    )


def _analyze_all(
    session_factory: sessionmaker[Session], works: list[Work], analyze
) -> dict[str, dict]:
    """逐篇分析（失败跳过，§13.2）。analyze 由调用方经 get_analyzer() 一次性构造。"""
    briefs: dict[str, dict] = {}
    with session_factory() as session:
        for work in works:
            spans = (
                session.execute(select(EvidenceSpan).where(EvidenceSpan.work_id == work.id))
                .scalars()
                .all()
            )
            topics = (
                session.execute(
                    select(WorkTopic.topic_id).where(
                        WorkTopic.work_id == work.id,
                        WorkTopic.assignment_source == "rule-prefilter",
                    )
                )
                .scalars()
                .all()
            )
            meta = WorkMeta(
                work_id=str(work.id),
                title=work.title,
                abstract=work.abstract,
                peer_review_status=work.peer_review_status,
                canonical_doi=work.canonical_doi,
                topics=list(topics),
            )
            try:
                briefs[str(work.id)] = analyze(
                    meta, [SpanRef(str(s.id), s.section, s.content) for s in spans]
                )
            except AnalysisError:
                continue
    return briefs


def _export_pdf(html_path: Path, pdf_path: Path) -> tuple[bool, str | None]:
    """Chrome headless 打印 PDF。校验产物是有效 PDF（§21：排版失败不发布损坏文件）。"""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        proc = subprocess.run(
            [
                CHROME,
                "--headless",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                html_path.resolve().as_uri(),
            ],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    if proc.returncode != 0:
        return False, f"chrome exit {proc.returncode}: {proc.stderr[:200]}"
    if not pdf_path.exists() or pdf_path.stat().st_size < 1000:
        return False, "pdf missing or too small"
    if not pdf_path.read_bytes()[:5].startswith(b"%PDF"):
        return False, "not a valid PDF"
    return True, None


def _build_payload(
    digest_id: str,
    now: datetime,
    papers: list[tuple[Work, float, list[str]]],
    briefs: dict[str, dict],
    trends_by_topic: dict[str, list[Trend]],
    community_rows: Sequence[CommunityItem],
    settings: Settings,
    degraded: bool,
) -> dict:
    featured_ids = {str(w.id) for w, _s, _t in papers[:FEATURED_MAX]}
    items = []
    sections: dict[str, list[dict]] = {}
    for work, score, topics in papers:
        brief = briefs.get(str(work.id))
        if brief is None:
            continue
        tier = "featured" if str(work.id) in featured_ids else "topic"
        items.append({"paper_brief": brief, "tier": tier, "reason_selected": f"预筛分 {score:g}"})
        for topic in topics:
            sections.setdefault(topic, []).append(
                {"paper_brief": brief, "tier": tier, "reason_selected": f"预筛分 {score:g}"}
            )

    trend_total = sum(len(t) for t in trends_by_topic.values())
    summary = executive_summary(
        total=len(items),
        by_topic={t: len(e) for t, e in sections.items()},
        featured=min(len(featured_ids), FEATURED_MAX),
        trend_count=trend_total,
        community_count=len(community_rows),
    )
    if degraded:
        summary += "（综合未成：本期为结构化论文索引版，§13.2 降级）"

    community = [
        {
            "source": c.source,
            "observed_at": c.observed_at.isoformat(),
            "evidence_url": c.evidence_url,
            "note": f"score={c.normalized_value} window={c.window_hours}h conf={c.confidence}",
        }
        for c in community_rows[:10]
    ]

    digest = {
        "digest_id": digest_id,
        "digest_type": "weekly",
        "generated_at": now.isoformat(),
        "coverage_window": {
            "from": (now - timedelta(days=WEEK_DAYS)).isoformat(),
            "to": now.isoformat(),
        },
        "situation_summary": summary,
        "topic_sections": [
            {
                "topic_id": t,
                "title": t,
                "entries": entries,
                "trend_note": "；".join(tr.render_note() for tr in trends_by_topic.get(t, []))
                or None,
            }
            for t, entries in sorted(sections.items())
        ],
        "items": items,
        "rising_community_items": community,
        "provenance": {**settings.provenance, "trends": "co-occurrence.v1"},
        "auto_generated_notice": (
            "本周报由自动系统基于公开学术来源生成，可能存在遗漏；预印本内容未经同行评审；"
            "趋势为词表共现的确定性检测结果（语义综合待 Agent 升级）。发现错误请回复反馈。"
        ),
    }
    validate_content("digest", digest)
    quality_gate(digest)
    return digest


def run_weekly(
    session_factory: sessionmaker[Session],
    settings: Settings | None = None,
    email_smtp_url: str | None = None,
    email_sender: str | None = None,
    email_recipient: str | None = None,
    email_send_func=None,
    run_id: str | None = None,
    now: datetime | None = None,
) -> WeeklyResult:
    s = settings or load_settings()
    now = now or datetime.now(UTC)
    iso_week = _iso_week(now)
    template = s.provenance["template_version"]
    keys = _channel_keys(iso_week, template, email_recipient)
    result = WeeklyResult(iso_week=iso_week)

    # 幂等：本周 html 已发布 → 封闭（邮件失败可补发，同日报语义）
    with session_factory() as session:
        html_attempt = session.execute(
            select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == keys["html"])
        ).scalar_one_or_none()
        email_attempt = session.execute(
            select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == keys["email"])
        ).scalar_one_or_none()
    if html_attempt is not None and html_attempt.status == "sent":
        result.digest_id = str(html_attempt.digest_id)
        result.html_path = html_attempt.published_url
        result.skipped_rerun = True
        if email_attempt is not None and email_attempt.status == "sent":
            result.email = "sent"
            return result
        if not (email_smtp_url and email_recipient):
            result.email = "skipped"
            return result
        # 补发邮件（§17.3）
        with session_factory() as session:
            digest_row = session.get(Digest, html_attempt.digest_id)
        if digest_row is None:  # pragma: no cover
            return result
        channel = EmailChannel(
            email_smtp_url,
            email_sender or "brief@localhost",
            email_recipient,
            send_func=email_send_func,
        )
        er = channel.send_weekly(digest_row.payload, result.published_url)
        result.email = "sent" if er.ok else "failed"
        with session_factory() as session:
            row = session.execute(
                select(DeliveryAttempt).where(DeliveryAttempt.idempotency_key == keys["email"])
            ).scalar_one_or_none()
            if row is None:
                session.add(
                    DeliveryAttempt(
                        digest_id=digest_row.id,
                        channel="email",
                        destination=email_recipient,
                        idempotency_key=keys["email"],
                        status="sent" if er.ok else "failed",
                        error=er.error,
                        attempted_at=now,
                    )
                )
            else:
                row.status = "sent" if er.ok else "failed"
                row.error = er.error
                row.retry_count = (row.retry_count or 0) + 1
            session.commit()
        return result

    # 1) 收集本周论文
    window_start = now - timedelta(days=WEEK_DAYS)
    with session_factory() as session:
        papers = _collect(session, window_start)
        community_rows = (
            session.execute(
                select(CommunityItem)
                .where(CommunityItem.observed_at >= window_start)
                .order_by(CommunityItem.normalized_value.desc())
            )
            .scalars()
            .all()
        )
    if not papers:
        log.info("weekly.no_papers", week=iso_week)
        return result
    result.papers = len(papers)

    selection = get_analyzer()  # 真实版本记入溯源（S3）
    briefs = _analyze_all(session_factory, [w for w, _s, _t in papers], selection.analyze)

    # 2) 趋势检测（失败/零趋势 → 降级索引版 §13.2）
    degraded = False
    trends_by_topic: dict[str, list[Trend]] = {}
    try:
        packs = {p.id: p for p in load_packs()}
        for topic_id in {t for _w, _s, ts in papers for t in ts}:
            pack = packs.get(topic_id)
            if pack is None:
                continue
            topic_papers = [
                PaperLite(
                    work_id=str(w.id),
                    title=w.title,
                    method=briefs.get(str(w.id), {}).get("method", "") or "",
                    abstract=w.abstract,
                )
                for w, _s, ts in papers
                if topic_id in ts
            ]
            trends_by_topic[topic_id] = detect_trends(pack, topic_papers)
    except Exception as exc:  # noqa: BLE001 - 综合失败 → 降级
        result.errors.append(f"trends: {exc}")
        degraded = True
    if not any(trends_by_topic.values()):
        degraded = True
    result.trends = sum(len(t) for t in trends_by_topic.values())
    result.degraded = degraded

    # 3) 组装 + 门禁
    digest_id = str(uuid.uuid4())
    payload = _build_payload(
        digest_id, now, papers, briefs, trends_by_topic, community_rows, s, degraded
    )
    result.digest_id = digest_id

    # 4) HTML 发布
    renderer = HtmlRenderer(s)
    html_path = s.output_dir / "site" / f"weekly-{iso_week}.html"
    renderer.write_weekly(payload, html_path)
    result.html_path = str(html_path)
    if s.public_base_url:
        result.published_url = f"{s.public_base_url.rstrip('/')}/weekly-{iso_week}.html"

    # 5) PDF 导出（失败不发布损坏文件：不落 sent 除非校验通过）
    pdf_path = s.output_dir / "site" / f"weekly-{iso_week}.pdf"
    pdf_ok, pdf_error = _export_pdf(html_path, pdf_path)
    if pdf_ok:
        result.pdf_path = str(pdf_path)
    else:
        result.errors.append(f"pdf: {pdf_error}")
        log.warning("weekly.pdf_failed", error=pdf_error, week=iso_week)

    # 6) 持久化 + 审计
    with session_factory() as session:
        digest_row = Digest(
            id=uuid.UUID(digest_id),
            digest_type="weekly",
            status="degraded" if degraded else "published",
            coverage_from=window_start,
            coverage_to=now,
            payload=payload,
            template_version=template,
            prompt_versions={
                **s.provenance["prompt_versions"],
                "analyzer": selection.prompt_version,
            },
            model_versions={**s.provenance["model_versions"], "analysis": selection.model_version},
            run_id=uuid.UUID(run_id) if run_id else None,
        )
        session.add(digest_row)
        for work, _score, _topics in papers:
            brief = briefs.get(str(work.id))
            if brief is None:
                continue
            tier = (
                "featured"
                if str(work.id) in {str(x.id) for x, _s, _t in papers[:FEATURED_MAX]}
                else "topic"
            )
            session.add(
                DigestItem(
                    digest_id=digest_row.id,
                    work_id=work.id,
                    tier=tier,
                    reason_selected="weekly",
                    paper_brief=brief,
                )
            )
        session.add(
            DeliveryAttempt(
                digest_id=digest_row.id,
                channel="html",
                destination="site",
                idempotency_key=keys["html"],
                status="sent",
                published_url=result.published_url or str(html_path),
                attempted_at=now,
            )
        )
        session.add(
            DeliveryAttempt(
                digest_id=digest_row.id,
                channel="pdf",
                destination="site",
                idempotency_key=keys["pdf"],
                status="sent" if pdf_ok else "failed",
                error=pdf_error,
                published_url=str(pdf_path) if pdf_ok else None,
                attempted_at=now,
            )
        )

        # 7) 邮件（未配置 → skipped）
        if email_smtp_url and email_recipient:
            channel = EmailChannel(
                email_smtp_url,
                email_sender or "brief@localhost",
                email_recipient,
                send_func=email_send_func,
            )
            er = channel.send_weekly(payload, result.published_url)
            result.email = "sent" if er.ok else "failed"
            session.add(
                DeliveryAttempt(
                    digest_id=digest_row.id,
                    channel="email",
                    destination=email_recipient,
                    idempotency_key=keys["email"],
                    status="sent" if er.ok else "failed",
                    error=er.error,
                    attempted_at=now,
                )
            )
        else:
            result.email = "skipped"
            session.add(
                DeliveryAttempt(
                    digest_id=digest_row.id,
                    channel="email",
                    destination="unconfigured",
                    idempotency_key=keys["email"],
                    status="skipped",
                    error="smtp not configured",
                    attempted_at=now,
                )
            )
        session.commit()

    log.info(
        "weekly.done",
        week=iso_week,
        papers=result.papers,
        trends=result.trends,
        degraded=degraded,
        email=result.email,
        pdf_ok=pdf_ok,
        run_id=run_id,
    )
    return result
