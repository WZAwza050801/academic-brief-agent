"""relax title uniqueness: preprint/formal pairs share titles

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-27

Splam 案例（真实夹具发现）：同一工作的预印本与正式版标题相同但
DOI/PMID/年份不同。§7.2 要求"关联但保留两个版本"：
- 标题唯一索引过严（不同论文也可能同名）→ 改非唯一检索索引；
- 匹配由应用层 §7.1 三级规则负责（标题匹配必须同时校验一作+年份）。
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# 与 identity.title_key 相同的 SQL 规范化：去标点、压空白、小写
TITLE_KEY_EXPR = "lower(regexp_replace(title, '[^\\w\\s]', '', 'g'))"


def upgrade() -> None:
    op.drop_index("ix_works_title_norm", table_name="works")
    op.execute(
        f"CREATE INDEX ix_works_title_key ON works "
        f"(regexp_replace({TITLE_KEY_EXPR}, '\\s+', ' ', 'g'))"
    )


def downgrade() -> None:
    op.drop_index("ix_works_title_key", table_name="works")
    op.create_index("ix_works_title_norm", "works", [op.f("title")], unique=False)
