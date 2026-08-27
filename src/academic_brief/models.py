"""SQLAlchemy 2.0 模型：与 migration 0001 一一对应（docs/architecture/DATA_MODEL.md）。

只在此处定义实体；向量列等 Phase 2 再通过新 migration 演进。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

WORK_TYPE = ("article", "preprint", "review", "editorial", "dataset")
PEER_REVIEW_STATUS = ("preprint", "peer_reviewed", "unknown")
RETRACTION_STATUS = ("normal", "corrected", "retracted", "expression_of_concern")
ACCESS_TYPE = ("open_access", "abstract_only", "licensed", "unavailable")
CONTENT_TYPE = ("pdf", "xml", "html")
QUOTE_OR_PARAPHRASE = ("quote", "paraphrase")
ASSESSMENT_TYPE = (
    "relevance",
    "novelty",
    "evidence",
    "potential_impact",
    "community",
    "reproducibility",
    "confidence",
    "overall",
)
DIGEST_TYPE = ("daily", "weekly", "major_alert")
TIER = ("featured", "topic", "scan")
CHANNEL = ("feishu", "html", "email", "pdf")
# sending = 发送意图已提交、结果未知（S5 三段式 intent→send→commit 的中间态；
# 崩溃残留行永久保留 sending 供人工裁决——宁可漏发不重发，§13.1）
DELIVERY_STATUS = ("pending", "sending", "sent", "failed", "skipped")
DIGEST_STATUS = ("assembling", "gated", "published", "degraded", "cancelled")
VERSION_RELATION = ("preprint_of", "version_of", "duplicate_of")
CONFIDENCE = ("high", "medium", "low")


def pg_enum(values: tuple[str, ...], name: str) -> Enum:
    return Enum(*values, name=name, native_enum=True, validate_strings=True)


class Base(DeclarativeBase):
    pass


class Work(Base):
    """规范论文实体（§6.1）。数据库是真相源。"""

    __tablename__ = "works"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    canonical_doi: Mapped[str | None] = mapped_column(Text)
    pmid: Mapped[str | None] = mapped_column(Text)
    pmcid: Mapped[str | None] = mapped_column(Text)
    arxiv_id: Mapped[str | None] = mapped_column(Text)
    openalex_id: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    abstract: Mapped[str | None] = mapped_column(Text)
    authors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="'[]'::jsonb")
    venue: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="'{}'::jsonb")
    work_type: Mapped[str] = mapped_column(
        pg_enum(WORK_TYPE, "work_type"), server_default="article"
    )
    peer_review_status: Mapped[str] = mapped_column(
        pg_enum(PEER_REVIEW_STATUS, "peer_review_status"), server_default="unknown"
    )
    dates: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="'{}'::jsonb")
    language: Mapped[str | None] = mapped_column(Text)
    retraction_status: Mapped[str] = mapped_column(
        pg_enum(RETRACTION_STATUS, "retraction_status"), server_default="normal"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    source_records: Mapped[list[SourceRecord]] = relationship(back_populates="work")
    fulltext_assets: Mapped[list[FulltextAsset]] = relationship(back_populates="work")

    __table_args__ = (
        CheckConstraint(
            "canonical_doi IS NULL OR canonical_doi LIKE '10.%'", name="ck_works_doi_shape"
        ),
        Index(
            "ux_works_doi",
            "canonical_doi",
            unique=True,
            postgresql_where=text("canonical_doi IS NOT NULL"),
        ),
        Index(
            "ux_works_pmcid",
            "pmcid",
            unique=True,
            postgresql_where=text("pmcid IS NOT NULL"),
        ),
        Index(
            "ux_works_arxiv", "arxiv_id", unique=True, postgresql_where=text("arxiv_id IS NOT NULL")
        ),
    )


class WorkVersion(Base):
    """预印本/正式论文/版本关系（§6.2）。合并可撤销：reversed_at 置位即撤销。"""

    __tablename__ = "work_versions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    work_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    related_work_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    relation: Mapped[str] = mapped_column(pg_enum(VERSION_RELATION, "version_relation"))
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), server_default="1.0")
    evidence: Mapped[str | None] = mapped_column(Text)
    merge_reason: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(Text, server_default="rule")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint("work_id <> related_work_id", name="ck_work_versions_no_self"),
        UniqueConstraint("work_id", "related_work_id", "relation", name="ux_work_versions_pair"),
    )


class SourceRecord(Base):
    """外部来源原始表示（§6.3）：规范记录可重建，原始来源不可丢。"""

    __tablename__ = "source_records"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    source_id: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str] = mapped_column(Text)
    work_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("works.id", ondelete="SET NULL"))
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    response_hash: Mapped[str | None] = mapped_column(Text)
    api_version: Mapped[str | None] = mapped_column(Text)
    parser_version: Mapped[str | None] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    work: Mapped[Work | None] = relationship(back_populates="source_records")

    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="ux_source_records_src_ext"),
    )


class FulltextAsset(Base):
    """全文资产与许可（§6.4）。"""

    __tablename__ = "fulltext_assets"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    work_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    source_url: Mapped[str] = mapped_column(Text)
    access_type: Mapped[str] = mapped_column(pg_enum(ACCESS_TYPE, "access_type"))
    license: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(pg_enum(CONTENT_TYPE, "content_type"))
    storage_key: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    parser_name: Mapped[str | None] = mapped_column(Text)
    parser_version: Mapped[str | None] = mapped_column(Text)
    parse_status: Mapped[str] = mapped_column(Text, server_default="pending")
    parse_quality: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))

    work: Mapped[Work] = relationship(back_populates="fulltext_assets")
    evidence_spans: Mapped[list[EvidenceSpan]] = relationship(back_populates="source_asset")


class EvidenceSpan(Base):
    """证据锚点（§6.5）：每个精确数字必须能跳回这里。"""

    __tablename__ = "evidence_spans"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    work_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    source_asset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("fulltext_assets.id", ondelete="CASCADE")
    )
    section: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    paragraph_index: Mapped[int | None] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    content_kind: Mapped[str] = mapped_column(pg_enum(QUOTE_OR_PARAPHRASE, "quote_or_paraphrase"))
    content_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    source_asset: Mapped[FulltextAsset] = relationship(back_populates="evidence_spans")


class Assessment(Base):
    """评分（§6.6）：append-only，重评分新增行，不覆盖历史。"""

    __tablename__ = "assessments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    work_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    topic_id: Mapped[str] = mapped_column(Text)
    assessment_type: Mapped[str] = mapped_column(pg_enum(ASSESSMENT_TYPE, "assessment_type"))
    score: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    risk_penalty: Mapped[Decimal] = mapped_column(Numeric(4, 3), server_default="0.0")
    dimensions: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="'{}'::jsonb")
    rationale: Mapped[str | None] = mapped_column(Text)
    model_version: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CommunityItem(Base):
    """社区信号（§5.1C、§9.3）：可关联 work，或独立网页（不得伪装成论文）。"""

    __tablename__ = "community_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    source: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    work_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_hours: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    raw_value: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="'{}'::jsonb")
    normalized_value: Mapped[Decimal | None] = mapped_column(Numeric(6, 3))
    evidence_url: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str | None] = mapped_column(pg_enum(CONFIDENCE, "confidence"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Digest(Base):
    """快报统一对象（§6.7）。"""

    __tablename__ = "digests"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    digest_type: Mapped[str] = mapped_column(pg_enum(DIGEST_TYPE, "digest_type"))
    status: Mapped[str] = mapped_column(
        pg_enum(DIGEST_STATUS, "digest_status"), server_default="assembling"
    )
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    coverage_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    coverage_to: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    template_version: Mapped[str] = mapped_column(Text)
    prompt_versions: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="'{}'::jsonb")
    model_versions: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="'{}'::jsonb")
    run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    items: Mapped[list[DigestItem]] = relationship(back_populates="digest")
    delivery_attempts: Mapped[list[DeliveryAttempt]] = relationship(back_populates="digest")


class DigestItem(Base):
    """快报条目（§6.7）。"""

    __tablename__ = "digest_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    digest_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("digests.id", ondelete="CASCADE"))
    work_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("works.id", ondelete="CASCADE"))
    tier: Mapped[str] = mapped_column(pg_enum(TIER, "tier"))
    reason_selected: Mapped[str | None] = mapped_column(Text)
    paper_brief: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    digest: Mapped[Digest] = relationship(back_populates="items")

    __table_args__ = (UniqueConstraint("digest_id", "work_id", name="ux_digest_items_pair"),)


class WorkTopic(Base):
    """多标签专题归属（migration 0004；§2.1 一篇可属多专题）。"""

    __tablename__ = "work_topics"

    work_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("works.id", ondelete="CASCADE"), primary_key=True
    )
    topic_id: Mapped[str] = mapped_column(Text, primary_key=True)
    score: Mapped[Decimal] = mapped_column(Numeric(5, 3))
    matched_terms: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="'[]'::jsonb")
    assignment_source: Mapped[str] = mapped_column(
        Text, primary_key=True, server_default="rule-prefilter"
    )
    pack_version: Mapped[int] = mapped_column(Integer)
    model_version: Mapped[str] = mapped_column(Text)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class SourceState(Base):
    """来源增量游标与健康（migration 0002；设计文档 §5.2/§14.4）。"""

    __tablename__ = "source_state"

    source_id: Mapped[str] = mapped_column(Text, primary_key=True)
    cursor: Mapped[str | None] = mapped_column(Text)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    last_error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DeliveryAttempt(Base):
    """幂等发送（§6.8）：idempotency_key = digest_id+channel+destination+template_version。"""

    __tablename__ = "delivery_attempts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    digest_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("digests.id", ondelete="CASCADE"))
    channel: Mapped[str] = mapped_column(pg_enum(CHANNEL, "channel"))
    destination: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        pg_enum(DELIVERY_STATUS, "delivery_status"), server_default="pending"
    )
    provider_response_id: Mapped[str | None] = mapped_column(Text)
    published_url: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)
    retry_count: Mapped[int] = mapped_column(Integer, server_default="0")
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    digest: Mapped[Digest] = relationship(back_populates="delivery_attempts")


def make_idempotency_key(
    digest_id: str, channel: str, destination: str | None, template_version: str
) -> str:
    return f"{digest_id}+{channel}+{destination or '-'}+{template_version}"
