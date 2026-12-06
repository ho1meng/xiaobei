ARG BASE_IMAGE=xiaobei:weilv-base
FROM ${BASE_IMAGE}
COPY deploy/weilv /opt/xiaobei/deploy/weilv
# Camoufox 0.5.9 requires this directory even with an explicit profile.
# Bake the empty application directory before the root filesystem is sealed.
RUN chmod 0755 /opt/xiaobei/deploy/weilv/entrypoint.sh \
    && install -d -m 0700 /root/.camoufox \
    && python3 -c 'import json,os,pathlib; r=pathlib.Path("/opt/xiaobei"); p=json.loads((r/"browser/assets.lock.json").read_text()); a=pathlib.Path("/root/.camoufox-cli/assets")/(p["version"]+"-"+p["release"]); assert a.is_dir(), "browser assets missing"; os.symlink(a,r/"weilv-browser-assets")'
ENV XIAOBEI_BROWSER_ASSETS=/opt/xiaobei/weilv-browser-assets \
    XIAOBEI_BROWSER_HOME=/root/.camoufox-cli/profiles \
    PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["/bin/bash", "/opt/xiaobei/deploy/weilv/entrypoint.sh"]
