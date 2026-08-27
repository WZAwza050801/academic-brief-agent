"""initial schema: ten core tables

Revision ID: 0001
Revises:
Create Date: 2026-08-27

对应设计文档 §6（docs/architecture/DATA_MODEL.md）与 Epic A3。
migration 只前向演进；downgrade 提供补偿（§20.4）。
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# ---- 枚举（原生 pg enum，语义即文档） ----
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
DELIVERY_STATUS = ("pending", "sent", "failed", "skipped")
DIGEST_STATUS = ("assembling", "gated", "published", "degraded", "cancelled")
VERSION_RELATION = ("preprint_of", "version_of", "duplicate_of")
CONFIDENCE = ("high", "medium", "low")


def upgrade() -> None:
    # pgvector：语义检索（§4）；扩展幂等
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")  # gen_random_uuid

    # 枚举类型由各表的 create_table 内联创建（每个类型名只在一张表出现一次）

    # 1. works —— 规范论文实体（§6.1）
    op.create_table(
        "works",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("canonical_doi", sa.Text(), nullable=True),
        sa.Column("pmid", sa.Text(), nullable=True),
        sa.Column("pmcid", sa.Text(), nullable=True),
        sa.Column("arxiv_id", sa.Text(), nullable=True),
        sa.Column("openalex_id", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("abstract", sa.Text(), nullable=True),
        sa.Column("authors", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("venue", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("work_type", postgresql.ENUM(*WORK_TYPE, name="work_type"), nullable=False, server_default="article"),
        sa.Column(
            "peer_review_status",
            postgresql.ENUM(*PEER_REVIEW_STATUS, name="peer_review_status"),
            nullable=False,
            server_default="unknown",
        ),
        sa.Column("dates", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("language", sa.Text(), nullable=True),
        sa.Column(
            "retraction_status",
            postgresql.ENUM(*RETRACTION_STATUS, name="retraction_status"),
            nullable=False,
            server_default="normal",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("canonical_doi IS NULL OR canonical_doi LIKE '10.%'", name="ck_works_doi_shape"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ux_works_doi", "works", ["canonical_doi"], unique=True, postgresql_where=sa.text("canonical_doi IS NOT NULL"))
    op.create_index("ix_works_pmid", "works", ["pmid"])
    op.create_index("ux_works_pmcid", "works", ["pmcid"], unique=True, postgresql_where=sa.text("pmcid IS NOT NULL"))
    op.create_index("ux_works_arxiv", "works", ["arxiv_id"], unique=True, postgresql_where=sa.text("arxiv_id IS NOT NULL"))
    op.create_index("ix_works_openalex", "works", ["openalex_id"])
    op.create_index("ix_works_title_norm", "works", [sa.text("lower(regexp_replace(title, '\\s+', ' ', 'g'))")], unique=True)

    # 2. work_versions —— 预印本/正式论文/版本关系（§6.2）
    op.create_table(
        "work_versions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("related_work_id", sa.Uuid(), nullable=False),
        sa.Column(
            "relation", postgresql.ENUM(*VERSION_RELATION, name="version_relation"), nullable=False
        ),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=False, server_default=sa.text("1.0")),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("merge_reason", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False, server_default="rule"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["work_id"], ["works.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["related_work_id"], ["works.id"], ondelete="CASCADE"),
        sa.CheckConstraint("work_id <> related_work_id", name="ck_work_versions_no_self"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ux_work_versions_pair", "work_versions", ["work_id", "related_work_id", "relation"], unique=True)

    # 3. source_records —— 外部来源原始表示（§6.3）
    op.create_table(
        "source_records",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source_id", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=True),
        sa.Column("raw_payload", postgresql.JSONB(), nullable=False),
        sa.Column("response_hash", sa.Text(), nullable=True),
        sa.Column("api_version", sa.Text(), nullable=True),
        sa.Column("parser_version", sa.Text(), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["work_id"], ["works.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ux_source_records_src_ext", "source_records", ["source_id", "external_id"])

    # 4. fulltext_assets —— 全文与许可（§6.4）
    op.create_table(
        "fulltext_assets",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("access_type", postgresql.ENUM(*ACCESS_TYPE, name="access_type"), nullable=False),
        sa.Column("license", sa.Text(), nullable=True),
        sa.Column("content_type", postgresql.ENUM(*CONTENT_TYPE, name="content_type"), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=True),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("parser_name", sa.Text(), nullable=True),
        sa.Column("parser_version", sa.Text(), nullable=True),
        sa.Column("parse_status", sa.Text(), nullable=False, server_default="pending"),
        sa.Column("parse_quality", sa.Numeric(4, 3), nullable=True),
        sa.ForeignKeyConstraint(["work_id"], ["works.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_fulltext_assets_work", "fulltext_assets", ["work_id"])

    # 5. evidence_spans —— 证据锚点（§6.5）
    op.create_table(
        "evidence_spans",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("source_asset_id", sa.Uuid(), nullable=False),
        sa.Column("section", sa.Text(), nullable=True),
        sa.Column("page", sa.Integer(), nullable=True),
        sa.Column("paragraph_index", sa.Integer(), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "content_kind", postgresql.ENUM(*QUOTE_OR_PARAPHRASE, name="quote_or_paraphrase"), nullable=False
        ),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["work_id"], ["works.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_asset_id"], ["fulltext_assets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_spans_work", "evidence_spans", ["work_id"])

    # 6. assessments —— 评分版本化、append-only（§6.6）
    op.create_table(
        "assessments",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Text(), nullable=False),
        sa.Column(
            "assessment_type", postgresql.ENUM(*ASSESSMENT_TYPE, name="assessment_type"), nullable=False
        ),
        sa.Column("score", sa.Numeric(4, 3), nullable=False),
        sa.Column("risk_penalty", sa.Numeric(4, 3), nullable=False, server_default=sa.text("0.0")),
        sa.Column("dimensions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("model_version", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["work_id"], ["works.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_assessments_work_topic_type", "assessments", ["work_id", "topic_id", "assessment_type"])

    # 7. community_items —— 社区信号（关联 work 或独立网页）（§5.1C、§9.3）
    op.create_table(
        "community_items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("work_id", sa.Uuid(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_hours", sa.Numeric(8, 2), nullable=False),
        sa.Column("raw_value", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("normalized_value", sa.Numeric(6, 3), nullable=True),
        sa.Column("evidence_url", sa.Text(), nullable=False),
        sa.Column("confidence", postgresql.ENUM(*CONFIDENCE, name="confidence"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["work_id"], ["works.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_community_items_work", "community_items", ["work_id"])
    op.create_index("ix_community_items_source_observed", "community_items", ["source", "observed_at"])

    # 8. digests —— 快报统一对象（§6.7）
    op.create_table(
        "digests",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("digest_type", postgresql.ENUM(*DIGEST_TYPE, name="digest_type"), nullable=False),
        sa.Column("status", postgresql.ENUM(*DIGEST_STATUS, name="digest_status"), nullable=False, server_default="assembling"),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("coverage_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("coverage_to", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("template_version", sa.Text(), nullable=False),
        sa.Column("prompt_versions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("model_versions", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    # 9. digest_items —— 快报条目（§6.7）
    op.create_table(
        "digest_items",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("digest_id", sa.Uuid(), nullable=False),
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("tier", postgresql.ENUM(*TIER, name="tier"), nullable=False),
        sa.Column("reason_selected", sa.Text(), nullable=True),
        sa.Column("paper_brief", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["digest_id"], ["digests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["work_id"], ["works.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("digest_id", "work_id", name="ux_digest_items_pair"),
    )

    # 10. delivery_attempts —— 幂等发送（§6.8）
    op.create_table(
        "delivery_attempts",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("digest_id", sa.Uuid(), nullable=False),
        sa.Column("channel", postgresql.ENUM(*CHANNEL, name="channel"), nullable=False),
        sa.Column("destination", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("status", postgresql.ENUM(*DELIVERY_STATUS, name="delivery_status"), nullable=False, server_default="pending"),
        sa.Column("provider_response_id", sa.Text(), nullable=True),
        sa.Column("published_url", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["digest_id"], ["digests.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ux_delivery_idempotency", "delivery_attempts", ["idempotency_key"])


def downgrade() -> None:
    """补偿性回滚（§20.4）：按依赖逆序删表，再删枚举。"""
    op.drop_table("delivery_attempts")
    op.drop_table("digest_items")
    op.drop_table("digests")
    op.drop_index("ix_community_items_source_observed", table_name="community_items")
    op.drop_index("ix_community_items_work", table_name="community_items")
    op.drop_table("community_items")
    op.drop_index("ix_assessments_work_topic_type", table_name="assessments")
    op.drop_table("assessments")
    op.drop_table("evidence_spans")
    op.drop_table("fulltext_assets")
    op.drop_table("source_records")
    op.drop_table("work_versions")
    op.drop_index("ix_works_title_norm", table_name="works")
    op.drop_table("works")
    for name in (
        "confidence",
        "version_relation",
        "digest_status",
        "delivery_status",
        "channel",
        "tier",
        "digest_type",
        "assessment_type",
        "quote_or_paraphrase",
        "content_type",
        "access_type",
        "retraction_status",
        "peer_review_status",
        "work_type",
    ):
        op.execute(f"DROP TYPE IF EXISTS {name}")
