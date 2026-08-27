# configs/templates/ — 渲染模板（Jinja2）

内容与表现分离（设计文档 §3.1、§12.5）：Agent 输出结构化对象，本目录模板负责确定性渲染。
模板必须带版本号，版本号进入 digests 溯源与发送幂等键。

## 计划

- `daily.html.j2`（Epic G3）：日报 5–8 分钟阅读
- `weekly.html.j2`：周报 15–25 分钟 + 打印 CSS（Epic Phase 6）
- `alert.feishu.json.j2`（Epic G4）：飞书卡片
- `weekly.email.j2`（Epic G5）

前端视觉约束（§24）：报纸/剪报/笔记本三路线高保真对比后再定；内容对象不包含 CSS 类名。
骨架阶段暂无文件。
