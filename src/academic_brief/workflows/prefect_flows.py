"""Prefect flows（H1，设计文档 §4：Prefect 管调度）。

设计原则（§4.1）：Prefect 只负责"何时运行"；步骤内部的限流、退避、
故障隔离、幂等都已在 workflow 层实现。因此 flow 保持薄包装，
不拆 @task（拆分只增加序列化开销，不增加可靠性）。

运行方式：
- 手动：uv run python -c "from academic_brief.workflows.prefect_flows import daily_brief_flow; daily_brief_flow(live=True)"
- 定时：见 scripts/run_scheduled.py 与 docs/runbooks/daily-scheduling.md
  （macOS launchd 拉起本 flow；未来上服务器可换 Prefect deployment cron，
  业务代码零改动）。
"""

from __future__ import annotations

import os

import structlog
from prefect import flow

from .cycle import CycleResult, run_full_daily_cycle

log = structlog.get_logger("prefect_flows")


@flow(name="daily-brief", log_prints=True, description="学术快报每日周期：发现→全文→预筛→日报发布")
def daily_brief_flow(live: bool = True, webhook_url: str | None = None) -> dict:
    """一次完整每日周期。返回 CycleResult.render_text() 摘要（可序列化）。"""
    log.info("daily_brief_flow.start", live=live)  # Prefect 侧日志由 log_prints 捕获 print
    run_id_env = os.environ.get("DSH_RUN_ID")
    result: CycleResult = run_full_daily_cycle(
        live=live,
        run_id=run_id_env,
        webhook_url=webhook_url or os.environ.get("FEISHU_WEBHOOK_URL"),
    )
    text = result.render_text()
    print(text)  # log_prints=True 会进 Prefect 日志
    return {"ok": not result.errors, "summary": text, "errors": result.errors}
