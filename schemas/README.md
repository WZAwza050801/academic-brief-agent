# schemas/ — Agent 与渲染器契约

JSON Schema 是 Agent 输出、门禁校验与渲染器之间的唯一契约（设计文档 §12、§13.1）。
Phase 0（A1/G1）交付首批四个 schema 并接入 CI 校验；修改必须走版本号，
门禁第一项就是"JSON Schema 校验通过"。

| 文件 | 内容对象 | 对应章节 |
|---|---|---|
| `work.schema.json` | 规范论文实体（数据库侧瘦身视图） | §6.1–6.3 |
| `paper-brief.schema.json` | 单篇解读 PaperBrief | §12.1 |
| `digest.schema.json` | 日报/周报/提醒统一对象 | §12.2–12.4 |
| `delivery-result.schema.json` | 渠道发送结果 | §12.5 |

约定：schema 用 `$id` + `version` 表达版本；Agent 输出不合法 = 硬门禁失败，
自动降级或延期，不带病发布。
