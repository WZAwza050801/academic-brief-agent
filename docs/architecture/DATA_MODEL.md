# DATA_MODEL.md — 核心数据模型（骨架 v0）

摘自设计文档 §6–§7；字段级定义以原文为准，DDL 落地在 Epic A3（Alembic migration）。

## 实体清单

| 表 | 职责 |
|---|---|
| `works` | 规范论文实体：DOI/PMID/PMCID/arXiv ID/OpenAlex ID、标题、结构化作者与 venue、类型、同行评审状态、撤稿状态 |
| `work_versions` | 预印本 / 正式论文 / 后续版本关系；记录版本来源与关联置信度，防日报重复 |
| `source_records` | 每个外部来源的原始表示与抓取元数据；规范记录可重建，原始来源不可丢 |
| `fulltext_assets` | access_type（open_access/abstract_only/licensed/unavailable）、SPDX 许可、content_hash、解析器与解析状态 |
| `evidence_spans` | 章节/页/段落锚点 + 引文与哈希；支撑"每个精确数字可跳回证据" |
| `assessments` | 相关性/学术价值/社区热度/证据质量/综合分数 + 模型版本；重评分新增版本，不覆盖 |
| `digests` / `digest_items` | 日报/周报/提醒统一模型；记录查询窗口、论文版本、模板/提示词/模型版本 |
| `delivery_attempts` | 渠道、目标、响应、状态、重试；幂等键 = digest_id + channel + destination + template_version |
| `community_items` | 无法关联论文实体的网页/社区信号（Tavily 结果不得伪装成论文） |

## 关键规则

- 去重优先级（§7.1）：DOI 精确 → 外部 ID 映射 → 标准化标题+一作+年份 →
  embedding+作者相似 → 模型仅处理边界案例，不直接做库合并。
- 时间语义分离（§5.3）：`first_seen_at` / `preprint_date` / `published_online_at` /
  `issue_date` / `updated_at_source` / `version_number`；
  "今日新论文"依据 first_seen_at + 可信在线发布日期。
- 状态机（§17.2）：discovered → normalized → enriched → fulltext_ready|abstract_only
  → assessed → analyzed → verified → selected → published；失败不得伪装成下一状态，
  每步幂等、可从最近成功检查点重跑。
- 合并可撤销，保存 merge_reason 与证据；低置信度只标疑似重复（§7.2）。

## 去重验收指标（§7.3）

DOI 精确重复率≈0；标注集重复识别 F1 ≥ 0.98；预印本—正式论文错误合并率 ≤ 0.5%；
合并可经审计日志还原。

## 待补充

ER 图；migration DDL；assessments 版本策略细节。
