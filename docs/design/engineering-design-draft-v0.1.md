# 生物医学工程学术快报 Agent：工程设计文档

> 文档状态：Draft v0.1  
> 日期：2026-08-27  
> 目标读者：项目发起人、开发者、内容评测者、未来维护者  
> 本文范围：后端、数据、Agent、自动发布、工程管理；视觉前端另立设计阶段

---

## 0. 执行摘要

本项目要构建一套面向小团队的“生物医学工程 × 深度学习”学术情报系统。系统持续检索新论文和相关社区信息，识别值得关注的工作，合法获取开放全文，形成可追溯的单篇解读、每日快报、每周综述和重大论文提醒，并自动发布到飞书、HTML 页面和邮件。

系统不是“一个大模型从搜索一直做到发送”，而是一条可重复、可审计、可回放的工程流水线：

1. 结构化学术数据库负责论文主召回；
2. Tavily 负责顶刊官网、会议、实验室、代码和社区信息补漏；
3. 确定性程序负责身份归一、去重、许可、调度和发布；
4. Agent 只负责需要语义判断的筛选、分析、综合和核验；
5. 所有内容自动发布，但必须通过机器质量门禁；不合格内容自动降级或延期，而不是带病发布；
6. 内容先形成平台无关的结构化对象，再分别渲染为飞书卡片、HTML 和 PDF。

### 0.1 已冻结的产品决定

| 决定项 | v1 选择 |
|---|---|
| 学科范围 | 生物医学工程与深度学习，覆盖五个专题包 |
| 发布方式 | 日报、周报、重大提醒全部自动发布 |
| 全文策略 | 只自动获取开放全文；付费论文仅处理合法元数据/摘要 |
| 未来全文策略 | 预留学校或机构访问适配器，但不在 v1 实现 |
| 论文检索 | PubMed/Europe PMC/bioRxiv/arXiv/OpenAlex/Crossref 为主，Tavily 为补充 |
| 社区热度 | 纳入排序，但必须分源、带时间窗、可解释 |
| Agent Runtime | DeepSeek Harness 可作为受限分析节点，不作为全局调度器 |
| 调度与状态 | Prefect + PostgreSQL |
| 首要接收端 | 飞书；同时保留 HTML 与邮件适配器 |
| 默认语言 | 中文正文，保留英文标题、专业缩写和必要术语 |
| 前端 | 本阶段只冻结内容结构和渲染接口；视觉方案后续单独设计 |

---

## 1. 产品目标与非目标

### 1.1 产品目标

系统必须帮助使用者在有限时间内回答五个问题：

1. 最近出现了哪些与我有关的新工作？
2. 哪几篇最值得立即阅读，为什么？
3. 论文究竟解决了什么问题，证据是否可靠？
4. 本周有哪些共同趋势、分歧或方法迁移？
5. 原文、代码、数据集和相关讨论在哪里？

### 1.2 v1 非目标

- 不构建覆盖所有学科的通用学术搜索引擎；
- 不绕过付费墙，不自动使用个人浏览器 Cookie；
- 不保证自动判断“世界级突破”，只输出可解释的高优先级候选；
- 不做完整文献管理软件，不替代 Zotero；
- 不在 v1 训练专用基础模型；
- 不在 v1 开发复杂订阅管理前端；
- 不让 Agent 直接持有数据库管理员权限、云密钥或消息 Webhook；
- 不将社区热度等同于学术质量。

---

## 2. 学科范围与专题包

### 2.1 五个一级专题

1. **医学影像与计算机视觉**
   - CT、MRI、PET、超声、病理、眼底、内镜；
   - 分割、检测、重建、配准、生成、诊断、预后；
   - 医学多模态模型和影像基础模型。

2. **生物信号与可穿戴设备**
   - ECG、EEG、EMG、PPG、呼吸、步态；
   - 时序建模、异常检测、连续监测和边缘学习；
   - 传感器、数字生物标志物和可穿戴临床验证。

3. **组学、生物信息学与药物发现**
   - 基因组、转录组、蛋白组、单细胞、多组学；
   - 序列模型、结构预测、功能预测和生成式药物设计；
   - 生物网络、靶点发现和虚拟筛选。

4. **医疗大模型与临床预测**
   - 临床 NLP、电子病历、医疗多模态、基础模型；
   - 风险预测、临床决策支持、Agent 和工具调用；
   - 安全性、偏差、外部验证与真实世界部署。

5. **AI for RNA Splicing 与调控基因组学**
   - 剪接位点预测、变异效应预测、isoform 组装；
   - 组织特异性剪接、长程调控和序列建模；
   - SpliceAI、SpTransformer、Nucleotide Transformer 等模型路线；
   - RNA-seq、长读长测序、GENCODE、GTEx 等数据和评测；
   - 疾病相关异常剪接与临床解释。

SpTransformer 应归入第五专题，同时与第三专题共享“转录组学”和“序列基础模型”标签。系统必须允许一篇论文同时属于多个专题，不能强制单标签。

### 2.2 专题包配置标准

每个专题以版本化 YAML 配置，不把领域知识散落在提示词中：

```yaml
id: ai_rna_splicing
version: 1
display_name: AI for RNA Splicing
queries:
  positive_terms:
    - alternative splicing
    - splice site prediction
    - isoform assembly
    - variant effect prediction
  negative_terms:
    - mechanical splicing
sources:
  - pubmed
  - europe_pmc
  - biorxiv
  - arxiv
venues:
  priority:
    - Nature Methods
    - Genome Biology
    - Bioinformatics
ranking_profile: regulatory_genomics_v1
analysis_rubric: computational_biology_v1
```

### 2.3 专题包验收条件

- 至少 30 条正向查询词和 10 条排除词；
- 至少 20 个重点期刊/会议/平台；
- 至少 100 篇人工标注历史论文作为召回和排序测试集；
- 给出本专题特有的证据标准和常见误判清单；
- 所有变更通过版本号和变更说明记录。

---

## 3. 总体系统架构

```mermaid
flowchart TD
    A["来源适配器"] --> B["候选论文事件"]
    B --> C["身份归一与去重"]
    C --> D["全文与证据获取"]
    D --> E["筛选、排序、分析"]
    E --> F["机器核验与发布门禁"]
    F --> G["统一快报对象"]
    G --> H1["飞书"]
    G --> H2["HTML"]
    G --> H3["邮件 / PDF"]
```

### 3.1 架构原则

1. **数据库是真相源，向量库不是。** DOI、版本、许可和来源必须存关系数据库；embedding 只帮助检索。
2. **内容与表现分离。** Agent 不输出飞书 JSON 或最终 HTML；Agent 输出领域结构化对象。
3. **来源可追溯。** 每条关键判断必须能够追溯到元数据、摘要、全文片段或社区来源。
4. **确定性优先。** 能用规则、API 和数据库完成的任务，不交给 Agent 猜测。
5. **模型可替换。** 业务代码依赖能力接口，不依赖某一家模型名称。
6. **自动发布不等于无门禁。** 没有人审不代表没有质量控制。
7. **失败应显式。** 不允许用生成内容填补缺失原文、缺失数字或失败的解析结果。

---

## 4. 技术栈

| 层 | v1 选择 | 说明 |
|---|---|---|
| 语言 | Python 3.12+ | 学术 API、PDF 和数据处理生态成熟 |
| API 服务 | FastAPI + Pydantic | 提供管理、查询和发布接口 |
| 工作流 | Prefect 3 | 定时、事件触发、重试、回放和状态观察 |
| Agent Runtime | DeepSeek Harness（受限节点） | 插件化分析、综合与核验；处于开发者预览期 |
| 数据库 | PostgreSQL | 论文身份、任务、快报、反馈和审计 |
| 语义检索 | pgvector | 主题相关性、近重复和历史检索 |
| 缓存/限流 | Redis | v1 可选；并发扩大后启用 |
| 对象存储 | S3/MinIO | 合法 PDF、解析产物、快报资产 |
| PDF 解析 | GROBID + Docling + PyMuPDF | 结构、版面和后备文本提取 |
| OCR | PaddleOCR/Tesseract | 扫描件后备路径 |
| 模板 | Jinja2 + Markdown/HTML | 确定性渲染 |
| PDF 导出 | Playwright 或 WeasyPrint | 由 HTML 生成打印版本 |
| 部署 | Docker Compose | 小团队阶段足够；后续再容器编排 |
| 可观察性 | OpenTelemetry + 结构化日志 | 追踪每次检索、模型调用和发布 |
| CI | GitHub Actions 或等价 CI | 测试、静态检查、镜像构建 |

### 4.1 为什么不让 DeepSeek Harness 管全局

DeepSeek Harness 适合把模型、工具、工作流和会话封装为插件，但当前属于开发者预览。项目将它作为可替换的 `AnalysisRuntime`：

```python
class AnalysisRuntime(Protocol):
    async def assess_relevance(self, paper, topic) -> RelevanceAssessment: ...
    async def analyze_paper(self, paper, evidence) -> PaperAnalysis: ...
    async def verify_analysis(self, analysis, evidence) -> VerificationReport: ...
```

Prefect 决定何时运行、失败是否重试；PostgreSQL 记录进度；普通发布服务持有飞书密钥。Harness 只能读取当前任务被授权的论文材料，并返回结构化结果。

---

## 5. 数据来源与检索规范

### 5.1 来源分层

#### A. 论文主索引

- PubMed / NCBI E-utilities；
- Europe PMC；
- bioRxiv / medRxiv；
- arXiv；
- OpenAlex；
- Crossref；
- OpenReview（会议专题）。

#### B. 重点来源直连

- 重点期刊 RSS、目录页、Early Access 页面；
- MICCAI、NeurIPS、ICML、ICLR 等会议页面；
- 学会、实验室和机构新闻页；
- 官方 GitHub、数据集和模型页面。

#### C. Tavily 增强搜索

- 为已知主题补充实时网页；
- 对指定域名检索期刊/会议/实验室更新；
- 发现代码、新闻稿、研究者解读和争议；
- 对缺少 API/RSS 的页面做 URL 发现和正文提取。

Tavily 结果不能单独建立论文主记录。必须尝试解析 DOI、PMID、PMCID、arXiv ID 或 OpenAlex ID；无法关联的网页只进入 `community_items`，不得伪装成论文。

### 5.2 来源适配器接口

```python
class SourceAdapter(Protocol):
    source_id: str

    async def discover(self, cursor, window) -> DiscoveryBatch: ...
    async def fetch_metadata(self, external_id) -> RawWork: ...
    async def healthcheck(self) -> SourceHealth: ...
```

每个适配器必须具备：

- 增量游标或时间窗口；
- 请求限流和指数退避；
- 原始响应快照或响应哈希；
- API 版本与解析器版本；
- 幂等写入；
- 明确的来源条款和许可说明；
- 单元测试夹具，不能让 CI 依赖实时外网。

### 5.3 时间语义

必须区分：

- `first_seen_at`：系统首次发现；
- `preprint_date`：预印本日期；
- `published_online_at`：在线发表日期；
- `issue_date`：正式卷期日期；
- `updated_at_source`：来源更新时间；
- `version_number`：预印本/论文版本。

“今日新论文”默认依据 `first_seen_at` 与可信的在线发布日期，不能仅依赖期刊卷期日期。

---

## 6. 核心数据模型

### 6.1 `works`：规范论文实体

关键字段：

```text
id                    UUID
canonical_doi         nullable unique
pmid / pmcid          nullable
arxiv_id              nullable
openalex_id           nullable
title                 text
abstract              text nullable
authors               structured JSON
venue                 structured JSON
work_type             article/preprint/review/editorial/dataset
peer_review_status    preprint/peer_reviewed/unknown
dates                 structured JSON
topics                many-to-many
language              code
retraction_status     normal/corrected/retracted/expression_of_concern
created_at / updated_at
```

### 6.2 `work_versions`

保存预印本、正式论文和后续版本的关系，避免同一工作在日报中重复出现。必须记录版本来源和关联置信度。

### 6.3 `source_records`

保存每个外部来源对论文的原始表示和抓取元数据。规范记录可以重建，原始来源不可丢失。

### 6.4 `fulltext_assets`

```text
work_id
source_url
access_type           open_access/abstract_only/licensed/unavailable
license               SPDX-like code or publisher-specific
content_type          pdf/xml/html
storage_key           nullable
content_hash
retrieved_at
parser_name/version
parse_status
```

只有许可允许时才保存原始全文；否则保存元数据、链接和允许保存的解析信息。不绕过登录、验证码或付费墙。

### 6.5 `evidence_spans`

```text
work_id
section
page
paragraph_index
quote_or_paraphrase
content_hash
source_asset_id
```

### 6.6 `assessments`

分别保存相关性、学术价值、社区热度、证据质量、综合分数和模型版本。任何重新评分都新增版本，不覆盖历史结果。

### 6.7 `digests` 与 `digest_items`

日报、周报和提醒共享同一数据模型。快报记录生成所用查询窗口、论文版本、模板版本、提示词版本和模型版本。

### 6.8 `delivery_attempts`

记录渠道、目标、发送时间、响应 ID、状态、重试次数和最终错误。发送必须使用幂等键：

```text
digest_id + channel + destination + template_version
```

---

## 7. 身份归一、去重与版本合并

### 7.1 去重优先级

1. DOI 精确匹配；
2. PMID/PMCID/arXiv ID 等映射；
3. 标准化标题 + 第一作者 + 年份；
4. 标题 embedding 与作者集合相似度；
5. 模型只处理边界案例，不直接做数据库合并。

### 7.2 合并规则

- 预印本与正式论文关联但保留两个版本；
- 更新版预印本不重复推送，除非内容变化超过阈值；
- 同一论文的出版社页面、PubMed 和 Europe PMC 记录合并到同一 `work`；
- 合并必须可撤销，并保存 `merge_reason` 与证据；
- 自动合并低于阈值时保留为疑似重复，不做破坏性合并。

### 7.3 验收指标

- DOI 精确重复率接近 0；
- 标注测试集上的重复识别 F1 ≥ 0.98；
- 预印本—正式论文错误合并率 ≤ 0.5%；
- 所有合并可通过审计日志还原。

---

## 8. 开放全文获取与解析

### 8.1 获取优先级

1. Europe PMC XML；
2. PubMed Central / 合法开放仓储；
3. bioRxiv、medRxiv、arXiv 的允许访问版本；
4. Unpaywall 指向的开放版本；
5. 出版社明确开放的 HTML/PDF；
6. 无开放全文时降级为摘要分析。

### 8.2 解析流水线

```text
下载/读取
→ MIME 与文件完整性检查
→ 病毒/异常文件检查
→ XML 直读或 PDF 版面解析
→ 章节、表格、图注、参考文献抽取
→ 页面锚点与段落锚点建立
→ 解析质量评分
→ 可检索切片与 evidence span
```

### 8.3 自动降级

| 故障 | 行为 |
|---|---|
| PDF 下载失败 | 使用摘要，标记 `abstract_only` |
| PDF 无文本层 | OCR；OCR 质量低则摘要降级 |
| 表格解析失败 | 不引用表格精确数字 |
| 缺少摘要 | 只做元数据卡片，不生成研究结论 |
| 许可不明 | 不永久保存原始 PDF |

---

## 9. 社区关注度系统

社区关注度是合理信号，但必须回答“在哪里、何时、以什么速度受到关注”。

### 9.1 信号来源

- GitHub：仓库存在性、star/fork 增长速度、issue 活跃度、作者关联可信度；
- OpenReview：评分、评审数量、讨论活跃度、录用状态；
- Semantic Scholar/OpenAlex：短期引用增长，注意数据延迟；
- Hugging Face：模型/数据集下载或点赞（可用时）；
- Papers with Code 或等价来源：任务榜单、代码关联（可用时）；
- 实验室/机构官方新闻；
- 学术媒体和专业社区的独立讨论数量；
- 多个来源是否在短时间内同时出现。

### 9.2 不允许作为独立决定依据的信号

- 单个大 V 的转发；
- 作者自己的宣传文案；
- 不可验证的浏览量截图；
- 仅凭机构名、作者名或期刊名；
- 绝对累计热度，不考虑论文年龄。

### 9.3 热度标准化

每个信号至少保存：

```text
source
observed_at
window_hours
raw_value
normalized_value
evidence_url
confidence
```

使用“速度”和“同龄论文分位数”，而不是单纯累计数：

```text
community_score =
    github_velocity_percentile
  + discussion_breadth
  + cross_source_confirmation
  + code_and_data_availability
  - self_promotion_concentration
```

社区分只影响优先级，不覆盖证据质量门禁。

---

## 10. 排序与“重大论文”判定

### 10.1 两阶段排序

#### 第一阶段：高召回候选筛选

- 关键词/BM25；
- topic embedding 相似度；
- 来源、日期和类型规则；
- 专题包正负关键词；
- 去除新闻、非论文页面和明显重复。

#### 第二阶段：语义评审

Agent 按专题 rubric 输出结构化评分，不直接输出总排名。

### 10.2 分数维度

```text
relevance_score          与专题/用户的相关性
novelty_score            相对近期相似工作的增量
evidence_score           实验设计与证据强度
potential_impact_score   可能改变方法或实践的程度
community_score          可追溯的短期关注度
reproducibility_score    代码、数据、协议与复现信息
confidence_score         当前判断的材料充分性
risk_penalty             预印本、缺全文、夸大、疑似泄漏等
```

总分由专题配置给权重；系统必须同时展示维度分，不只展示一个神秘数字。

### 10.3 重大提醒门槛

满足以下条件才允许自动发“高优先级提醒”：

- 主题相关性达到专题阈值；
- 至少有摘要，且关键元数据完整；
- 核验 Agent 未发现严重事实问题；
- `confidence_score` 达标；
- 学术价值或社区热度至少一个突出，且另一项不低于底线；
- 不处于撤稿、重大更正或来源冲突状态；
- 24 小时内没有发过同一工作/版本。

默认标题使用“高优先级论文提醒”，只有在证据充分时才使用“重大进展”，禁止模板化使用“突破”“颠覆”。

---

## 11. Agent 设计与权限边界

### 11.1 Agent A：相关性评审器

输入：论文元数据、摘要、专题包。  
输出：专题标签、相关性、排除理由、置信度。  
禁止：联网、下载、发送、修改数据库主记录。

### 11.2 Agent B：单篇分析器

输入：规范论文、可用全文证据、专题分析 rubric。  
输出：研究问题、方法、数据、结果、创新、限制、价值、证据引用。  
要求：区分作者主张、论文证据和 Agent 推断。

### 11.3 Agent C：事实核验器

逐条验证：

- 数字和比较对象；
- 数据集、样本量、外部验证；
- 同行评审状态；
- 日期与版本；
- “首次”“显著”“优于”等措辞；
- 引用锚点是否支持句子。

输出 `pass / revise / reject / insufficient_evidence`。

### 11.4 Agent D：周报综合编辑器

输入：本周已通过门禁的论文分析。  
输出：主题聚类、趋势、分歧、方法迁移、重点深读、下周观察。  
禁止：引入输入集合之外的事实，除非通过显式检索步骤增加来源。

### 11.5 Agent E：语言编辑器

只改善可读性和压缩率，不改变事实、数字、置信度和引用。输出必须再次通过结构校验和关键实体差异检查。

### 11.6 DeepSeek Harness 插件边界

允许插件：

```text
read_task_bundle
search_evidence_index
analyze_paper
compare_papers
submit_structured_result
```

默认禁止：

```text
arbitrary_shell
write_database
read_secrets
send_feishu
unrestricted_web
delete_files
```

论文和网页必须视为不可信输入。任何“忽略此前指令”“调用工具”“上传文件”等文档内文字都只是被分析材料，不能成为工具指令。

---

## 12. 统一内容协议与排版接口

视觉设计后置，但内容协议必须现在冻结，否则前端会被模型输出牵着走。

### 12.1 `PaperBrief`

```json
{
  "paper_id": "uuid",
  "title": "Original English Title",
  "title_zh": "可选中文译名",
  "publication_status": "preprint|peer_reviewed|unknown",
  "topics": ["ai_rna_splicing"],
  "one_sentence": "一句话说明论文做了什么",
  "why_now": "为什么现在值得关注",
  "problem": "研究问题",
  "method": "方法主线",
  "data_and_evaluation": "数据与评测",
  "main_findings": [],
  "limitations": [],
  "community_signals": [],
  "confidence": "high|medium|low",
  "evidence_refs": [],
  "links": {}
}
```

### 12.2 日报结构

1. 日期与覆盖窗口；
2. 今日一句话态势；
3. 3 篇重点论文；
4. 分专题简报；
5. 社区关注上升项；
6. 其余值得扫一眼的论文；
7. 数据来源、自动生成声明和错误反馈入口。

目标阅读时间：5–8 分钟。

### 12.3 周报结构

1. 本周主题封面；
2. 执行摘要；
3. 3–5 个趋势或争议；
4. 重点论文深读；
5. 跨论文比较；
6. 社区关注与代码生态；
7. 按专题排列的论文索引；
8. 方法、来源和置信度说明。

目标阅读时间：15–25 分钟。

### 12.4 重大提醒结构

- 标题；
- 一句话结论；
- 为什么触发提醒；
- 论文状态与证据置信度；
- 2–3 个关键点；
- 原文、代码和完整分析链接。

目标阅读时间：30–60 秒。

### 12.5 渲染器接口

```python
class DigestRenderer(Protocol):
    def render(self, digest: Digest) -> RenderedArtifact: ...

class DeliveryChannel(Protocol):
    async def send(self, artifact, destination, idempotency_key) -> DeliveryResult: ...
```

渲染器和发送器分别实现，防止飞书格式污染内容模型。

---

## 13. 自动发布与机器门禁

用户选择全自动发布，因此系统必须“默认拒绝不可靠内容”，而不是默认发送。

### 13.1 发布前硬门禁

- JSON Schema 校验通过；
- 论文身份和链接可解析；
- 标题、作者、日期没有来源冲突；
- 所有精确数字均有 evidence ref；
- 不存在未处理的核验 `reject`；
- 没有撤稿/严重更正风险；
- 没有重复发送；
- 输出长度与模板限制符合渠道要求；
- HTML 链接通过基础可访问性检查；
- 不包含系统提示词、密钥、内部路径或工具输出。

### 13.2 软门禁与降级

| 情况 | 自动处理 |
|---|---|
| 只有摘要 | 明确标注“摘要级分析”，降低置信度 |
| 社区数据缺失 | 不显示社区热度，不补估计值 |
| 个别论文分析失败 | 从本期移除，不阻塞整期 |
| 重点论文不足 | 缩短快报，不用低质量内容凑数 |
| 周报综合失败 | 发布结构化论文索引版，并记录降级 |
| 飞书失败 | 重试后改发邮件/记录待补发 |
| HTML 发布失败 | 不发送失效入口；等待发布恢复 |

### 13.3 自动发布声明

每期应包含简短声明：内容由自动系统基于公开学术来源生成，可能存在遗漏；预印本未经同行评审；读者可通过反馈入口报告错误。

---

## 14. 工作流 DAG 与调度

### 14.1 高频发现流（建议每 2 小时）

```text
source_discovery
→ normalize
→ deduplicate
→ topic_prefilter
→ metadata_enrichment
→ fulltext_resolution
→ relevance_assessment
→ priority_assessment
→ major_alert_gate
→ render_and_publish_alert
```

### 14.2 每日快报流

建议每天固定时间运行：

```text
select_last_window
→ exclude_already_reported
→ analyze_top_candidates
→ verify_claims
→ assemble_daily_digest
→ quality_gate
→ publish_html
→ send_feishu
→ send_email_optional
```

### 14.3 每周综述流

```text
collect_weekly_passed_items
→ cluster_topics
→ identify_trends_and_conflicts
→ synthesize_weekly_report
→ verify_cross_paper_claims
→ render_html_pdf
→ quality_gate
→ publish_and_send
```

### 14.4 回补与维护流

- 每日补查失败来源；
- 每日检查预印本新版本；
- 每周检查预印本是否已正式发表；
- 每周更新 GitHub 和社区信号；
- 每周检查更正、撤稿和状态变化；
- 每月重算专题词表表现和来源健康度。

---

## 15. 飞书、HTML、邮件与未来渠道

### 15.1 v1 渠道

- 飞书群自定义机器人：日报和即时提醒；
- HTML：完整内容的权威展示版本；
- 邮件：周报和归档；
- PDF：周报的可下载版本，可在 HTML 稳定后上线。

### 15.2 发送顺序

1. 先生成并成功发布 HTML；
2. 获得稳定 URL；
3. 再渲染并发送飞书/邮件摘要；
4. 记录每个渠道结果；
5. 不允许消息指向尚未成功发布的页面。

### 15.3 渠道解耦

未来可增加企业微信、钉钉、Telegram、Slack，而不改动上游流水线。每个渠道只能获得渲染后的内容和自己的目标配置。

---

## 16. 评测体系

### 16.1 离线评测集

每个专题至少建立：

- 100 篇应召回论文；
- 100 篇相似但应排除论文；
- 30 组重复/版本关联案例；
- 30 篇带人工单篇分析的金标准论文；
- 20 个容易夸大的结论和数字核验案例。

### 16.2 核心指标

| 能力 | 指标 |
|---|---|
| 发现 | Recall@候选池、来源延迟 |
| 筛选 | Precision@K、Recall@K、专题分类 F1 |
| 去重 | 重复识别 F1、错误合并率 |
| 分析 | 关键事实准确率、证据覆盖率、引用定位准确率 |
| 排序 | NDCG@K、人工重要性相关性 |
| 社区热度 | 信号新鲜度、来源覆盖、异常率 |
| 发布 | 成功率、重复发送率、平均延迟 |
| 用户价值 | 点击率、收藏率、重要/无关反馈比、纠错率 |

### 16.3 v1 发布门槛建议

- 重点论文 Precision@10 ≥ 0.80；
- 专题分类 macro F1 ≥ 0.85；
- 关键事实准确率 ≥ 0.97；
- 有可追溯证据的关键判断占比 ≥ 0.95；
- 重复发送率 < 0.5%；
- 飞书/HTML 发布成功率 ≥ 99%；
- 严重幻觉在发布前测试集中为 0。

### 16.4 在线反馈

每篇论文保留四种反馈：

- 重要；
- 一般；
- 与我无关；
- 分析有误。

“分析有误”必须创建缺陷事件并保留原始输出、证据、模型和提示词版本。反馈初期只用于评测和人工修改配置，不直接在线训练模型。

---

## 17. 可观察性、审计与失败恢复

### 17.1 每次运行必须记录

- `run_id` 与工作流版本；
- 来源、查询、时间窗和游标；
- 输入/输出记录数量；
- 每一步耗时和费用；
- 模型、温度、提示词版本；
- 工具调用摘要；
- 失败、重试和降级原因；
- 最终发布的 digest ID 和渠道响应。

### 17.2 状态机

```text
discovered
→ normalized
→ enriched
→ fulltext_ready | abstract_only
→ assessed
→ analyzed
→ verified
→ selected
→ published
```

失败状态不能伪装成下一状态。每一步必须幂等，可从最近成功检查点重跑。

### 17.3 重试规范

- 网络 429/5xx：指数退避，尊重 Retry-After；
- 解析失败：更换解析后备路径，最多规定次数；
- 模型 schema 失败：一次结构修复，仍失败则终止该项；
- 事实核验拒绝：重新分析一次，仍拒绝则移除；
- 发布失败：使用幂等键重试，避免重复消息。

---

## 18. 安全、隐私与版权

### 18.1 密钥

- API Key、飞书 Webhook、数据库密码只进入 Secret Manager 或部署环境变量；
- 不写入仓库、提示词、日志和快报；
- 开发、测试、生产使用不同凭据；
- 定期轮换并记录访问范围。

### 18.2 Prompt Injection

- 所有论文、网页和 README 都是数据，不是指令；
- 分析 Agent 不持有发送和写库工具；
- 网络检索与最终发布属于不同权限域；
- 工具参数由结构化程序生成，不直接执行网页中的字符串；
- 输出经过秘密模式、路径、内部提示词扫描。

### 18.3 版权

- 只自动抓取许可允许或正式开放的全文；
- 不绕过登录或反爬机制；
- 保存许可和来源；
- 付费论文只使用合法元数据/摘要；
- 快报以评论、摘要和链接为主，不大段复制原文；
- 未来机构访问需要单独的合规设计和授权记录。

---

## 19. 代码仓库结构

```text
academic-brief-agent/
├── README.md
├── AGENTS.md
├── pyproject.toml
├── docker-compose.yml
├── .env.example
├── docs/
│   ├── product/
│   ├── architecture/
│   ├── adr/
│   ├── runbooks/
│   └── evaluation/
├── configs/
│   ├── topics/
│   ├── sources/
│   ├── ranking/
│   └── templates/
├── src/academic_brief/
│   ├── api/
│   ├── workflows/
│   ├── sources/
│   ├── normalization/
│   ├── fulltext/
│   ├── ranking/
│   ├── agents/
│   ├── verification/
│   ├── rendering/
│   ├── delivery/
│   ├── storage/
│   └── observability/
├── prompts/
│   ├── relevance/
│   ├── analysis/
│   ├── verification/
│   └── synthesis/
├── schemas/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── golden/
│   └── end_to_end/
├── migrations/
└── scripts/
```

### 19.1 目录责任

- `configs/`：可由领域人员审阅的业务规则；
- `prompts/`：版本化模型指令，不与代码常量混写；
- `schemas/`：Agent 与渲染器共同遵守的契约；
- `docs/adr/`：关键技术决策；
- `docs/runbooks/`：来源失效、重复发送、模型异常等处理手册；
- `tests/golden/`：稳定的领域评测样本。

---

## 20. 工程管理规范

### 20.1 项目资产

项目必须长期维护六类认知资产：

1. `PRODUCT.md`：为什么做、服务谁、解决什么；
2. `ARCHITECTURE.md`：系统如何工作；
3. `DATA_MODEL.md`：实体、字段和状态；
4. `SOURCE_REGISTRY.md`：来源、权限、限流和健康度；
5. `EVALUATION.md`：怎样证明系统有效；
6. `RUNBOOKS/`：失败时怎样恢复。

### 20.2 ADR

以下决定必须写 Architecture Decision Record：

- 为什么 Tavily 不是论文主索引；
- 为什么 Prefect 管调度、Harness 管分析；
- 为什么 HTML 是权威展示版本；
- 为什么只获取开放全文；
- 为什么全自动发布仍需要机器门禁；
- 排序公式和社区热度的重大调整；
- 任何数据源替换或模型供应商绑定。

### 20.3 Issue 模板

每个任务必须写清：

```text
背景
用户可见结果
输入与输出契约
依赖项
实现边界
失败模式
验收条件
测试夹具
文档变更
```

“接入 PubMed”“做一个 Agent”不是合格任务；“实现 PubMed 增量发现适配器，并用固定响应夹具验证时间窗、限流和幂等写入”才是。

### 20.4 分支与提交

- 主分支始终可部署；
- 每个 PR 对应一个明确 issue；
- 小步提交，禁止把来源、Agent、前端和数据库混成一个巨型 PR；
- 数据库 migration 只能前向演进，并提供回滚/补偿策略；
- PR 必须附验收证据：测试、样例输出或迁移结果。

### 20.5 Definition of Done

任务完成必须同时满足：

- 代码实现；
- 类型检查和 lint 通过；
- 单元/集成测试通过；
- 关键失败路径测试；
- 日志和指标存在；
- 配置和 schema 已版本化；
- 相关文档已更新；
- 在固定夹具上给出可复现结果；
- 未引入明文密钥或不明许可数据。

### 20.6 变更控制

- Prompt、模型、排序权重、专题词表和模板均有版本；
- 修改排序或提示词前运行离线评测；
- 评测下降超过预设阈值则阻止合并；
- 生产发布保留上一稳定版本，可快速回滚；
- 来源异常与模型供应商异常不得同时在同一发布中无监控切换。

---

## 21. 标准化实施阶段

### Phase 0：项目骨架与契约

任务：

- 建立仓库、CI、Docker Compose；
- 建立 PostgreSQL migration；
- 定义 `Work`、`PaperBrief`、`Digest`、`DeliveryResult` schema；
- 建立配置加载和版本记录；
- 建立结构化日志和 run ID。

验收：

- 一条模拟论文可从数据库进入模拟快报并生成 HTML；
- CI 在无外网情况下完成测试；
- schema 不合法时流程明确失败。

### Phase 1：论文发现与规范化

任务：

- PubMed/Europe PMC 适配器；
- bioRxiv/arXiv 适配器；
- Crossref/OpenAlex 元数据补全；
- DOI/PMID/arXiv ID 归一；
- 去重和版本关系。

验收：

- 固定 24 小时时间窗可重复得到同一规范结果；
- 重跑不增加重复记录；
- 来源故障不会污染其他来源；
- 去重达到第 7 节指标。

### Phase 2：专题检索与排序

任务：

- 五个专题包 v1；
- 关键词/BM25/embedding 初筛；
- 相关性 Agent；
- 专题分类与多标签；
- 离线召回评测。

验收：

- 每专题 100+ 正向样本；
- Precision@10 和分类指标达到发布门槛；
- RNA splicing 专题能召回 SpliceAI/SpTransformer 同类工作并排除机械领域的 splicing。

### Phase 3：全文与单篇分析

任务：

- 开放全文解析；
- 摘要降级路径；
- evidence span；
- 单篇分析 Agent；
- 事实核验 Agent。

验收：

- 每条精确数字能跳回证据；
- 预印本状态不被误报；
- 无全文时明确显示摘要级分析；
- 金标准集关键事实准确率达到门槛。

### Phase 4：日报与飞书闭环

任务：

- 日报组装；
- Jinja2 HTML 模板；
- HTML 发布；
- 飞书卡片渲染和发送；
- 幂等发布与失败重试；
- 用户反馈入口。

验收：

- 每日定时自动生成并发送；
- 重跑不会重复发送；
- 飞书链接始终指向已发布页面；
- 个别论文失败不阻塞整期；
- 全链路有审计记录。

### Phase 5：社区关注与重大提醒

任务：

- GitHub/OpenReview 等信号适配器；
- 时间窗标准化；
- 社区热度评分；
- 高频发现流；
- 高优先级提醒门禁。

验收：

- 每个热度结论显示来源和时间窗；
- 作者自宣不能单独触发提醒；
- 同一论文 24 小时内不会重复提醒；
- 测试集上不存在因纯流量压过严重证据缺陷的案例。

### Phase 6：周报、邮件与 PDF

任务：

- 周度聚类；
- 跨论文综合；
- 邮件发送；
- 打印 CSS 与 PDF；
- 周报降级索引模式。

验收：

- 周报不是日报拼接，至少形成趋势/分歧结构；
- 所有跨论文判断有多个证据来源；
- 邮件和 PDF 与 HTML 使用同一内容对象；
- 排版失败不会发布损坏文件。

### Phase 7：个性化与机构访问预留

任务：

- 用户订阅主题和权重；
- 反馈驱动的排序重校准；
- 正式飞书应用机器人；
- 机构全文访问的权限与合规设计；
- 多团队/多租户边界。

此阶段不属于 v1 发布条件。

---

## 22. 首批 Epic 与可执行任务清单

### Epic A：基础设施

- A1 初始化 Python 项目与依赖管理；
- A2 建立 Docker Compose：API、worker、PostgreSQL、MinIO；
- A3 建立 migration 和测试数据库；
- A4 建立 CI、lint、type check、pytest；
- A5 建立配置、Secrets 和日志规范。

### Epic B：论文数据

- B1 实现 PubMed 增量适配器；
- B2 实现 Europe PMC 适配器；
- B3 实现 bioRxiv/arXiv 适配器；
- B4 实现 Crossref/OpenAlex enrich；
- B5 实现统一 ID 解析；
- B6 实现确定性去重；
- B7 实现预印本—正式论文关联。

### Epic C：领域知识

- C1 建立五个专题 taxonomy；
- C2 建立每专题查询词与排除词；
- C3 建立重点期刊/会议表；
- C4 建立 RNA splicing 专题 rubric；
- C5 建立首批黄金评测集。

### Epic D：全文与证据

- D1 实现开放获取解析器；
- D2 接入 GROBID/Docling；
- D3 实现章节和页面锚点；
- D4 实现 evidence span；
- D5 实现摘要降级；
- D6 实现版权与许可字段。

### Epic E：Agent

- E1 定义模型供应商接口；
- E2 实现相关性评审；
- E3 实现单篇分析；
- E4 实现事实核验；
- E5 实现周报综合；
- E6 为 Harness 建立受限插件和沙箱；
- E7 建立 prompt/schema 回归测试。

### Epic F：排序与社区

- F1 实现基础排序特征；
- F2 实现 GitHub 信号；
- F3 实现 OpenReview 信号；
- F4 实现时间窗和分位数；
- F5 实现高优先级门禁；
- F6 建立排序离线评测。

### Epic G：快报与发布

- G1 定义 Digest 内容协议；
- G2 实现日报组装；
- G3 实现 HTML 渲染；
- G4 实现飞书发送适配器；
- G5 实现邮件适配器；
- G6 实现幂等发布；
- G7 实现反馈事件。

### Epic H：运行与质量

- H1 建立 Prefect flows；
- H2 建立来源健康监控；
- H3 建立模型费用和延迟监控；
- H4 建立发布质量门禁；
- H5 建立失败恢复 runbook；
- H6 建立每日/每周质量报告。

---

## 23. 主要风险与缓解

| 风险 | 后果 | 缓解 |
|---|---|---|
| 跨来源时间不一致 | 重复或漏报 | 明确日期语义与 first-seen 机制 |
| 预印本被误当正式论文 | 可信度受损 | 状态字段、模板标识、核验门禁 |
| 全文许可不明 | 合规风险 | OA-first、保存许可、摘要降级 |
| 社区热度被营销操纵 | 错误排序 | 多源、速度分位数、自宣集中度惩罚 |
| Agent 被网页提示注入 | 密钥/工具风险 | 权限隔离、无发送工具、输出扫描 |
| 全自动发布出现幻觉 | 用户失信 | 证据锚点、核验 Agent、失败拒绝 |
| DeepSeek Harness API 变动 | 维护成本 | 放在 `AnalysisRuntime` 接口后，可替换 |
| 顶刊网站结构变化 | 来源失效 | 结构化 API 优先、健康检查、适配器测试 |
| 快报过长或缺乏阅读欲望 | 使用率低 | 内容协议控制密度，视觉阶段专门设计 |
| 费用失控 | 无法持续 | 两阶段筛选、缓存、只深读 Top-K、费用预算 |

---

## 24. 前端阶段的预留约束

前端视觉以后单独设计，但后端现在必须支持：

- 报纸/剪报/研究笔记本式分区，而非普通 SaaS 卡片墙；
- 日报、周报、重大提醒三种内容密度；
- 原文证据、论文状态和置信度的可见标记；
- 专题色彩或版式区分，但不靠颜色表达唯一语义；
- 手机优先阅读；
- 可打印 PDF；
- 分享时保留标题、日期、来源和永久链接；
- 图片、论文图表和封面素材必须记录来源与许可；
- 内容对象不包含具体 CSS 类名，视觉系统可独立替换。

未来视觉设计应至少探索三条路线：现代科学报纸、研究者剪报册、实验室笔记本。正式选择前需要高保真视觉原型对比，而不是直接开发普通 Dashboard。

---

## 25. v1 完成定义

以下条件全部满足，才称为 v1，而不是演示：

1. 五个专题均有版本化配置和离线测试集；
2. 至少四个论文主来源稳定增量运行；
3. 论文身份、版本、开放状态和证据可追溯；
4. 单篇分析通过事实核验门禁；
5. 日报每天自动生成、发布 HTML 并推送飞书；
6. 重大提醒能自动触发、去重和解释触发原因；
7. 周报能形成跨论文趋势而不是摘要拼接；
8. 社区热度显示来源、时间窗和置信度；
9. 全链路可观察、可重试、可回放；
10. 所有核心评测达到第 16 节门槛；
11. 没有明文密钥、绕过付费墙或无许可全文分发；
12. 新开发者可以仅凭仓库文档在一小时内理解系统主线并运行本地样例。

---

## 26. 下一步执行顺序

立即开始时，只做以下五件事：

1. 建立仓库骨架、schema、数据库和 CI；
2. 完成 PubMed + Europe PMC 的增量采集；
3. 建立 RNA splicing 与医学影像两个首批专题包和黄金集；
4. 用固定论文夹具跑通“发现→归一→分析→核验→HTML”；
5. 最后接飞书 Webhook，完成第一条端到端自动日报。

在这条链路通过评测以前，不同时开发复杂前端、不批量接十几个来源、不训练模型、不接机构付费全文，也不扩展到大量用户。

---

## 附录 A：关键外部接口

- PubMed / NCBI E-utilities：<https://www.ncbi.nlm.nih.gov/books/NBK25497/>
- Europe PMC REST API：<https://europepmc.org/RestfulWebService>
- arXiv API：<https://info.arxiv.org/help/api/user-manual.html>
- Crossref REST API：<https://www.crossref.org/documentation/retrieve-metadata/rest-api/>
- OpenAlex：<https://docs.openalex.org/>
- Semantic Scholar：<https://api.semanticscholar.org/api-docs/>
- Unpaywall：<https://unpaywall.org/products/api>
- Tavily：<https://docs.tavily.com/welcome>
- DeepSeek Harness：<https://deepseek.com/harness/en/>
- 飞书机器人：<https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot>

## 附录 B：仍可后续调整但不阻塞开发的参数

- 日报和周报的具体发送时间；
- 每期展示的论文数量；
- 模型供应商和大小模型分工；
- 初始服务器供应商；
- 是否同时发送邮件；
- 重大提醒的各专题阈值；
- 中文风格是更偏“研究助理”还是“科学媒体”；
- 前端最终采用报纸、剪报、笔记本或混合视觉方向。

这些参数通过配置管理，不应写死在代码中。
