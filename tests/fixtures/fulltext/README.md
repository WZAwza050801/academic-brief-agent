# tests/fixtures/fulltext/ — 全文解析固定夹具

2026-08-27 真实抓取（CI 离线，§5.2）。

| 文件 | 来源 | 内容 |
|---|---|---|
| `epmc_fulltext_pmc9535948.xml` | Europe PMC `GET /rest/PMC9535948/fullTextXML` | EnsembleSplice（BMC，cc-by）JATS 全文：20 章节、38 段、含 `ali:license_ref` |
| `unpaywall_oa.json` | Unpaywall v2 `10.1186/s12859-022-04971-w` | is_oa=true、best_oa_location.license=cc-by、PDF URL |
| `unpaywall_closed.json` | Unpaywall v2 `10.1016/j.cell.2025.01.023` | is_oa=false、best_oa_location=null（闭源降级对照） |

坑位记录：EPMC XML 以 `<!DOCTYPE article` 开头（不是裸 `<article`）；license 在
`ali:license_ref`（URL 形式），需映射成 SPDX 风格代码。
