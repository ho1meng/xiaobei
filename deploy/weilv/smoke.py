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
    cli = ["docker", "exec", container, "node", "/opt/xiaobei/browser/dist/cli.js", "--session", "ci-smoke", "--no-geoip"]
    subprocess.run(cli + ["start", "--json"], check=True)
    subprocess.run(cli + ["open", "about:blank", "--json"], check=True)
    subprocess.run(cli + ["snapshot", "--json"], check=True)
    subprocess.run(cli + ["stop", "--json"], check=True)
    print("WEILV gateway, default container isolation and browser checks passed. Model/account/inquiry checks remain separate.")
except Exception:
    subprocess.run(compose + ["logs", "--tail", "100"], check=False)
    raise
finally:
    # Keep test volumes; only retire the containers belonging to this CI project.
    subprocess.run(compose + ["down"], check=False)
