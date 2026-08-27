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
| OpenReview | A/B | 会议评审与讨论信号 | 未接入（Epic F3） |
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
