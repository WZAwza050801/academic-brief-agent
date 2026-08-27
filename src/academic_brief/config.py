"""配置加载与版本记录（Epic A5）。

所有路径相对仓库根解析；数据库 URL 优先级与 migrations/env.py 一致。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# 代码/契约/模板版本（§6.7 溯源与幂等键的组成部分；变更走版本号）
SCHEMA_VERSION = "0.1.1"
TEMPLATE_VERSION = "daily-html.v0.1"
MODEL_VERSION = "simulated-analyzer.v0"  # Phase 0 模拟分析器；Epic E1 换真实供应商
PREFILTER_MODEL_VERSION = "rule-prefilter.v1"  # §10.1 第一阶段确定性预筛
PROMPT_VERSION = "none.v0"  # Phase 0 无真实 prompt


def database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if url:
        return url
    password = os.environ.get("POSTGRES_PASSWORD", "brief_dev_pw")
    host = os.environ.get("POSTGRES_HOST", "localhost")
    port = os.environ.get("POSTGRES_PORT", "5432")
    db = os.environ.get("POSTGRES_DB", "academic_brief")
    return f"postgresql+psycopg://brief:{password}@{host}:{port}/{db}"


@dataclass(frozen=True)
class Settings:
    repo_root: Path = REPO_ROOT
    db_url: str = field(default_factory=database_url)
    schemas_dir: Path = REPO_ROOT / "schemas"
    templates_dir: Path = REPO_ROOT / "src" / "academic_brief" / "rendering" / "templates"
    # 测试用 BRIEF_OUTPUT_DIR 重定向，避免污染正式产物目录
    output_dir: Path = field(
        default_factory=lambda: Path(
            os.environ.get("BRIEF_OUTPUT_DIR") or REPO_ROOT / "local_output"
        )
    )
    # 公网基址（§15.2：飞书链接只指向已发布页面；未配置则卡片不携带链接）
    public_base_url: str | None = field(
        default_factory=lambda: os.environ.get("SITE_PUBLIC_BASE_URL") or None
    )

    @property
    def provenance(self) -> dict:
        """进入 digests 溯源字段的版本记录。"""
        return {
            "template_version": TEMPLATE_VERSION,
            "prompt_versions": {"phase0": PROMPT_VERSION},
            "model_versions": {"analysis": MODEL_VERSION},
            "schema_version": SCHEMA_VERSION,
        }


def load_settings() -> Settings:
    return Settings()
