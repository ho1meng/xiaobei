#!/usr/bin/env bash
set -euo pipefail
if [ "${XIAOBEI_VENDOR_SERVICES:-}" = "disabled" ]; then
  printf '%s\n' '{"ok":false,"error":"CAPABILITY_NOT_IMPLEMENTED_WITHOUT_VENDOR","requiresRelay":false,"operation":"douyin-engagement"}'
  exit 2
fi
SELF="${BASH_SOURCE[0]}"
while [ -L "$SELF" ]; do SELF="$(readlink -f "$SELF")"; done
SCRIPT_DIR="$(cd "$(dirname "$SELF")" && pwd)"
exec python3 "$SCRIPT_DIR/scripts/douyin_engagement.py" "$@"
