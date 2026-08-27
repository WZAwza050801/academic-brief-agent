"""开发环境自检脚本（骨架占位）。

Epic A 完成后实现：
1. docker compose 栈健康检查（postgres + pgvector / minio）
2. 数据库 migration 应用
3. 固定论文夹具加载（tests/golden/）
4. 输出一条模拟链路冒烟结果

运行：python scripts/dev_bootstrap.py
"""
from __future__ import annotations


def main() -> int:
    print("dev_bootstrap: skeleton only — implement in Epic A (Phase 0)")
    print("see docs/design/engineering-design-draft-v0.1.md §21 Phase 0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
