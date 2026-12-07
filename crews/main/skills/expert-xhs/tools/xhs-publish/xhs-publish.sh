#!/usr/bin/env bash
# xhs-publish — Creator HTTP publish and session management.
set -euo pipefail
SELF="${BASH_SOURCE[0]}"
while [ -L "$SELF" ]; do SELF="$(readlink -f "$SELF")"; done
SCRIPT_DIR="$(cd "$(dirname "$SELF")" && pwd)"
if [ "${XIAOBEI_DOMESTIC_TRANSPORT:-}" = "selfhosted-browser" ]; then
  INSTALL_ROOT="$(cd "$SCRIPT_DIR/../../../../../.." && pwd)"
  exec python3 "$INSTALL_ROOT/deploy/weilv/domestic.py" xiaohongshu "$@"
fi
if [ "${XIAOBEI_VENDOR_SERVICES:-}" = "disabled" ]; then
  printf '%s\n' '{"ok":false,"error":"VENDOR_DISABLED_SELECT_SELFHOSTED_TRANSPORT"}'
  exit 2
fi
case "${1:-}" in
  login|login-confirm|check)
    exec python3 "$SCRIPT_DIR/scripts/creator_local_cli.py" "$@"
    ;;
esac
exec python3 "$SCRIPT_DIR/scripts/publish_xhs.py" "$@"
