# ARCHITECTURE.md — 系统架构（骨架 v0）

摘自设计文档 §3–§5、§14；以 `docs/design/` 原文为准，随实现同步更新。

## 流水线

来源适配器 → 候选论文事件 → 身份归一与去重 → 全文与证据获取 → 筛选/排序/分析
→ 机器核验与发布门禁 → 统一快报对象 → 飞书 / HTML / 邮件(PDF)

## 七条架构原则（§3.1）

1. 数据库是真相源，向量库不是（DOI、版本、许可、来源存关系数据库）
2. 内容与表现分离：Agent 输出领域结构化对象，不输出飞书 JSON 或最终 HTML
3. 来源可追溯：每条关键判断可回溯到元数据、摘要、全文片段或社区来源
4. 确定性优先：能用规则、API、数据库完成的不交给 Agent 猜
5. 模型可替换：业务代码依赖能力接口（AnalysisRuntime Protocol），不绑定供应商
6. 自动发布不等于无门禁
7. 失败应显式：禁止用生成内容填补缺失

## 技术栈（§4）

Python 3.12+ / FastAPI + Pydantic / Prefect 3 / PostgreSQL + pgvector / Redis（可选）/
MinIO(S3) / GROBID + Docling + PyMuPDF（+PaddleOCR/Tesseract 后备）/ Jinja2 /
Playwright 或 WeasyPrint / Docker Compose / OpenTelemetry + 结构化日志。

**DeepSeek Harness 定位**：可替换的受限分析节点（`AnalysisRuntime`），插件化做相关性/
分析/核验；不作为全局调度器——Prefect 管调度与重试，PostgreSQL 记进度，发布服务持有
飞书密钥；Harness 只读当前任务授权的材料并返回结构化结果（§4.1）。

## 工作流 DAG（§14）

- 高频发现流（每 2 小时）：discovery → normalize → dedup → prefilter → enrichment
  → fulltext → relevance → priority → major_alert_gate → publish_alert
- 每日快报流：select_window → exclude_reported → analyze_top → verify → assemble
  → quality_gate → publish_html → send_feishu
- 每周综述流 + 回补维护流（版本/撤稿/社区信号巡检）

## Agent 分工（§11）

A 相关性评审 / B 单篇分析 / C 事实核验 / D 周报综合 / E 语言编辑；
各 Agent 的权限边界与禁止项见原文 §11.1–§11.6。

## 待补充（Phase 0+）

组件图、部署图、关键时序图；Prefect flow 清单与重试策略落地（Epic H1）。
