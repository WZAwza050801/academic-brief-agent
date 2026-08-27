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
| Phase 0：骨架与契约（schema / migration / CI / 模拟链路） | ✅ 2026-08-27 |
| Phase 1：论文发现与规范化（六源适配器） | ✅ 2026-08-27 |
| Phase 2：专题预筛 + 黄金集 | ✅ 2026-08-27 |
| Phase 3：OA 全文 + 证据链 | ✅ 2026-08-27 |
| Phase 4：日报 HTML + 飞书闭环 | ✅ 2026-08-27 |
| Phase 5–7（社区信号/周报/个性化） | ⬜ 见设计文档 §21 |

## 文档入口

- **唯一事实源**：`docs/design/engineering-design-draft-v0.1.md`
- 产品：`docs/product/PRODUCT.md`　架构：`docs/architecture/ARCHITECTURE.md`
- 数据模型：`docs/architecture/DATA_MODEL.md`　来源注册表：`docs/SOURCE_REGISTRY.md`
- 评测：`docs/evaluation/EVALUATION.md`　ADR：`docs/adr/`　Runbook：`docs/runbooks/`
- **v1 就绪度**：`docs/v1-readiness.md`（§25 逐条核对）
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

## 快速开始（Phase 0 已通）

```bash
# 1. 本地栈
cp .env.example .env          # 填入开发密码
docker compose up -d postgres minio

# 2. 依赖 + 数据库
uv sync
uv run alembic upgrade head

# 3. 一键自检（栈健康 + migration + 端到端冒烟出 HTML）
uv run python scripts/dev_bootstrap.py
# 产物：local_output/phase0_daily.html

# 4. 测试
uv run pytest tests/unit -q               # 无外网、无数据库
uv run pytest tests/integration -q        # 需要本地 PostgreSQL（只打测试库，见下）

# 测试库隔离（S1，2026-08-28）：集成测试被强制重定向到独立测试库
#   - 未设 TEST_DATABASE_URL 时，自动在本地服务器创建 academic_brief_test 并应用迁移；
#   - 测试库名必须含 "test"，否则收集阶段直接失败——测试永不清空开发/生产库。
# 显式指定测试库（CI 即此用法）：
#   TEST_DATABASE_URL=postgresql+psycopg://brief:<pw>@localhost:5432/academic_brief_test \
#     uv run pytest tests/integration -q

# 5. 每日快报全链（离线演示；.env 配 FEISHU_WEBHOOK_URL 后真实发送）
uv run python scripts/run_daily.py --offline
# 产物：local_output/site/daily-<date>.html

# 6. 每日 08:00 自动运行（launchd 定时；详见 docs/runbooks/daily-scheduling.md）
./scripts/install_launchd.sh install
```
