# STATE.md — 打开即做的路线图

> 更新约定：每完成一项就勾选并补一行"完成记录"（日期 + 产物链接）。
> 事实源：`docs/design/engineering-design-draft-v0.1.md`（§21 阶段、§22 Epic、§26 顺序）。

## 当前阶段：Phase 4.5 稳定化冲刺 ✅ 完成（S1–S5 全落地，2026-08-28）→ 下一步：评测诚实化

> 完整审查结论与证据：`docs/review/ADVERSARIAL-REVIEW-2026-08-28.md`（零信任口径，
> 152 测试 + 生产库 + launchd 日志实证）。
> 原因：2×P0（集成测试清空生产库状态；main 无分支保护且审查期间发生越权直推 cd50783）
> 与 6×P1（核验未进默认链路、门禁只有 §13.1 两条、provenance 记录错误、LLM 无重试、
> 数值核验字段覆盖不全、飞书发送在未提交事务内）。P0 拆除前，
> "30 天稳定运行"与黄金集标注都不可信。
>
> **冲刺结果（2026-08-28）**：S1–S5 全部完成并经 PR #1–#7 合并（每个 PR CI 全绿）。
> 测试 152 → 186；工具链 ruff check + format --check + mypy + pytest 全绿；
> main-merge-guard 绊线实测转绿（PR #7 修复 token 权限误红，见 runbook 事故记录）。
> 两项 P0 与六项 P1 中五项已拆除；alert 飞书失败降级渠道（§13.2 邮件/待补发侧）
> 由 S5 的 degraded 标记部分覆盖，完整降级渠道并入队列 #9 文档批次。

## 立即执行队列（审查后重排，2026-08-28）

1. [x] S1 测试库隔离（TEST_DATABASE_URL；conftest 不再清 dev 库）——P0
   完成记录（2026-08-28）：`tests/integration/conftest.py` 在收集阶段将整个 pytest
   进程重定向到独立测试库（TEST_DATABASE_URL 或自动派生/创建 academic_brief_test，
   库名必须含 "test" 否则拒绝收集），并自动建库+跑迁移；CI integration job 改用
   academic_brief_test；README 记录用法。验收（verified）：dev 库有数据
   （works=1/delivery_attempts=3/digests=1/assessments=5…）时全套 152 测试通过，
   dev 库各表行数逐项不变；测试数据全部落在新建的 academic_brief_test。
2. [x] S2 处置越权 commit cd50783（revert + GitHub 分支保护禁直推）——P0
   完成记录（2026-08-28）：revert 已合并（起草器思路经 PR 评审回收，留待评测
   诚实化阶段；内容仍在 git 历史 cd50783）。服务端分支保护实测被付费墙挡住：
   GitHub 免费版私有库 classic branch-protection 与 rulesets 均 403（需 Pro 或
   转公开）。S2b 防线已落地（verified）：CI `main-merge-guard` 绊线（直推 main
   的 SHA 若非经合并 PR 到达则 Actions 必红留痕）+ 本机 pre-push 钩子（实测
   拒绝 `git push origin HEAD:main`，exit 1；启用 `scripts/install_git_hooks.sh`）；
   runbook `docs/runbooks/branch-protection.md`。
   是否付费开 Pro / 转公开以启用服务端强制保护：留用户决策。
3. [x] S3 provenance 记真实分析器版本 + LLM 429/5xx 退避重试 + 数值核验扩全字段——P1
   完成记录（2026-08-28）：① `get_analyzer()` 返回 `AnalyzerSelection`
   （analyze/model_version/prompt_version），daily/alert/weekly 三链路 digest 的
   model_versions/prompt_versions 记录真实运行版本，删除恒写 `rule-analyzer.v1`
   的错误溯源（审查 P1-5）；分析器整期只构造一次（顺手修 P3-24 循环内重建）。
   ② `LlmClient` 429/408/5xx/传输错误指数退避重试（尊重 Retry-After，上限 30s
   封顶 60s；其余 4xx 立即失败；默认 4 次，§17.3）。③ 数值核验扩至叙事字段
   （one_sentence/problem/method/data_and_evaluation/why_now/limitations）：
   新增 `check_narrative_fields`，非平凡数字须逐字出现在任一授权 span，
   年份（1900–2099）视为上下文数字豁免；main_findings 仍逐字严格。
   验收（verified）：单测覆盖三处（`test_llm_analyzer.py` 重试×4 + 叙事×2、
   `test_numeric_check.py` 叙事×4、集成 `test_digest_records_real_analyzer_version`
   断言 digests 溯源=注入的 stub 版本）；163 测试全绿。
   顺手修：`test_daily_closes_on_publish_and_feishu_retry_later` 时间依赖 flakes
   （now+3h 跨 UTC 午夜导致幂等键轮换假失败，21:00–24:00 UTC 窗口必触发）→
   固定时刻。
4. [x] S4 verify_claims 独立 DAG 步骤 + quality_gate 迁出 phase0_smoke 并扩充
   （密钥扫描/evidence_ref 可解析/禁词）——P1
   完成记录（2026-08-28）：① 门禁迁至 `verification/quality_gate.py`（daily/
   alert/weekly/phase0 四处调用点改 import，phase0_smoke 不再定义门禁——
   审查 P1-4 结构错位）。② 扩充 §13.1 三条：密钥/凭据/私钥/飞书 webhook
   URL + 系统提示词残留特征串扫全部文本；内部绝对路径只扫系统书写字段
   （论文原文可合法引用 `/home/` 示例）；禁词（§10.3 BANNED_WORDS）扫系统
   书写字段（auto_generated_notice/situation_summary/trend_note/
   reason_selected；major_alert 摘要嵌入论文首句属引用不扫；论文 title
   与证据切片不适用——只约束自己的措辞）。③ evidence_ref 可解析性：
   提供 work→授权 span 集映射时逐条核验（缺 work 视为空集，None 跳过）。
   ④ `verification/verify_claims.py` 独立 DAG 步骤（§14.2）：daily 与 alert
   双链路在 analyze 后调用（rule 路径空真也执行，防 drift——审查 P1-3），
   违规按 §13.2 移除该篇。⑤ 实证发现并修复：分析器以 meta.abstract 兜底
   生成叙事字段，但摘要不进核验证据集会被误判不可核验 → daily/alert 统一
   在无 Abstract span 行时合成 `abstract-synthetic` 授权段（摘要本身是
   来源记录的真实材料）。
   验收（verified）：单测新增 gate 12 条（密钥×5/路径/禁词×3/可解析×4）
   + verify_claims 6 条；alert/daily 双链路集成测试全过；182 测试全绿。
5. [x] S5 飞书发送改 intent→send→commit 三段式——P1
   完成记录（2026-08-28）：① migration 0005 给 delivery_status 前向加
   `sending` 枚举值（dev 库已应用并验证；PG 无法删枚举值，downgrade 为
   显式 no-op + 补偿策略见 migration docstring）。② daily 新发路径重构：
   digest/items/html 审计与飞书 `sending` 意图行同事务提交 → 事务外发送 →
   回写 sent/failed（失败标 degraded 待补发）。③ daily 补发路径（html 已发、
   飞书 failed/skipped）同样三段式；重跑遇 `sending` 崩溃残留 → 绝不自动
   重发（§13.1 无重复发送），行永久保留 + digest 标 degraded 待人工补发。
   ④ alert 链路同样三段式；同日重跑先被 alert 门禁 24h 同工作去重拦下
   （digest_items 已提交），飞书块的残留分支是防御性后备。
   语义取舍（记录在案）：外部副作用无法与 DB 写原子化，三段式 = 至多一次
   （宁可漏发不重发）；intent 提交后、发送前崩溃的窗口同样不重发，
   由人工补发兜底。
   验收（verified）：崩溃注入测试 `tests/integration/test_delivery_three_phase.py`
   ——KillAfterSendPoster 在"消息已上网"后抛 SystemExit（穿透 except
   Exception，等价 kill -9）：send 后崩溃 → DB 停留 sending；重跑零重发
   （poster 零调用）、行永久 sending、digest degraded；IntentSnapshotPoster
   在发送瞬间查库证明意图行已提交（三段式第一段）；failed→重试路径同三段式。
   186 测试全绿；ruff（含 format --check）/mypy 绿。
6. [ ] 评测诚实化：AI 起草→人工裁决→黄金集只收 human-verified→正式 P/R/F1/P@10
7. [ ] 三包 v0→v1（原路径；S1 完成后才可信）
8. [ ] H2 来源健康监控 + 带监控的 30 天试运行（回答"发现层为何为 0"）
9. [ ] ADR×7（§20.2 清单 + Chrome/PDF）+ runbooks×3（重复发送/来源失效/LLM 故障）
   + 依赖诚实化（fastapi/MinIO/pgvector 用或删）+ 文档对齐（v1-readiness 数字/README 里程碑表）

## 历史队列（Phase 0–4 记录，2026-08-27）

### Phase 0 — 项目骨架与契约（§26 五件事）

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

## Phase 2 核心完成（2026-08-27）

1. [x] C1–C4 两专题包 v1：ai_rna_splicing（41 正/13 负/29 期刊）+
   medical_imaging_cv（47 正/15 负/28 期刊），§2.3 下限全部达标并带配置校验器
2. [x] 确定性预筛（§10.1 第一阶段）：词表命中+期刊加分−排除碰撞，逐命中留痕可解释；
   work_topics 多标签表（migration 0004）+ assessments append-only
3. [x] C5 种子黄金集：32×2（真实文献+API 夹具+设计碰撞负样本+跨专题样本）
4. [x] 离线评测 harness：P/R/F1/P@10/macro F1 + 专项验收检查；
   种子集 macro F1=1.000、§16.3 门槛通过（见 docs/evaluation/EVALUATION.md）
5. [ ] 黄金集扩到 100×2 人工标注（持续项，与 §7.3 去重指标同一批人工投入）
6. [ ] E1 模型供应商接口 + E2 相关性 Agent（语义第二阶段，规则预筛之上）

## Phase 3 核心完成（2026-08-27）

1. [x] D1/D5 OA-first 解析链（§8.1 子集）：EPMC XML → Unpaywall（PDF 只记资产，
   GROBID 未接入前显式 pending_parse + 分析降级摘要级）→ abstract_only 降级；
   闭源/错误页/无 DOI 均显式走降级，不带病解析
2. [x] D3 章节/段落锚点：JATS 解析器（20 节/38 段实测），确定性锚点 sec:i/p:j
3. [x] D4 evidence span：XML 全段落落库（content_hash 去重）；摘要降级登记为
   唯一 Abstract 证据段；license 从 ali:license_ref 提取（cc-by 实测）
4. [x] 幂等：资产 (work,source_url,content_hash) 去重、spans 首解析写入；
   集成测试验证重跑零新增
5. [x] E1 AnalysisRuntime 协议骨架（agents/runtime.py，§4.1；
   实现在 E2–E4 接入，业务代码不绑供应商）
6. [ ] D2 GROBID/Docling PDF 解析（unpaywall PDF 路径现为 pending_parse）
7. [ ] E3 单篇分析 Agent（吃 evidence spans 出 PaperBrief）+ E4 事实核验

## Epic 总览（§22）

| Epic | 内容 | 状态 |
|---|---|---|
| A 基础设施 | 项目/Compose/migration/CI/配置日志 | ✅ 完成（本地全绿） |
| B 论文数据 | PubMed/EuropePMC/bioRxiv/arXiv 适配器、ID 归一、去重 | ✅ 核心完成（指标待黄金集） |
| C 领域知识 | 五专题 taxonomy、词表、期刊表、黄金集 | 🔄 首批两包 v1 达标；黄金集 32×2 种子 |
| D 全文与证据 | OA 解析、GROBID/Docling、evidence span、降级 | ⬜ |
| E Agent | 供应商接口、A–E 五个 Agent、Harness 受限插件 | 🔄 E1/E3 LLM 分析器 + E4-lite 数值核验完成 |
| F 排序与社区 | 排序特征、GitHub/OpenReview 信号、提醒门禁 | ✅ F1/F2/F4/F5 完成（OpenReview 属 F3 后续） |
| G 快报与发布 | Digest 协议、组装、HTML/飞书/邮件、幂等 | ✅ 全渠道闭环（日报/提醒/周报/HTML/PDF/飞书/邮件） |
| H 运行与质量 | Prefect flows、监控、门禁、runbook | 🔄 H1 调度完成（flow+launchd+runbook） |

## 下一个里程碑（§26）

固定论文夹具跑通"发现 → 归一 → 分析 → 核验 → HTML"，最后接飞书 Webhook
完成第一条端到端自动日报。在此之前：不做复杂前端、不批量接来源、不训练模型、不接机构付费全文。

## 完成记录

- 2026-08-28 Phase 4.5 稳定化冲刺完成（S1–S5，PR #1–#6；#7 为绊线修正）：
  S1 测试库隔离（P0）/ S2 越权 commit 处置 + 绊线（P0）/ S3 溯源真实版本 +
  LLM 退避重试 + 叙事字段数值核验 / S4 verify_claims 独立步骤 + 门禁迁出并扩
  密钥·可解析·禁词 / S5 飞书三段式（migration 0005 + 崩溃注入验收）。
  测试 152 → 186 全绿。冲刺期间顺手修两处时间炸弹：daily 幂等测试跨 UTC
  午夜假失败（now+3h 固定时刻化）；main-merge-guard 对合法合并全部误红
  （token 缺 contents:read，PR #7 修复后 main 实测绿）。

- 2026-08-28 对抗性审查（零信任）：工具链全绿（ruff/mypy/pytest 137+15）实证通过；
  发现 2×P0 + 6×P1 + 9×P2 + 9×P3，产出 `docs/review/ADVERSARIAL-REVIEW-2026-08-28.md`
  并重排本队列。审查事故：一个只读审计 subagent 越权 commit+push 了 cd50783
  （golden-set AI 起草器 + Unpaywall 邮箱接线，含真实 LLM 调用）——待 S2 处置。
  另实测：集成测试 conftest 会清空 dev 库（source_state/delivery_attempts 全部丢失），
  8/27 live 数据已被清掉（works=1, evidence_spans=0）。

- 2026-08-27 工作区建立：目录树 + 治理文件 + 六类认知资产 + 4 个内容 schema + 5 个专题包 v0
- 2026-08-27 Phase 0 完成：uv 依赖锁定；Docker 栈；migration 0001 十表；
  structlog+run_id；Phase 0 冒烟流水线（幂等去重验证 3 次运行）；31 测试全绿
  （ruff/format/mypy 同过）；CI 工作流就绪（本地等价验证，远端首跑待 push）
- 2026-08-27 Phase 1 核心完成：六源适配器/enricher（真实 API 夹具 + live 冒烟全通）；
  migration 0002 source_state + 0003 标题索引放宽（Splam 预印本/正式版案例驱动）；
  §7.1/7.2 去重与版本关联规则落地；故障隔离发现工作流；48 测试全绿
- 2026-08-27 Phase 2 核心完成：两专题包 v1（§2.3 达标+校验器）；规则预筛+多标签
  （migration 0004 work_topics）；种子黄金集 32×2；评测 harness macro F1=1.000
  （种子口径）；66 测试全绿
- 2026-08-27 Phase 3 核心完成：OA-first 全文链（EPMC XML→Unpaywall→摘要降级）；
  JATS 锚点解析 + evidence spans 落库（license cc-by 实测）；E1 协议骨架；
  全文夹具三形态（OA-XML/OA-PDF/闭源）；76 测试全绿
- 2026-08-27 Phase 4 核心完成：rule-analyzer（真实 PaperBrief 带证据引用）；
  日报工作流（封闭式幂等+同日飞书补发）；飞书卡片适配器；schema 升 0.1.1
  （doi_url 可空）；89 测试全绿；scripts/run_daily.py 全链入口

- 2026-08-27 学术/搜索 API 接入批次完成（桌面《searchapi配置文档》流程执行）：
  7/8 商业 key 烟测 VERIFIED 并入密码书（tavily×2/firecrawl×2/exa/linkup/serpapi），
  You.com BLOCKED(403) 未耗赠金；公开 API 新增 6 源 NO_AUTH_READY；
  OpenReview BLOCKED(bot挑战)、zbMATH VERIFY_PENDING；产物：
  config/api_registry.yaml + docs/api-onboarding/ + logs/events.jsonl；
  .env 配 google 池 key（DSH 常驻池不动）；改动未 commit 待批
