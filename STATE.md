# STATE.md — 打开即做的路线图

> 更新约定：每完成一项就勾选并补一行"完成记录"（日期 + 产物链接）。
> 事实源：`docs/design/engineering-design-draft-v0.1.md`（§21 阶段、§22 Epic、§26 顺序）。

## 当前阶段：Phase 0 — 项目骨架与契约

## 立即执行队列（§26 五件事）

1. [x] 仓库骨架、六类认知资产、内容契约 schema（2026-08-27）
2. [x] A1 依赖锁定：uv + `uv.lock` + `.python-version`(3.13)，`uv sync` 可装（2026-08-27）
3. [x] A2 Docker 栈：PostgreSQL(pgvector 0.8.6) healthy + MinIO health 200（2026-08-27）
4. [x] A3 Alembic + migration 0001：十张表 + 枚举；升级幂等、降级回滚验证（2026-08-27）
5. [x] A4 CI 工作流 `.github/workflows/ci.yml`：lint / unit(无外网) / integration(pgvector service)。
   本地等价命令全绿；GitHub 远端首跑待仓库 push 后确认（暂无远端）
6. [x] A5 structlog 结构化日志 + run_id 上下文（`observability/logging.py`）（2026-08-27）
7. [x] Phase 0 验收（2026-08-27，`tests/integration/test_phase0_pipeline.py` + `scripts/dev_bootstrap.py`）：
   - 模拟论文（夹具）→ 幂等入库去重（3 次运行仍 1 work / 2 source_records）→ PaperBrief
     过契约 → 门禁 → digest 入库 → HTML 渲染 ✅
   - schema 不合法显式失败（`tests/unit/test_validation.py`、`test_quality_gate.py`）✅
   - 单元测试不触网（CI unit job 仅夹具）✅

## Phase 0 完成，进入 Phase 1（论文发现与规范化）

Phase 1 队列（§21）：

1. [ ] B1 PubMed 增量适配器（时间窗、限流、幂等写入、固定响应夹具单测）
2. [ ] B2 Europe PMC 适配器
3. [ ] B3 bioRxiv/arXiv 适配器
4. [ ] B4 Crossref/OpenAlex enrich
5. [ ] B5 统一 ID 解析整合进 `normalization/identity.py`（已有纯函数内核）
6. [ ] B6 确定性去重 + B7 预印本—正式论文关联（work_versions）
7. [ ] 验收：固定 24h 窗口可重复同一规范结果；重跑不加重复记录；来源故障隔离

## Epic 总览（§22）

| Epic | 内容 | 状态 |
|---|---|---|
| A 基础设施 | 项目/Compose/migration/CI/配置日志 | ✅ 完成（本地全绿） |
| B 论文数据 | PubMed/EuropePMC/bioRxiv/arXiv 适配器、ID 归一、去重 | ⬜ |
| C 领域知识 | 五专题 taxonomy、词表、期刊表、黄金集 | 🔄 v0 种子包已建，词表远未达标 |
| D 全文与证据 | OA 解析、GROBID/Docling、evidence span、降级 | ⬜ |
| E Agent | 供应商接口、A–E 五个 Agent、Harness 受限插件 | ⬜ |
| F 排序与社区 | 排序特征、GitHub/OpenReview 信号、提醒门禁 | ⬜ |
| G 快报与发布 | Digest 协议、组装、HTML/飞书/邮件、幂等 | 🔄 契约+HTML 渲染+组装门禁已通（模拟链路） |
| H 运行与质量 | Prefect flows、监控、门禁、runbook | ⬜ |

## 下一个里程碑（§26）

固定论文夹具跑通"发现 → 归一 → 分析 → 核验 → HTML"，最后接飞书 Webhook
完成第一条端到端自动日报。在此之前：不做复杂前端、不批量接来源、不训练模型、不接机构付费全文。

## 完成记录

- 2026-08-27 工作区建立：目录树 + 治理文件 + 六类认知资产 + 4 个内容 schema + 5 个专题包 v0
- 2026-08-27 Phase 0 完成：uv 依赖锁定；Docker 栈；migration 0001 十表；
  structlog+run_id；Phase 0 冒烟流水线（幂等去重验证 3 次运行）；31 测试全绿
  （ruff/format/mypy 同过）；CI 工作流就绪（本地等价验证，远端首跑待 push）
