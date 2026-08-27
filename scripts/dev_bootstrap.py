"""开发环境自检与冒烟脚本（Epic A 验收入口）。

依次执行：
1. Docker 栈健康检查（PostgreSQL + pgvector / MinIO）
2. 数据库 migration 应用（幂等）
3. Phase 0 端到端冒烟：夹具 → 数据库 → PaperBrief → 门禁 → HTML
4. 输出产物路径

运行：uv run python scripts/dev_bootstrap.py
退出码非 0 即失败；失败显式（设计文档 §3.1）。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def step(name: str) -> None:
    print(f"\n=== {name} ===")


def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    print(f"$ {' '.join(cmd)}")
    return subprocess.run(cmd, cwd=REPO_ROOT, check=False, capture_output=True, text=True)


def check_docker() -> None:
    step("1/3 Docker 栈健康检查")
    result = run(["docker", "compose", "ps", "--format", "json"])
    if result.returncode != 0:
        sys.exit(f"docker compose 不可用：{result.stderr.strip()}")
    services = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
    if not services:
        sys.exit("没有运行中的服务：先 cp .env.example .env 并 docker compose up -d postgres minio")
    for svc in services:
        name = svc.get("Service") or svc.get("name", "?")
        state = svc.get("State") or svc.get("status", "?")
        status = svc.get("Status", state)
        print(f"  {name}: {status}")
        if state != "running":
            sys.exit(f"服务 {name} 状态异常：{status}")
    print("  OK")


def check_migrations() -> None:
    step("2/3 数据库 migration")
    result = run(["uv", "run", "alembic", "upgrade", "head"])
    if result.returncode != 0:
        sys.exit(f"migration 失败：\n{result.stdout}\n{result.stderr}")
    tail = result.stdout.strip().splitlines()
    print(tail[-1] if tail else "already at head")
    print("  OK")


def check_pipeline() -> None:
    step("3/3 Phase 0 端到端冒烟")
    result = run(["uv", "run", "python", "-m", "academic_brief.workflows.phase0_smoke"])
    if result.returncode != 0:
        sys.exit(f"冒烟失败：\n{result.stdout[-2000:]}\n{result.stderr[-2000:]}")
    print(result.stdout.strip().splitlines()[-1])
    html = REPO_ROOT / "local_output" / "phase0_daily.html"
    if not html.exists():
        sys.exit(f"未找到产物 {html}")
    print(f"  HTML 产物：{html} ({html.stat().st_size} bytes)")


def main() -> int:
    check_docker()
    check_migrations()
    check_pipeline()
    print("\n全部通过 ✅  Phase 0 本地验收就绪")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
