#!/usr/bin/env bash
# 启用本仓库 git 钩子（S2 防线；幂等，可在任何时候重复运行）。
set -euo pipefail
cd "$(dirname "$0")/.."
chmod +x scripts/git-hooks/pre-push
git config core.hooksPath scripts/git-hooks
echo "已启用：core.hooksPath=$(git config core.hooksPath)"
echo "验证：git push origin HEAD:main 应被 pre-push 拒绝（S2 防线生效）"
