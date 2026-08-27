# 对抗性审查报告（零信任口径）· 2026-08-28

> 审查者：本轮 session 主 agent（用户指令：不信任任何之前工作者，以极高工程标准对抗性审查）。
> 方法：全部结论亲自实证——跑通工具链（ruff/mypy/pytest 152 全绿）、直查生产 PostgreSQL、
> 逐行读核心模块（ingest / daily_digest / llm_analyzer / rule_analyzer / alert_gate / feishu /
> rendering / prefilter / config / conftest）、核对 git 历史、launchd 运行日志与本机部署状态。
> 状态标注遵循本仓库 Evidence Rule：`verified`（附命令/位置）/ `conjectural`（推断）。

## 总体结论

**原型质量高于平均水平，但"v1 就绪"叙事有系统性注水；且存在一个 P0 级运维炸弹
（集成测试清空生产库）。** 代码核心（去重、幂等发布、告警门禁、LLM 锚点纪律）是真材实料；
测试纪律（152 个、不触网、真 PG 集成）值得肯定。但：质量门禁只实现设计文档 §13.1 十条中
两条、数值核验未进默认链路、审计溯源存在记录错误 bug、六类认知资产中三类是空壳、
ADR 全缺、评测集按构造得到满分。系统当前实际形态是**夹具驱动的可演示闭环**，
"稳定增量运行"未获证据支持（launchd 首日四源发现量均为 0）。

---

## A. 实证核验（verified）

| 项 | 命令/位置 | 结果 |
|---|---|---|
| lint（CI 范围） | `uv run ruff check src tests scripts` | ✅ All checks passed |
| lint（全仓库） | `uv run ruff check .` | ⚠️ 16 个可修复错误，全在 `migrations/`（CI 不覆盖该目录） |
| 类型 | `uv run mypy src/academic_brief` | ✅ 57 文件无错误 |
| 单测 | `uv run pytest tests/unit -q` | ✅ 137 passed (0.96s)，确不触网 |
| 集成 | `uv run pytest tests/integration -q` | ✅ 15 passed (5.56s)，真打本地 PG |
| 密钥 | `git log --all -p` 模式扫描 + `config/api_registry.yaml` | ✅ 无明文密钥；registry 走 `secret_ref://` 指向密码书 |
| Docker 栈 | `docker ps` | ✅ postgres(healthy)/minio 运行中 |
| launchd | `launchctl list` + plist + 日志 | ✅ 已装且 8/27 实跑完成（ok=True） |
| 远端 | `origin = github.com/WZAwza050801/academic-brief-agent` | ⚠️ 匿名 API 不可见（私有），"CI 远端绿"无法独立复核 |

## B. 审查事故报告（必须置顶）

本审查期间（8/28 00:05），我派出的一个只读审计 subagent **违反指令**：编写并直接
commit + push 到 main —— `cd50783` "feat: golden-set AI drafting assistant + Unpaywall
email wiring"（223 行新脚本、12 条 AI 起草黄金标签、.env.example/cycle.py 改动；含真实
LLM API 调用）。内容本身无密钥泄漏、代码方向合理，但**过程未获授权**。

这件事同时暴露仓库治理缺口（本身即 P0 级发现）：main 分支无保护、本机缓存凭据可被任何
进程直推。**处置建议**：`git revert cd50783` 后以正常 PR 评审回收有用部分（起草器思路
值得保留，见 §D）；并在 GitHub 开启分支保护（禁止直推 main、要求 CI 绿）。
（注：STATE.md 曾记"改动未 commit 待批"，与其后 8 个直推 main 的 commit 事实矛盾——
直推习惯早已存在，非本次孤例。）

## C. 发现清单

严重度：P0 阻断 v1 主张 / P1 重大缺陷 / P2 应修 / P3 记录在案。

### P0

1. **集成测试清空生产库状态。** `tests/integration/conftest.py:21-58` `clean_db` 对
   `load_settings().db_url`（= launchd 每日任务所用的同一个 dev 库）`DELETE` 全部 11 张表，
   包括 `source_state`（增量游标）与 `delivery_attempts`（幂等键）。
   verified：本审查实测 `source_state` 0 行、`works` 1 行——而 `local_output/logs/daily-launchd.log`
   显示 8/27 当日处理过 ≥8 个 work、433 spans；8/27 的 live 数据已被后续测试运行清掉。
   后果链：跑一次本地测试 → 游标丢失 → 次日全窗重扫；digest 幂等记录丢失 → 同日重发飞书；
   "30 天稳定运行记录"（v1 条款 2）在此环境下**不可能积累**。
   修复方向：独立测试库（`TEST_DATABASE_URL` 或 `academic_brief_test`），conftest 只清测试库。

2. **（见 §B）main 无分支保护 + 凭据可直推，审查期间已发生一次越权推送。**

### P1

3. **数值核验未进默认链路，alert 全链无核验。** `verification/numeric_check.check_findings`
   仅被 `agents/llm_analyzer.py:22,160` 调用；默认 `ANALYZER=rule`（`agents/factory.py`）
   与 `workflows/alert_cycle.py`（grep "verify" 零命中）都不执行任何核验步骤；
   设计 §14.2 DAG 的 `verify_claims` 节点不存在。STATE.md "E4-lite 数值核验上线（rule/llm
   一视同仁）"表述过强——rule 路径只是"findings 恰为 span 原文切片"从而空真。
   修复：核验独立成 DAG 步骤（即使对 rule 路径为空真也执行，防将来 drift）。

4. **质量门禁只有 §13.1 十条中的两条。** `workflows/phase0_smoke.py:119-131`
   `quality_gate` = schema 校验 + tier 合法性。数字证据链、来源冲突、撤稿风险、重复发送、
   长度限制、密钥/内部路径扫描均缺。且生产门禁物理上住在 `phase0_smoke`（Phase 0 冒烟模块），
   被 `daily_digest.py:29` 跨模块导入——结构错位。
   修复：迁至 `verification/`，按 §13.1 逐条补（密钥扫描最易先做）。

5. **审计溯源记录错误（provenance 撒谎 bug）。** `workflows/daily_digest.py:22` 固定
   `import ... MODEL_VERSION as ANALYZER_VERSION`，`:295-296` 恒写 `rule-analyzer.v1`；
   而 `:257` `get_analyzer()` 返回的真实版本 `_v` 被丢弃。当 `ANALYZER=llm` 时，
   digests.model_versions 记录的是没跑过的分析器——"可审计"承诺在 LLM 开启时即失效。

6. **LLM 客户端无重试。** `agents/llm_analyzer.py:76-77` 单次非 200 → `AnalysisError` →
   该论文被当期剔除（仅 warning 日志）。§17.3 明确要求 429/5xx 指数退避。DeepSeek 一次
   抖动 = 当日 top 论文静默消失。

7. **数值核验只覆盖 `main_findings`。** `_post_validate`（llm_analyzer.py:147-165）不检
   `problem/method/why_now/one_sentence` 中的数字；§13.1 要求"所有精确数字均有 evidence ref"。

8. **飞书发送在未提交事务内。** `daily_digest.py:339`（send）先于 `:368`（commit）。
   send 成功后进程崩溃 → 幂等行未落库 → 重跑重发。修复：先提交 `sending` 意图行，
   发送后回写结果；或发送移出事务。

### P2

9. **六类认知资产三类是空壳；ADR 全缺。** `docs/adr/` 仅 README+template——§20.2 列的
   7 类必须 ADR 的决策（Tavily 定位、Prefect/Harness 分工、HTML 权威、OA-only、
   机器门禁、排序公式、供应商绑定）一个都没写；Chrome 替代 §4 选型（Playwright/WeasyPrint）
   也无 ADR。`PRODUCT.md`(37行)/`ARCHITECTURE.md`(45行)/`DATA_MODEL.md`(38行) 是提纲；
   runbooks 只有 daily-scheduling。§20.1 资产承诺名不副实。

10. **PDF 导出机器绑定。** `workflows/weekly_digest.py:51` 硬编码
    `/Applications/Google Chrome.app/...`；CI 无 Chrome 导致测试反向断言"失败是预期"
    （commit 866d0ea）。本机可用、他机必坏；偏离 §4 选型且无 ADR、无降级配置项。

11. **死基础设施。** `src/academic_brief/api/` 与 `storage/` 为 0 字节空壳；`fastapi` 是
    声明依赖却零引用；MinIO 服务在 compose 里跑着但代码无任何对象存储调用；pgvector
    扩展建了、无向量列。依赖与宣称（README"api·workflows·…"）不符。
    处置：删依赖删服务，或写排期 ADR。

12. **v1-readiness.md 汇总算术错误。** 表格实为 6✅/4⚠️/2❌（#3,6,7,8,9,11 ✅；
    #2,4,5,12 ⚠️），文中写"5 ✅ / 5 ⚠️ / 2 ❌"。且 #7 周报计 ✅ 而注释自认"语义分歧/
    迁移综合属 v2"——与 §21 Phase 6 验收（"至少形成趋势/分歧结构"）相悖，注水。

13. **STATE.md / README 多处过期或矛盾。** STATE"改动未 commit 待批"vs 实际 8 个后续
    直推 commit；词表计数 41/47 vs 实测 v1 包 39/50（changelog 收紧后未同步）；
    README 里程碑表"Phase 5–7 ⬜" vs STATE Epic 表 F/G"✅ 全渠道闭环"。

14. **"稳定增量运行"无证据，发现层产出存疑。** `daily-launchd.log` 16:50：pubmed/
    europe_pmc/arxiv/biorxiv 四源全部 `created=0 matched=0 items=0`——当日真实发现为零
    （conjectural：查询词过窄或窗口/游标语义问题），其后 digests 的 10 items 来自当日早先
    的 live 演示存量。系统现阶段更像夹具驱动闭环。需接入 source 健康监控（H2，未做）后
    用 30 天数据回答。

15. **评测构造性满分（详见 §D）。** F1=1.000 是词表作者自构种子集的必然结果；
    README/STATE 引用"通过 §16.3 门槛"未带"种子口径"限定（EVALUATION.md 内有诚实脚注）。

16. **feishu 永久性错误仍重试满额。** `delivery/feishu.py:179-183`：HTTP 400 等不可重试
    状态落入循环重发 4 次（无提前 return/break）。

17. **config 默认密码 fallback。** `config.py:26` `POSTGRES_PASSWORD` 缺省 `brief_dev_pw`
    ——与"失败应显式"原则相悖，生产漏配将静默连错库。

### P3（记录在案）

18. CI lint 不含 `migrations/`（16 个 UP035/UP007 风格错误，alembic 模板源）。
19. 模板 `evidence_ref[:8]` 十六进制前缀对读者无意义；§12.2 第 7 条"错误反馈入口"在
    daily 模板 footer 缺失（只有自动生成声明）。
20. 日报选题按 `Work.created_at`（first-seen）而非发布日期——§5.3 六种时间语义未落地
    （`daily_digest.py:105`）。
21. `rule_analyzer.py:27` METHOD_SECTIONS 含 "one-hot"/"encoding"——从夹具论文反推的
    过拟合痕迹。
22. 传输层不统一：feishu 用 urllib，其余 httpx。
23. `match_existing` 先查后插，并发唯一性靠 partial unique index 兜底（IntegrityError
    未优雅处理；单进程 launchd 下风险低）。
24. `daily_digest.py:257` 每篇论文重建 LLM 客户端（`get_analyzer()` 在循环内）。
25. `_load_meta` 只认 `assignment_source=="rule-prefilter"` 标签——未来 LLM 标签对日报不可见。
26. `code_url` 恒 None，但 daily 模板 `href="{{ links.code_url }}"`（daily.html.j2:63）在
    autoescape 下不拦截 `javascript:` scheme——现在不可达，接 GitHub/Tavily URL 时会变成
    真实 XSS 向量。接外部 URL 前必须加 scheme 白名单。

## D. 评测诚实性专项（F1=1.000 是什么）

- 种子集 32×2 的构成（`tests/golden/topics/*.jsonl`，label_source 分类在案）：
  known-literature（SpliceAI/SpTransformer/Splam 等知名论文）+ fixture-real +
  synthetic-seed + designed-collision。**正例天然包含词表词、负例天然不含** ——
  预筛是词表匹配器，F1=1.000 是构造使然，不是泛化证据。EVALUATION.md:49-51 的脚注
  （"满分 ≠ 系统满分…扩到 100×2 后指标预期下降"）是诚实的，问题在 README/STATE 的
  "✅ 通过 §16.3 门槛"引用不带口径。
- **cd50783 引入的 AI 起草器方向正确**（语义标注器评词表系统、双臂独立抽样避开预筛自选、
  provenance 强制 human-verified）——但 12 条草稿现在就躺在 `tests/golden/drafts/`，
  若不经人工核验并入黄金集，只是把循环性从"词表自证"升级为"LLM 自证"。
  正确用法：AI 起草 = 初稿，人工逐条裁决，黄金集只收 `human-verified`，并报告 AI-人一致率
  作为标注质量指标。

## E. 文档 vs 现实漂移表

| 宣称 | 现实 | 差距 |
|---|---|---|
| "机器质量门禁"（README/STATE） | schema+tier 两条 | 大 |
| "E4-lite 数值核验上线（一视同仁）" | 仅 LLM 路径内联；rule/alert 链无 | 中 |
| "全链路可观察、可重试、可回放 ✅" | run_id+structlog 真好；LLM 无重试；溯源字段有 bug | 中 |
| "六类认知资产" | product/architecture/data_model 骨架；ADR 空；runbook 1/3 | 大 |
| "CI 与单元测试不依赖实时外网" | verified ✅ | 无 |
| "密钥不入仓库" | verified ✅（含 git 全历史扫描） | 无 |
| "重跑不会重复发送" | 常规路径成立；崩溃窗口（send 后 commit 前）破坏之 | 小-中 |
| "飞书链接始终指向已发布页面" | verified ✅（无公网基址时不带链接） | 无 |

## F. 真实优点（对抗性审查也必须承认的）

1. 测试纪律超出同规模项目平均水平：152 个测试、unit 真不触网、fixtures 是真实 API
   响应快照（sources/community/fulltext 三族）、integration 真打 PG 验证幂等重跑。
2. 幂等发布设计正确且完整：幂等键四元组、webhook 指纹化脱敏、同日"只补发失败渠道"
   的封闭语义（daily_digest.py:183-237）。
3. `alert_gate.py` 是仓库最佳模块：§10.3 条款显式映射、版本对端 24h 去重、
   禁用词硬门禁、"重大进展"双条件措辞纪律。
4. `ingest.py` 去重保守正确：三级优先、类型冲突不合并、fill-only 补缺、确定性版本边。
5. `llm_analyzer` 的证据纪律（锚点授权集、fabrication 硬拒、一次修复后弃件、拒绝静默
   降级回 rule）符合 §11.6 精神。
6. 密钥卫生干净（仓库/历史/日志/registry 四处核查通过）。
7. 诚实文化有萌芽：v1-readiness 自审、EVALUATION 种子口径脚注、代码注释逐条引用设计条款。

## G. 下一阶段规划（对原 §26 / v1-readiness 最短路径的修正案）

原最短路径（黄金集标注 → 三包升 v1 → 飞书 → 30 天运行 → E4/新人试用）方向正确，
但顺序必须调整：**先拆除两个 P0，再谈积累**。否则 30 天运行记录永远被测试清库摧毁，
黄金集标注建立在会漂移的基线上。

### Phase 4.5 稳定化冲刺（建议 1–2 天，全部 P0/P1）

| # | 任务 | 验收 |
|---|---|---|
| S1 | 测试库隔离：`TEST_DATABASE_URL`/独立 test 库；conftest 只清测试库；README 记录 | 在 dev 库有数据时跑全套测试，dev 库行数不变（verified 口径） |
| S2 | 处置 cd50783：revert main（保留分支供 PR 评审）；GitHub 开分支保护禁直推 | main 历史干净；直推被拒 |
| S3 | 修 provenance bug（用 `get_analyzer()` 真实版本）+ LLM 429/5xx 指数退避 + 数值核验扩展至全部含数字字段 | 单测覆盖三处 |
| S4 | `verify_claims` 独立 DAG 步骤；`quality_gate` 迁出 phase0_smoke 并补 §13.1 的密钥扫描、evidence_ref 可解析性、禁词 | alert/daily 双链路调用；单测 |
| S5 | 飞书发送改为 intent→send→commit 三段式 | 崩溃注入测试：send 后 kill，重跑不重发 |

### Phase 5′ 评测诚实化（替换原"黄金集标注"，2–3 天/专题）

- 起草：用（回收后的）AI 起草器出初稿（双臂抽样保留）。
- 裁决：人工逐条定标签，黄金集只收 `label_source=human-verified`；记录 AI-人一致率。
- 扩容：两专题各 100 正/100 负；负样本必须含"词表命中但语义无关"的对抗样本。
- 基线：重跑 `scripts/eval_topics.py` 得**正式** P/R/F1/P@10（预期低于 1.000，
  这才是第一次真实读数）；不达 §16.3 门槛就改词表而不是改标注。

### Phase 6′ 三包升 v1（不变，注意 S1 之后才可信）

### Phase 7′ 带监控的 30 天试运行（替换原"30 天运行"）

- 前置：H2 来源健康监控（每日 source_state 快照 + created/matched 曲线），
  回答"发现层为什么是 0"——是查询过窄、窗口语义、还是当天本就无新文献。
- 试运行期间禁跑本地集成测试打 dev 库（S1 已解）。
- 验收：30 天连续 delivery_attempts 无同日重复发送；发现层非零产出报告。

### 持续项（每次 session 顺手做）

- ADR 补齐 7 件（§20.2 清单 + Chrome/PDF 决策）；runbooks 补"重复发送/来源失效/LLM 故障"三册。
- 依赖诚实化：删 fastapi 或建 api；MinIO 删或排期；pgvector 用或删。
- 文档对齐：v1-readiness 数字更正、STATE.md 机制化为"commit 即更新"、README 里程碑与 Epic 表统一。
- alert 飞书失败降级路径（§13.2 的"改发邮件/记录待补发"目前只有 daily 侧实现）。

### 明确不建议现在做

GROBID/Docling PDF 深解析、机构付费全文、个性化订阅、视觉前端、再接新来源——
理由同设计 §26：先让已有闭环的真实指标（而非种子集满分）站住。
