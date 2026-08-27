# SOURCE_REGISTRY.md — 来源注册表（骨架 v0）

摘自设计文档 §5；适配器上线时在此登记并持续维护健康度。

| 来源 | 层级 | 用途 | 状态 |
|---|---|---|---|
| PubMed / NCBI E-utilities | A 论文主索引 | 主召回 | ✅ 适配器 + 夹具测试 + live 冒烟（pubmed-efetch-xml.v1） |
| Europe PMC | A 论文主索引 | 主召回 + 开放全文 XML 优先源 | ✅ 同上（europepmc-search-json.v1） |
| bioRxiv / medRxiv | A 论文主索引 | 预印本 + published_doi 版本关联 | ✅ 同上（biorxiv-details-json.v1） |
| arXiv | A 论文主索引 | 预印本 | ✅ 同上（arxiv-atom.v1） |
| OpenAlex | A 论文主索引 | 元数据补全 / ID 映射 | ✅ enricher（openalex-work-json.v1） |
| Crossref | A 论文主索引 | DOI 元数据 | ✅ enricher（crossref-work-json.v1） |
| OpenReview | A/B | 会议评审与讨论信号 | ❌ 被封（bot-challenge 403）→ DBLP 替代会议覆盖 |
| 顶刊 RSS / 目录页 / 会议页 | B 直连 | 补漏、Early Access | 未接入 |
| GitHub | 社区信号 | star/fork 速度、issue、作者关联可信度 | 未接入（Epic F2） |
| Tavily | C 增强 | 实时网页、代码与社区信息发现 | ✅ tavily-search.v1（key 已配，双源印证） |

## 适配器上线门槛（§5.2）

增量游标或时间窗；请求限流 + 指数退避；原始响应快照或哈希；API 与解析器版本；
幂等写入；来源条款与许可说明；固定夹具单元测试（CI 不依赖实时外网）。

## 边界规则

- Tavily 结果不能单独建立论文主记录：必须解析出 DOI/PMID/PMCID/arXiv ID/OpenAlex ID，
  否则只进 `community_items`（§5.1C）。
- 无法关联的网页不得伪装成论文。

## 健康度

来源失效 → runbook 处置（`docs/runbooks/`）；结构化 API 优先于页面抓取（§23）。
运行期状态存 `source_state` 表（cursor / last_success_at / consecutive_failures / last_error，
migration 0002）；发现工作流对单来源故障隔离（§21 验收三）。
夹具：`tests/fixtures/sources/`（2026-08-27 抓取，更新即接受 API 变更）。

## 社区信号源（§9）

| 来源 | 信号 | 状态 |
|---|---|---|
| GitHub | star/fork 速度、维护状态 | ✅ github-repos.v1 |
| Semantic Scholar | 引用速度（引用/月龄+高影响引用，§9.1 指定源） | ✅ s2-citations.v1 |
| Tavily | 代码/讨论网页信号（双源印证） | ✅ tavily-search.v1 |
| OpenCitations | 引用网络 | ⏸ 本机 403 待恢复（S2 已覆盖该缺口） |

## 会议覆盖（§5.1B）

| 来源 | 用途 | 状态 |
|---|---|---|
| DBLP | MICCAI/NeurIPS 等会议论文发现（OpenReview 被封后） | ✅ dblp-publ.v1，live 19 篇入库 |

## 已评估未接入（§26 纪律：评测线前不批量）

Zenodo/DataCite（数据集可用性信号）、Exa（语义搜索/相似论文）、Firecrawl（无 RSS
页面抓取 §5.1B）、ClinicalTrials（试验证据）、ROR（机构消歧）——评估与排期见
config/api_registry.yaml；Linkup/SerpAPI 为 Tavily 后备池（tavily→linkup→serpapi 有序回退，配额韧性；sources/search_pool.py）。
