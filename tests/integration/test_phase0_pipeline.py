"""端到端集成测试：需要本地 PostgreSQL（CI 用 pgvector service 容器）。

pytest.mark.integration：无数据库时跳过而不是失败（§13.2 来源故障不污染其他测试）。
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration
