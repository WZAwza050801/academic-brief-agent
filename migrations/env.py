"""Alembic 环境：从环境变量组装数据库 URL。

优先级：DATABASE_URL > 由 POSTGRES_* 变量组装 > 本地 Docker Compose 默认值。
密码不写入仓库（设计文档 §18.1）。
"""
from __future__ import annotations

import os

from alembic import context
from sqlalchemy import engine_from_config, pool

config = context.config


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    password = os.environ.get("POSTGRES_PASSWORD", "brief_dev_pw")
    host = os.environ.get("POSTGRES_HOST", "localhost")
    port = os.environ.get("POSTGRES_PORT", "5432")
    db = os.environ.get("POSTGRES_DB", "academic_brief")
    return f"postgresql+psycopg://brief:{password}@{host}:{port}/{db}"


config.set_main_option("sqlalchemy.url", _database_url())

target_metadata = None  # 模型元数据在 Phase 1 引入 autogenerate 时接入


def run_migrations_offline() -> None:
    context.configure(url=config.get_main_option("sqlalchemy.url"), literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
