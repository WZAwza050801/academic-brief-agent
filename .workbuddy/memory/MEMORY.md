# 项目长期记忆 · academic-brief-agent

## 用户与协作方式

- 用户称呼：**安安**。
- 倾向更高操作权限、减少确认弹窗；但涉及对外不可逆操作（发邮件、公开发布、删除大量文件）仍需确认。
- 习惯：先要"把概念/选项讲清楚，我自己判断"，再要方案。汇报偏好：**图表优先**、结论先行、要点密集、直接给判断而非罗列选项。
- 常在语音输入后直接发长需求（识别误差多），需要先纠正其中的术语误解再作答。

## 项目定位（2026-09 决策后）

- 目标已从"维护自建工程"升级为 **多主题 × 多平台 × 零运维** 的学术快报能力。
- **Mac 已弃用，只有一台 Windows**（工作区 `D:\数学研究平台开发\academic-brief-agent`）。
  → `deploy/com.academic-brief.daily.plist`（launchd）与 `scripts/install_launchd.sh` **在本机永不触发**，属失效资产。
- 平台选型：**WorkBuddy 作主平台**（飞书/钉钉/企微/微信/QQ 全原生集成），Kimi Claw 仅作对照。

## 技术路线结论（2026-09-11 评审）

- **主线 = 方案 A：保留 Python 管线，只换调度层 + 数据库位置**（GitHub Actions + 云 Postgres）。
- **方案 B（平台托管 Agent）降级为对照实验**，同一飞书群跑 2 周比质量。
- 核心理由：项目护城河是**确定性**（六源适配 / 确定性去重 / 证据链核验 / 门禁 / 170 测试），
  方案 B 会把这一层换成"模型自觉"且**不可测量**（无黄金集验收、无版本溯源、无幻觉率）。

## 工程事实（可直接引用，已验证）

| 项 | 值 |
|---|---|
| 源码规模 | 6,600+ 行 Python（`src/academic_brief/`） |
| 测试 | 170 个测试（`def test_` 计数），34 个测试文件 |
| 模块规模 | workflows 2,561 / sources 1,384 / agents 548 / ranking 481 / verification 460 / normalization 384 / delivery 314 / fulltext 290 / evaluation 184 |
| 论文源 | 六源：arxiv / pubmed / europepmc / biorxiv / dblp / tavily（+ github_signals / s2_signals 信号源） |
| 专题包 | 7 个版本化 yaml（`configs/topics/`），如 `medical_imaging_cv.v1`（47 正词/15 负词/28 期刊） |
| 契约 | `schemas/`：work / paper-brief / digest / delivery-result 四个 JSON Schema |
| 投递 | 飞书自定义机器人 Webhook（`delivery/feishu.py`），已含卡片/限流退避/webhook 指纹化 |
| 存储 | PostgreSQL + pgvector + MinIO（Docker Compose），**数据库是真相源，不能无状态化** |
| 编排 | 已接 Prefect；runbook 明写"换 deployment + cron，业务代码零改动" |

## 关键未解问题

- **`STATE.md` 队列 #8「发现层为何为 0」仍未解决**（H2 来源健康监控 + 30 天试运行）。
  这是**双方共同最高风险**：若根因是检索源覆盖不足，换任何架构都会原样继承。**必须先修。**

## 平台事实（`unverified-source`，未端到端实测）

- 术语纠正：**不存在"Claw 与 Cloud 两个云端"**。Kimi 侧只有一个云端产品 = **Kimi Claw**（云端的 OpenClaw 托管实例）。OpenClaw 是开源项目名。
- **Kimi 云端定时任务 ≠ Kimi Claw**：前者免费档即有（2 个），结果是**Kimi 内通知**；外部渠道绑定是 **Claw** 的能力（¥199/月 + 每天约 0.6% 额度）。
  → **"每天推飞书"这个目标，Kimi 侧走的是 Claw 路线。**
- Kimi Claw 云主机**挂着不动也扣费**：每天 16:00 结算约 0.6% 额度，一个月约 18%，且**额度池共享**（挤占聊天/PPT/代码）。
- Kimi 定时任务**默认过期**：每天 +7 天 / 每周 +1 月 / 每月 +3 月（本地任务豁免）。
- **WorkBuddy 免费档即有云端定时任务**（官方称"自动任务"）；云端模式不额外收费；代价是读不到本地文件。
- WorkBuddy 资料库容量 5/10/20/50GB ↔ Kimi **40GB 是 Claw 工作区**（性质不同，不对标）；价格上真正对标的是 ¥199 ↔ ¥199。

## 工具与环境约定

- 生成图表：`scripts/gen_tech_review_charts.py`（matplotlib，输出 `docs/product/assets/`）。
  运行环境：`C:\Users\31168\.workbuddy\binaries\python\envs\default\Scripts\python.exe`（已装 matplotlib）。
- 图表配色**遵循中国市场惯例：红 = 优势/正向，绿 = 风险/负向**。
- 中文字体用 `Microsoft YaHei`，`fontweight="500"` 会回退到 400（无 500 字重，不影响可读性）。

## 文档索引

- `docs/product/TECH-PATH-REVIEW-2026-09-11.md`：路线调研、开源竞品、平台对比、会员门槛、概念澄清（§十一）
- `docs/product/TECH-DECISION-REPORT-2026-09-11.md` / `.html`：技术方案评审报告（含 9 张图表）
