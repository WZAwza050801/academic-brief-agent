# youcom

> 用途：Web Search / Answer API 带引用直答，$100 注册赠金。
> **正确 base：`https://api.you.com/v1`**（X-API-Key 头，YDC_API_KEY 环境变量）。
> 排障结论（2026-08-27）：老域 `api.ydc-index.io` 对新平台 key 返回
> AWS APIGW ForbiddenException 403——那是旧平台的门，新 key 敲旧门必 403，
> 与 key 有效性无关。`/v1/search` 实测 200 返回真实结果。
> 附赠情报：`api.you.com/mcp?profile=free` 免 key、每日 100 次查询，可作零成本兜底。
> 代理注意：api.you.com 在 Cloudflare 后面，fake-ip 模式下偶发连接失败，重试即可。

状态/限流/秘钥引用以 `config/api_registry.yaml` 为准。
