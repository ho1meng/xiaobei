#!/usr/bin/env bash
set -euo pipefail
if [ "${XIAOBEI_VENDOR_SERVICES:-}" = "disabled" ]; then
  printf '%s\n' '{"ok":false,"error":"CAPABILITY_NOT_IMPLEMENTED_WITHOUT_VENDOR","requiresRelay":false,"operation":"xhs-hunter"}'
  exit 2
fi
SELF="$(readlink -f "${BASH_SOURCE[0]}")"
SKILL_DIR="$(cd "$(dirname "$SELF")" && pwd)"
if [ "${1:-}" = live ]; then
  shift
  exec python3 "$SKILL_DIR/../_shared/xhs_live_cli.py" --access read live "$@"
fi
exec python3 "$SKILL_DIR/scripts/xhs_hunter.py" "$@"
