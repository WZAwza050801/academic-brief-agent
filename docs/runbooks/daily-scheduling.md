# Runbook：每日快报定时调度（H1）

## 架构

launchd（macOS 原生）→ `scripts/run_scheduled.py` → Prefect flow
`daily-brief`（本地临时 API，无需常驻 server）→ 既有 workflow 链
（发现 → 全文 → 预筛 → 日报 → HTML/飞书）。

设计文档 §4.1：Prefect 只管"何时运行"；限流/退避/隔离/幂等在 workflow 层。
未来迁服务器：同一 flow 换 Prefect deployment + cron，业务代码零改动。

## 安装（本机）

```bash
cd /Users/yongganniuniu/Desktop/academic-brief-agent
./scripts/install_launchd.sh install
```

- 触发时间：每天 **08:00**（本地时间）；Mac 睡眠错过时唤醒后补跑一次
- 日志：`local_output/logs/daily-launchd.log`（stdout）/ `.err.log`
- 验证安装（不等到明早）：

```bash
./scripts/install_launchd.sh status          # launchd 条目状态
uv run python scripts/run_scheduled.py --offline   # 手动离线全链
```

## 前置条件（缺一则日报不发或降级）

| 条件 | 检查 | 缺失后果 |
|---|---|---|
| Docker 栈在跑 | `docker compose ps` postgres healthy | 周期在 migration/入库步失败（errors 记录） |
| `.env` 有 `FEISHU_WEBHOOK_URL` | `grep FEISHU .env` | 日报仍生成 HTML，飞书记 skipped（可后续补发） |
| 可选 `SITE_PUBLIC_BASE_URL` | 同上 | 飞书卡片不带"阅读全文"按钮 |

## 常见故障

- **到点没跑**：`./scripts/install_launchd.sh status`；看
  `local_output/logs/daily-launchd.err.log`；确认 Docker Desktop 已启动。
- **飞书没收到但 HTML 生成了**：查 `delivery_attempts`（status=skipped/failed）；
  webhook 配好后次日自动补发，或手动 `uv run python scripts/run_scheduled.py`。
- **当天想重跑**：直接 `uv run python scripts/run_scheduled.py`——当日已发布则幂等
  跳过（只会重试失败的飞书）。
- **换仓库路径**：重跑 `./scripts/install_launchd.sh install`（plist 内是绝对路径）。

## 卸载

```bash
./scripts/install_launchd.sh uninstall
```
