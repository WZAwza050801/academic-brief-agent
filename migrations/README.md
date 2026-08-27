# migrations/ — 数据库迁移（Alembic）

规则（设计文档 §20.4）：只前向演进，附回滚/补偿策略；每个 migration 说明对应 Epic/任务。

骨架阶段暂无 migration。首个 migration 属 Epic A3：works / work_versions / source_records /
fulltext_assets / evidence_spans / assessments / digests / digest_items / delivery_attempts /
community_items（实体定义见 `docs/architecture/DATA_MODEL.md`）。
