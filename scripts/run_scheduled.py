"""定时入口（H1）：launchd / cron 调用的唯一命令。

职责（按序）：
1. 加载仓库根 .env（KEY=VALUE；密钥只从这里进环境，§18.1）；
2. 数据库 migration 幂等应用；
3. 调 Prefect flow（daily_brief_flow，live 模式）；
4. stdout/stderr 由 launchd 落 local_output/logs/。

用法：
  python scripts/run_scheduled.py            # live（定时场景）
  python scripts/run_scheduled.py --offline  # 离线演示（验证安装）
退出码：0 正常（含降级）；1 周期性错误（见日志 errors 行）。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))


def load_dotenv(path: Path, *, override: bool = False) -> dict[str, str]:
    """极简 .env 加载器（避免引入 python-dotenv 依赖）。

    支持 KEY=VALUE、# 注释、成对引号剥离；不展开变量引用。
    """
    loaded: dict[str, str] = {}
    if not path.exists():
        return loaded
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            loaded[key] = value
            if override or key not in os.environ:
                os.environ[key] = value
    return loaded


def main() -> int:
    live = "--offline" not in sys.argv
    load_dotenv(REPO_ROOT / ".env")
    (REPO_ROOT / "local_output" / "logs").mkdir(parents=True, exist_ok=True)

    # migration 幂等应用（新增 revision 自动生效）
    mig = subprocess.run(
        ["uv", "run", "alembic", "upgrade", "head"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if mig.returncode != 0:
        print(f"alembic upgrade failed:\n{mig.stdout}\n{mig.stderr}", file=sys.stderr)
        return 1

    from academic_brief.observability.logging import configure_logging, new_run_id

    configure_logging()
    os.environ["DSH_RUN_ID"] = new_run_id()

    from academic_brief.workflows.prefect_flows import daily_brief_flow

    outcome = daily_brief_flow(live=live)  # webhook 从 FEISHU_WEBHOOK_URL 环境读取
    print(f"\nscheduled run finished: ok={outcome['ok']}")
    for err in outcome["errors"]:
        print(f"ERROR: {err}", file=sys.stderr)
    return 0 if outcome["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
