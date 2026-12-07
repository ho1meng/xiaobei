#!/usr/bin/env bash
set -euo pipefail
if [ "${XIAOBEI_VENDOR_SERVICES:-}" = "disabled" ]; then
  printf '%s\n' '{"ok":false,"error":"CAPABILITY_NOT_IMPLEMENTED_WITHOUT_VENDOR","requiresRelay":false,"operation":"xhs-live"}'
  exit 2
fi
SELF="$(readlink -f "${BASH_SOURCE[0]}")"
SCRIPT_DIR="$(cd "$(dirname "$SELF")" && pwd)"
exec python3 "$SCRIPT_DIR/../../../_shared/xhs_live_cli.py" --access write live "$@"
