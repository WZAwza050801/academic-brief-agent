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

## Phase 1 核心完成（2026-08-27）

1. [x] B1 PubMed 增量适配器（mdat 时间窗 + esearch/efetch XML + 夹具单测 + live 冒烟）
2. [x] B2 Europe PMC 适配器（FIRST_PDATE 窗口 + core 记录解析）
3. [x] B3 bioRxiv（details + published_doi）与 arXiv（Atom + submittedDate 游标）适配器
4. [x] B4 Crossref/OpenAlex enricher（按 DOI 补缺，绝不建重复 work）
5. [x] B5 统一 ID 解析：ingest 入口统一 doi/canonical_doi 键 + 归一化
6. [x] B6 确定性去重（DOI > 外部 ID > 标题+一作+年份；类型冲突/双 DOI 不同不合并——
   Splam 真实案例驱动，§7.2 版本对保留两侧）+ B7 预印本—正式论文 work_versions 规则关联
7. [x] 发现工作流：source_state 游标（migration 0002）+ 单来源故障隔离
8. [x] 验收：夹具重跑同一规范结果、不增重复（integration 测试）；来源故障隔离（同）；
   传输层限流/退避/Retry-After（单测）；真实 API live 冒烟六源全通
9. [ ] 去重指标 §7.3（F1 ≥ 0.98 等）需人工标注集 → 归 Epic C5 黄金集一起做

冒烟命令：`uv run python scripts/discover_once.py [--live]`

## Phase 2 候选队列（§21：专题检索与排序）

1. [ ] C1–C4 首批两个专题包（RNA splicing + 医学影像）词表补齐到验收标准（30+/10+）
2. [ ] 关键词/BM25 初筛（pg 全文或 pgvector hybrid）
3. [ ] 相关性 Agent（Epic E2 前置：模型供应商接口 E1）
4. [ ] C5 黄金评测集（含去重标注集，反哺 §7.3 指标）

## Epic 总览（§22）

| Epic | 内容 | 状态 |
|---|---|---|
| A 基础设施 | 项目/Compose/migration/CI/配置日志 | ✅ 完成（本地全绿） |
| B 论文数据 | PubMed/EuropePMC/bioRxiv/arXiv 适配器、ID 归一、去重 | ✅ 核心完成（指标待黄金集） |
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
- 2026-08-27 Phase 1 核心完成：六源适配器/enricher（真实 API 夹具 + live 冒烟全通）；
  migration 0002 source_state + 0003 标题索引放宽（Splam 预印本/正式版案例驱动）；
  §7.1/7.2 去重与版本关联规则落地；故障隔离发现工作流；48 测试全绿
