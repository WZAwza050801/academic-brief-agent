#!/bin/bash
# 学术快报 LaunchAgent 安装/卸载（H1）。
#   ./scripts/install_launchd.sh install   # 安装并加载
#   ./scripts/install_launchd.sh uninstall # 卸载
#   ./scripts/install_launchd.sh status    # 查看状态
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LABEL="com.academic-brief.daily"
PLIST_SRC="$ROOT/deploy/${LABEL}.plist"
PLIST_DST="$HOME/Library/LaunchAgents/${LABEL}.plist"
UID_N=$(id -u)

case "${1:-install}" in
  install)
    mkdir -p "$HOME/Library/LaunchAgents" "$ROOT/local_output/logs"
    # 用仓库实际路径重写 plist 中的绝对路径（仓库移动后需重装）
    python3 - "$PLIST_SRC" "$PLIST_DST" "$ROOT" <<'PY'
import json, plistlib, sys
src, dst, root = sys.argv[1:4]
with open(src, "rb") as f:
    p = plistlib.load(f)
p["WorkingDirectory"] = root
p["StandardOutPath"] = f"{root}/local_output/logs/daily-launchd.log"
p["StandardErrorPath"] = f"{root}/local_output/logs/daily-launchd.err.log"
env = p.setdefault("EnvironmentVariables", {})
env["HOME"] = __import__("os").path.expanduser("~")
with open(dst, "wb") as f:
    plistlib.dump(p, f)
print(f"written: {dst}")
PY
    launchctl bootstrap "gui/${UID_N}" "$PLIST_DST" 2>/dev/null || launchctl load "$PLIST_DST"
    echo "installed: ${LABEL} (daily 08:00; wake 补跑)"
    ;;
  uninstall)
    launchctl bootout "gui/${UID_N}/${LABEL}" 2>/dev/null || launchctl unload "$PLIST_DST" || true
    rm -f "$PLIST_DST"
    echo "uninstalled: ${LABEL}"
    ;;
  status)
    launchctl print "gui/${UID_N}/${LABEL}" 2>/dev/null | head -20 || echo "not loaded"
    ;;
  *)
    echo "usage: $0 install|uninstall|status" >&2; exit 2;;
esac
