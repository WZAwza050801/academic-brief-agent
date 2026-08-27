"""work_topics: multi-label topic assignment (§2.1, §6.1 topics many-to-many)

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-27

一篇论文可同时属于多个专题，不强制单标签（设计文档 §2.1）。
assignment_source 区分规则预筛与未来的 Agent 评分；重跑同 source 为
幂等覆盖（分数与版本更新），历史评分仍在 assessments 表 append-only。
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "work_topics",
        sa.Column("work_id", sa.Uuid(), nullable=False),
        sa.Column("topic_id", sa.Text(), nullable=False),
        sa.Column("score", sa.Numeric(5, 3), nullable=False),
        sa.Column("matched_terms", sa.dialects.postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("assignment_source", sa.Text(), nullable=False, server_default="rule-prefilter"),
        sa.Column("pack_version", sa.Integer(), nullable=False),
        sa.Column("model_version", sa.Text(), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["work_id"], ["works.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("work_id", "topic_id", "assignment_source"),
    )
    op.create_index("ix_work_topics_topic", "work_topics", ["topic_id"])


def downgrade() -> None:
    op.drop_index("ix_work_topics_topic", table_name="work_topics")
    op.drop_table("work_topics")
