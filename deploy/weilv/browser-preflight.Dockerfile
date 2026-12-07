# Match the production image's Node, Debian and pinned browser package.
ARG XIAOBEI_NODE_VERSION=24.22.3
FROM node:${XIAOBEI_NODE_VERSION}-bookworm
ENV DEBIAN_FRONTEND=noninteractive HOME=/root \
    XIAOBEI_BROWSER_ASSETS=/opt/xiaobei/weilv-browser-assets \
    XIAOBEI_BROWSER_HOME=/root/.camoufox-cli/profiles \
    MOZ_APP_DATA=/root/.camoufox-cli/profiles/gecko-app-data \
    MOZ_LOCAL_APP_DATA=/root/.cache/camoufox
RUN apt-get update && apt-get install -y --no-install-recommends \
    libasound2 libdbus-1-3 libgtk-3-0 libxt6 libxkbcommon-x11-0 libx11-xcb1 \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libcups2 libdrm2 \
    libgbm1 libpango-1.0-0 libcairo2 libatspi2.0-0 \
    libxcomposite1 libxdamage1 libxrandr2 libxshmfence1 libpangocairo-1.0-0 \
    fontconfig fonts-liberation fonts-noto-cjk fonts-wqy-microhei
WORKDIR /opt/xiaobei/browser
COPY browser /opt/xiaobei/browser
COPY deploy/weilv/domestic_dom.js /opt/xiaobei/deploy/weilv/domestic_dom.js
COPY test/weilv/browser-dom-smoke.mjs /opt/xiaobei/test/weilv/browser-dom-smoke.mjs
# Resolve bundled browser libraries before system libraries in this diagnostic.
# The following CI step still launches the real browser under production limits.
RUN npm ci --ignore-scripts --registry=https://registry.npmjs.org \
    && npm run build \
    && node scripts/install-assets.mjs \
    && install -d -m 0700 /root/.camoufox \
    && LD_LIBRARY_PATH=/opt/xiaobei/weilv-browser-assets \
       ldd /opt/xiaobei/weilv-browser-assets/libxul.so > /tmp/weilv-browser-ldd.txt 2>&1 \
    && cat /tmp/weilv-browser-ldd.txt \
    && ! grep -F 'not found' /tmp/weilv-browser-ldd.txt
