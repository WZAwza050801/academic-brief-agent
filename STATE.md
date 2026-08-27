# STATE.md — 打开即做的路线图

> 更新约定：每完成一项就勾选并补一行"完成记录"（日期 + 产物链接）。
> 事实源：`docs/design/engineering-design-draft-v0.1.md`（§21 阶段、§22 Epic、§26 顺序）。

## 当前阶段：Phase 0 — 项目骨架与契约

## 立即执行队列（§26 五件事）

1. [x] 仓库骨架、六类认知资产、内容契约 schema（2026-08-27，本次 session）
2. [ ] A1 pyproject 依赖锁定 + `pip install -e .` 本地可跑（`pyproject.toml` 已建，版本未锁）
3. [ ] A2 Docker Compose 起本地栈：PostgreSQL(pgvector) + MinIO 健康检查通过
4. [ ] A3 Alembic 初始化 + 首个 migration（DATA_MODEL 十张表）
5. [ ] A4 CI（GitHub Actions）：pytest + ruff + mypy + schema 校验，无外网可跑
6. [ ] A5 结构化日志与 run ID 规范（structlog 已在依赖）
7. [ ] Phase 0 验收：模拟论文从夹具进库 → 出 PaperBrief → 渲染 HTML（§21 验收三条）

## Epic 总览（§22）

| Epic | 内容 | 状态 |
|---|---|---|
| A 基础设施 | 项目/Compose/migration/CI/配置日志 | 🔄 进行中（骨架已就位） |
| B 论文数据 | PubMed/EuropePMC/bioRxiv/arXiv 适配器、ID 归一、去重 | ⬜ |
| C 领域知识 | 五专题 taxonomy、词表、期刊表、黄金集 | 🔄 v0 种子包已建，词表远未达标 |
| D 全文与证据 | OA 解析、GROBID/Docling、evidence span、降级 | ⬜ |
| E Agent | 供应商接口、A–E 五个 Agent、Harness 受限插件 | ⬜ |
| F 排序与社区 | 排序特征、GitHub/OpenReview 信号、提醒门禁 | ⬜ |
| G 快报与发布 | Digest 协议、组装、HTML/飞书/邮件、幂等 | 🔄 内容契约 schema 已建 |
| H 运行与质量 | Prefect flows、监控、门禁、runbook | ⬜ |

## 下一个里程碑（§26）

固定论文夹具跑通"发现 → 归一 → 分析 → 核验 → HTML"，最后接飞书 Webhook
完成第一条端到端自动日报。在此之前：不做复杂前端、不批量接来源、不训练模型、不接机构付费全文。

## 完成记录

- 2026-08-27 工作区建立：目录树 + 治理文件 + 六类认知资产 + 4 个内容 schema + 5 个专题包 v0（本文件）
