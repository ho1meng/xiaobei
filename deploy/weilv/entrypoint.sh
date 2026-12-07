#!/usr/bin/env bash
set -euo pipefail
umask 077
export HOME=/root OPENCLAW_HOME=/root/.openclaw OPENCLAW_STATE_DIR=/root/.openclaw
export XIAOBEI_HOME=/opt/xiaobei XIAOBEI_BROWSER_HOME=/root/.camoufox-cli/profiles
export PATH="/root/.openclaw/bin:/opt/xiaobei/tools/python/bin:/usr/local/bin:/usr/bin:/bin"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 DISPLAY=:99
python /opt/xiaobei/deploy/weilv/runtime.py
install -d -m 700 "$XIAOBEI_BROWSER_HOME"
# Firefox initializes its application profile service even for the SDK's
# temporary GPU probe. Keep that service's writable data inside this instance.
install -d -m 700 "$MOZ_APP_DATA" "$MOZ_LOCAL_APP_DATA"
Xvfb :99 -screen 0 1280x800x24 -ac >/tmp/xiaobei-xvfb.log 2>&1 &
for attempt in {1..20}; do
  if xdpyinfo -display :99 >/dev/null 2>&1; then break; fi
  sleep 0.25
done
fluxbox >/tmp/xiaobei-fluxbox.log 2>&1 &
x11vnc -display :99 -forever -shared -nopw -rfbport 5900 -localhost >/tmp/xiaobei-x11vnc.log 2>&1 &
websockify --web=/usr/share/novnc 6080 localhost:5900 >/tmp/xiaobei-websockify.log 2>&1 &
cd /opt/xiaobei/openclaw
exec node dist/index.js gateway --allow-unconfigured
