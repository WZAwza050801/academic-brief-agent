"""delivery_status: add 'sending' intent status (S5 intent→send→commit)

Revision ID: 0005
Revises: 0004
Create Date: 2026-08-28

对抗性审查 2026-08-28 P1-8：飞书发送原先发生在未提交事务内——send 成功后
进程崩溃则幂等行未落库，重跑必然重发。S5 改三段式：先提交 sending 意图行
→ 发送 → 回写 sent/failed。崩溃残留的 sending 行 = 结果未知，绝不自动重发
（§13.1 无重复发送硬门禁），永久保留供人工裁决（§13.2 记录待补发）。

回滚/补偿（migration 只前向演进）：PostgreSQL 不支持删除枚举值，downgrade
为显式 no-op。若必须回退应用层，先人工 UPDATE sending 行为 failed/skipped；
残留枚举值对新代码无害（不再写入）。
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ALTER TYPE ADD VALUE 需在事务块外执行（PG12 前限制；autocommit 两者皆安全）
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE delivery_status ADD VALUE IF NOT EXISTS 'sending'")


def downgrade() -> None:
    # no-op：PostgreSQL 无法删除枚举值；见模块 docstring 的补偿策略
    pass
