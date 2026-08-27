# migrations/ — 数据库迁移（Alembic）

规则（设计文档 §20.4）：只前向演进，附回滚/补偿策略；每个 migration 说明对应 Epic/任务。

- `versions/0001_initial_schema.py`（Epic A3，2026-08-27）：十张核心表 + 原生枚举 +
  pgvector/pgcrypto 扩展；升级幂等、降级已回滚验证。

后续：向量列与 BM25/索引策略在 Phase 2（Epic F1）按需演进。
