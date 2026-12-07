#!/usr/bin/env bash
set -euo pipefail
if [ "${XIAOBEI_VENDOR_SERVICES:-}" = "disabled" ]; then
  printf '%s\n' '{"ok":false,"error":"CAPABILITY_NOT_IMPLEMENTED_WITHOUT_VENDOR","requiresRelay":false,"operation":"douyin-hunter"}'
  exit 2
fi
SELF="${BASH_SOURCE[0]}"
while [ -L "$SELF" ]; do SELF="$(readlink -f "$SELF")"; done
SCRIPT_DIR="$(cd "$(dirname "$SELF")" && pwd)"
if [ "${1:-}" = live ]; then
  shift
  exec python3 "$SCRIPT_DIR/../_shared/douyin_live_cli.py" --access read "$@"
fi
exec python3 "$SCRIPT_DIR/scripts/douyin_hunter.py" "$@"
