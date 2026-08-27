# academic-brief-agent

生物医学工程 × 深度学习**学术快报 Agent**。

一条可重复、可审计、可回放的工程流水线：

> 来源适配器（PubMed / Europe PMC / bioRxiv / arXiv / OpenAlex / Crossref，Tavily 补漏）
> → 身份归一与去重 → 开放全文与证据获取 → Agent 筛选 / 分析 / 核验
> → 机器质量门禁 → 统一快报对象 → 飞书 / HTML / 邮件自动发布

系统不是"一个大模型从搜索一直做到发送"：数据库是真相源，确定性程序管调度、归一与发布，
Agent 只负责需要语义判断的环节，全自动发布必须先过机器门禁。

## 当前状态

| 里程碑 | 状态 |
|---|---|
| 工程设计 Draft v0.1 | ✅ 2026-08-27（`docs/design/`） |
| 工作区与仓库骨架 | ✅ 2026-08-27 |
| Phase 0：骨架与契约（schema / migration / CI / 模拟链路） | ⬜ 下一步 |
| Phase 1–7 | ⬜ 见设计文档 §21 |

## 文档入口

- **唯一事实源**：`docs/design/engineering-design-draft-v0.1.md`
- 产品：`docs/product/PRODUCT.md`　架构：`docs/architecture/ARCHITECTURE.md`
- 数据模型：`docs/architecture/DATA_MODEL.md`　来源注册表：`docs/SOURCE_REGISTRY.md`
- 评测：`docs/evaluation/EVALUATION.md`　ADR：`docs/adr/`　Runbook：`docs/runbooks/`
- Agent 工作约定：`AGENTS.md`

## 目录结构

```text
academic-brief-agent/
├── docs/                设计文档与六类认知资产（product/architecture/adr/runbooks/evaluation）
├── configs/             专题包 / 来源 / 排序 / 模板（领域人员可审阅的业务规则）
├── src/academic_brief/  api·workflows·sources·normalization·fulltext·ranking·agents·
│                        verification·rendering·delivery·storage·observability
├── prompts/             版本化模型指令（relevance·analysis·verification·synthesis）
├── schemas/             Agent 与渲染器契约（JSON Schema）
├── tests/               unit·integration·golden·end_to_end（CI 不依赖实时外网）
├── migrations/          前向演进的数据库迁移
└── scripts/             运维与一次性脚本
```

## 快速开始

Phase 0 完成后在此补全：安装依赖、启动 Docker 栈（PostgreSQL+pgvector、MinIO）、
用固定论文夹具跑通"发现 → 归一 → 分析 → 核验 → HTML"。
