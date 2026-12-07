#!/usr/bin/env bash
set -euo pipefail
SELF="${BASH_SOURCE[0]}"
while [ -L "$SELF" ]; do SELF="$(readlink -f "$SELF")"; done
SCRIPT_DIR="$(cd "$(dirname "$SELF")" && pwd)"
if [ "${XIAOBEI_DOMESTIC_TRANSPORT:-}" = "selfhosted-browser" ]; then
  INSTALL_ROOT="$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"
  exec python3 "$INSTALL_ROOT/deploy/weilv/domestic.py" douyin "$@"
fi
if [ "${XIAOBEI_VENDOR_SERVICES:-}" = "disabled" ]; then
  printf '%s\n' '{"ok":false,"error":"VENDOR_DISABLED_SELECT_SELFHOSTED_TRANSPORT"}'
  exit 2
fi
exec python3 "$SCRIPT_DIR/scripts/douyin_publish.py" "$@"
