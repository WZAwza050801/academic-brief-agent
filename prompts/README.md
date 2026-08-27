# prompts/ — 版本化模型指令

Agent A–E（相关性/分析/核验/综合/语言编辑，设计文档 §11）的指令放这里，不与代码常量混写。
每个 prompt 文件头部声明版本；版本进入 digests 溯源（§6.7）与回归测试（Epic E7）。

骨架阶段暂无 prompt 文件；Epic E2 起建立。修改任何 prompt 前必须跑离线评测（§20.6）。

## 目录与版本

- `relevance/`：Agent A 相关性评审（待 E2）
- `analysis/`：Agent B 单篇分析 —— **analyze_paper.v1 已启用**（llm-analyzer.v1）
- `verification/`：Agent C 事实核验（待 E4 完整版；数值子集已代码化于
  `verification/numeric_check.py`——确定性检查不进 prompt）
- `synthesis/`：Agent D 周报综合 + Agent E 语言编辑（待接）

已启用文件头部约定：文件名即版本号（analyze_paper.v1.md）；修改必须跑离线评测
（§20.6），并同步 bump llm_analyzer.PROMPT_VERSION。
