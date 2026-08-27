# tests/fixtures/sources/ — 来源适配器固定响应夹具

2026-08-27 从各官方 API 真实抓取并固化（CI 不依赖外网，设计文档 §5.2）。
真实结构可能变化；适配器解析失败时先对照此处原始样本，再决定是否更新夹具
（更新夹具 = 接受来源 API 变更，需在 commit message 注明）。

| 文件 | 来源 | 抓取 URL（要点） | 内容 |
|---|---|---|---|
| `pubmed_esearch.json` | NCBI E-utilities | `esearch.fcgi?db=pubmed&term="splice site" AND "deep learning"&retmode=json&retmax=5` | 5 个 PMID |
| `pubmed_efetch.xml` | NCBI E-utilities | `efetch.fcgi?db=pubmed&id=<5个PMID>&retmode=xml` | 5 篇 PubmedArticle（Splam、AlphaGenome、EnsembleSplice 等） |
| `europepmc_search.json` | Europe PMC REST | `search?query="splice site" AND "deep learning"&format=json&pageSize=5&resultType=core` | 5 条 core 记录 |
| `arxiv_query.xml` | arXiv API | `query?search_query=all:"splice" AND all:"deep learning"&max_results=5` | 5 个 Atom entry |
| `biorxiv_details.json` | bioRxiv API | `details/biorxiv/2026-08-20/2026-08-27/5/json`（截取前 5 条） | 5 条预印本详情 |
| `crossref_works.json` | Crossref REST | `works?query.bibliographic=...&filter=type:journal-article&rows=5&select=...` | 5 条期刊文章 |
| `openalex_works.json` | OpenAlex API | `works?search=...&per-page=5&select=...` | 5 条 work |

注意：
- PubMed `efetch` 不支持 `retmode=json`（只回显 ID），必须用 `retmode=xml`。
- Crossref `select` 不允许 `issn` 字段（validation-failure），已从抓取参数移除。
- bioRxiv details 的分页语义按 cursor 返回，`collection` 已裁剪至 5 条便于断言。
