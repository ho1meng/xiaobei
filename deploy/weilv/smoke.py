#!/usr/bin/env python3
"""CI-only runtime checks. Uses a dummy model key and never invokes a model."""
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parent
image = os.environ["WEILV_TEST_IMAGE"]
if not image.startswith("xiaobei:weilv-"):
    raise SystemExit("expected a locally built WEILV image")
for path, content in [(ROOT / "runtime.env", "XIAOBEI_MODEL_BASE_URL=https://api.muzeai.top/v1\nXIAOBEI_MODEL_ID=gpt-6.1-sol\nXIAOBEI_MODEL_API_KEY=ci-dummy-not-a-real-key\n"), (ROOT / "image.env", "XIAOBEI_IMAGE=" + image + "\n")]:
    with path.open("x") as stream:
        os.chmod(path, 0o600)
        stream.write(content)
compose = ["docker", "compose", "--env-file", str(ROOT / "image.env"), "-f", str(ROOT / "compose.json")]


def run(args):
    return subprocess.check_output(args, text=True).strip()


def startup_diagnostics(container):
    # This container is created by this CI job with a dummy key and no platform
    # sessions. Read bounded startup logs only, never registry JSON or env files.
    program = r'''
from pathlib import Path
root = Path('/root/.camoufox-cli/profiles')
logs = sorted(root.glob('runtime/v1/*/*.log'), key=lambda p: p.stat().st_mtime)[-4:]
logs += [Path('/tmp/xiaobei-xvfb.log'), Path('/tmp/xiaobei-fluxbox.log')]
for path in logs:
    if path.is_file() and not path.is_symlink():
        with path.open('rb') as stream:
            stream.seek(max(0, path.stat().st_size - 16000))
            text = stream.read(16000).decode('utf-8', errors='replace')
        print('\nCI startup log: ' + str(path) + '\n' + text)
'''
    subprocess.run(["docker", "exec", container, "python3", "-c", program], check=False, timeout=20)


container = None
try:
    subprocess.run(compose + ["config", "--quiet"], check=True)
    subprocess.run(compose + ["up", "-d", "--no-build"], check=True)
    container = run(compose + ["ps", "-q", "xiaobei"])
    end = time.monotonic() + 180
    while time.monotonic() < end:
        health = run(["docker", "inspect", "--format", "{{.State.Health.Status}}", container])
        if health == "healthy":
            break
        if health == "unhealthy":
            raise RuntimeError("gateway failed container health checks")
        time.sleep(3)
    else:
        raise RuntimeError("gateway health timeout")
    inspected = json.loads(run(["docker", "inspect", container]))[0]
    host = inspected["HostConfig"]
    assert host["NanoCpus"] == 1500000000
    assert host["Memory"] == 3072 * 1024 * 1024
    assert host["ReadonlyRootfs"] and not host["Privileged"]
    assert host["CapDrop"] == ["ALL"] and not host.get("CapAdd")
    assert all(p["HostIp"] == "127.0.0.1" for bindings in host["PortBindings"].values() for p in bindings)
    assert all(m["Type"] in {"volume", "tmpfs"} for m in inspected["Mounts"])
    volumes = {m["Name"]: m["Destination"] for m in inspected["Mounts"] if m["Type"] == "volume"}
    assert volumes == {
        "xiaobei-weilv-openclaw": "/root/.openclaw",
        "xiaobei-weilv-browser": "/root/.camoufox-cli/profiles",
    }
    selected = dict(item.split('=', 1) for item in inspected['Config']['Env'])
    assert selected['XIAOBEI_VENDOR_SERVICES'] == 'disabled'
    assert selected['XIAOBEI_DOMESTIC_TRANSPORT'] == 'selfhosted-browser'
    assert not selected.get('OFB_KEY')
    for platform in ['douyin', 'xiaohongshu']:
        status = json.loads(run(['docker','exec',container,'python3','-B',
            '/opt/xiaobei/deploy/weilv/domestic.py',platform,'status']))
        assert status['requiresRelay'] is False and status['binding'] is None
        assert status['implementation']['messageSend'] is False
    subprocess.run(["docker", "exec", container, "test", "-d", "/root/.camoufox"], check=True)
    cli = ["docker", "exec", container, "node", "/opt/xiaobei/browser/dist/cli.js", "--session", "ci-smoke", "--no-geoip"]
    subprocess.run(cli + ["start", "--json"], check=True)
    subprocess.run(cli + ["open", "about:blank", "--json"], check=True)
    subprocess.run(cli + ["snapshot", "--json"], check=True)
    subprocess.run(cli + ["stop", "--json"], check=True)
    fixture = ROOT.parents[1] / 'test/weilv/browser-dom-smoke.mjs'
    subprocess.run(['docker','exec','-i',container,'node','--input-type=module','-'],
                   input=fixture.read_text(), text=True, check=True, timeout=180)
    print("WEILV gateway, default container isolation and browser checks passed. Model/account/inquiry checks remain separate.")
except Exception:
    if container:
        startup_diagnostics(container)
    subprocess.run(compose + ["logs", "--tail", "100"], check=False)
    raise
finally:
    # Keep test volumes; only retire the containers belonging to this CI project.
    subprocess.run(compose + ["down"], check=False)
