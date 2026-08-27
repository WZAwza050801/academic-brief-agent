# API Onboarding — 执行档案

> 依据桌面《searchapi配置文档》标准化流程执行（状态机/八步/三批/安全边界）。
> 执行人 Ash，日期 2026-08-27。机器可读事实源：`config/api_registry.yaml`；
> 事件流水：`logs/api-onboarding-events.jsonl`；本目录为人读档。

## 结果总览

| 批次 | 结果 |
|---|---|
| 商业 key（用户提供 8 把） | 7 把 VERIFIED + 入库；1 把 BLOCKED（You.com，未耗赠金） |
| 第一批公开 API | Crossref/DataCite/arXiv/EuropePMC/bioRxiv/OpenCitations/ClinicalTrials/DBLP/Zenodo/ROR 共 10 个 NO_AUTH_READY 或已有适配器在跑 |
| 第二批免费 key | GitHub 已有✅；OpenAlex 无键态已在用；NCBI/S2/HF 等注册动作 AWAITING_USER |
| 第三批（ORCID/IEEE/Springer） | 材料备好，表单类身份操作 AWAITING_USER |
| 机构/付费批 | 只建档不动手：Scopus/WoS/Dimensions/Lens 等 → `institutional_paid_apis.md` |

对规范的一处声明偏离：机构/付费批 9 个服务"每服务一档"改为单一
`institutional_paid_apis.md`（内容同质、均为 AWAITING_INSTITUTIONAL 占位，
逐个建空档属于噪音熵增）。其余均按 spec 一服务一文件。

## 文件索引
- `tavily.md` — Tavily [VERIFIED]
- `firecrawl.md` — Firecrawl [VERIFIED]
- `exa.md` — Exa [VERIFIED]
- `linkup.md` — Linkup [VERIFIED]
- `serpapi.md` — SerpAPI [VERIFIED]
- `youcom.md` — You.com API [BLOCKED]
- `crossref.md` — Crossref REST API [VERIFIED]
- `datacite.md` — DataCite Public API [VERIFIED_NO_AUTH]
- `arxiv.md` — arXiv API [ADAPTER_LIVE_RECHECKED]
- `europepmc.md` — Europe PMC [ADAPTER_LIVE_RECHECKED]
- `biorxiv.md` — bioRxiv/medRxiv [ADAPTER_LIVE_RECHECKED]
- `opencitations.md` — OpenCitations [VERIFIED_NO_AUTH]
- `clinicaltrials.md` — ClinicalTrials.gov v2 [VERIFIED_NO_AUTH]
- `dblp.md` — DBLP [VERIFIED_NO_AUTH]
- `zenodo.md` — Zenodo Public Records [VERIFIED_NO_AUTH]
- `ror.md` — ROR organizations [VERIFIED_NO_AUTH]
- `openreview.md` — OpenReview Public API [BLOCKED]
- `zbmath.md` — zbMATH Open API [VERIFY_PENDING]
- `unpaywall.md` — Unpaywall [AWAITING_USER]
- `openalex-account.md` — OpenAlex (free key) [AWAITING_USER]
- `semantic_scholar.md` — Semantic Scholar API [AWAITING_USER]
- `ncbi.md` — NCBI E-utilities Key [AWAITING_USER]
- `github_token.md` — GitHub Token (community signals) [ALREADY_STORED]
- `huggingface.md` — Hugging Face read-only token [AWAITING_USER]
- `orcid_public.md` — ORCID Public API [AWAITING_USER_TERMS]
- `ieee.md` — IEEE Xplore Metadata API [AWAITING_USER]
- `springer_nature.md` — Springer Nature Meta/OA API [AWAITING_USER]
- `institutional_paid_apis.md`

## 安全快照（§10）
- 明文凭证扫描：项目内仅 `.env` 含真实值（gitignore 已排除）；registry/docs/logs 无秘密
- Git：改动未 commit（按硬约束待老板批准提交）
- 密码管理器：新增 `private-academic-api-secrets.json`（8 entries，格式沿用 ai-api 台账 schema）
