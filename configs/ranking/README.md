# configs/ranking/ — 排序与社区热度

专题包的 `ranking_profile` 指向此目录下的权重文件；分数维度与权重调整必须先跑离线评测
（设计文档 §10、§20.6）。

## 维度（§10.2）

`relevance / novelty / evidence / potential_impact / community / reproducibility /
confidence / risk_penalty`

规则：总分必须同时展示维度分，不只展示一个神秘数字；社区分只影响优先级，
不覆盖证据质量门禁；"重大提醒"门槛见 §10.3。

## 计划文件

- `default.v1.yaml`：五维默认权重（Phase 2，Epic F1）
- `regulatory_genomics_v1.yaml` 等：专题覆盖（Phase 2）
- 社区热度公式（§9.3）参数：github_velocity_percentile 等系数

骨架阶段暂无文件；排序特征实现属 Epic F1。
