# prompts/ — 版本化模型指令

Agent A–E（相关性/分析/核验/综合/语言编辑，设计文档 §11）的指令放这里，不与代码常量混写。
每个 prompt 文件头部声明版本；版本进入 digests 溯源（§6.7）与回归测试（Epic E7）。

骨架阶段暂无 prompt 文件；Epic E2 起建立。修改任何 prompt 前必须跑离线评测（§20.6）。

## 目录

- `relevance/`：Agent A 相关性评审
- `analysis/`：Agent B 单篇分析
- `verification/`：Agent C 事实核验
- `synthesis/`：Agent D 周报综合 + Agent E 语言编辑
