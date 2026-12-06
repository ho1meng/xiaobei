#!/usr/bin/env python3
"""Initialize a new WEILV instance; preserve an existing instance verbatim."""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import sys

PROFILE = "weilv-20261206-v1"


def write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.open("x", encoding="utf-8") as stream:
        os.chmod(path, 0o600)
        stream.write(text)


def customize(config: dict, gateway_token: str) -> dict:
    config.setdefault("update", {}).update({"checkOnStart": False, "auto": {"enabled": False}})
    defaults = config.setdefault("agents", {}).setdefault("defaults", {})
    defaults["maxConcurrent"] = 1
    defaults.setdefault("subagents", {})["maxConcurrent"] = 1
    defaults.setdefault("heartbeat", {})["every"] = "0m"
    for agent in config["agents"].get("entries", {}).values():
        if "heartbeat" in agent:
            agent["heartbeat"]["every"] = "0m"
    config.setdefault("browser", {}).setdefault("ssrfPolicy", {})["dangerouslyAllowPrivateNetwork"] = False
    fetch_policy = config.setdefault("tools", {}).setdefault("web", {}).setdefault("fetch", {}).setdefault("ssrfPolicy", {})
    fetch_policy["allowRfc2544BenchmarkRange"] = False
    fetch_policy["allowIpv6UniqueLocalRange"] = False
    for channel in config.get("channels", {}).values():
        if isinstance(channel, dict):
            channel["enabled"] = False
    plugins = config.setdefault("plugins", {}).setdefault("entries", {})
    for name in ("awada", "openclaw-weixin"):
        plugins.setdefault(name, {})["enabled"] = False
    config["bindings"] = []
    gateway = config.setdefault("gateway", {})
    gateway.update({"bind": "lan", "port": 18789, "mode": "local"})
    gateway["auth"] = {"mode": "token", "token": gateway_token}
    # Preserve the reviewed provider definitions. Keys are resolved by OpenClaw
    # from the container's dedicated project env; never bake a real key into JSON.
    for provider in config.get("models", {}).get("providers", {}).values():
        provider["apiKey"] = "${AWK_API_KEY}"
    config.setdefault("logging", {}).update({"level": "warn", "consoleLevel": "warn"})
    return config


def initialize(state: Path, seed: Path, overlay: Path) -> dict:
    if state.is_symlink() or not state.is_dir():
        raise ValueError("state must be an existing real directory")
    config_path = state / "openclaw.json"
    marker = state / "weilv-instance.json"
    # Never take over, repair, or upgrade another/partially initialized instance.
    if config_path.exists() or marker.exists():
        if not config_path.is_file() or not marker.is_file():
            raise ValueError("partial instance found; operator review required")
        if json.loads(marker.read_text())["profile"] != PROFILE:
            raise ValueError("existing state belongs to a different profile")
        return {"status": "preserved_existing_state", "profile": PROFILE}
    unexpected = [p for p in state.iterdir() if p.name != ".weilv-init.lock"]
    if unexpected:
        raise ValueError("refusing to overwrite non-empty state")
    template = json.loads((seed / "openclaw.json").read_text())
    for child in seed.iterdir():
        if child.name == "openclaw.json":
            continue
        destination = state / child.name
        if child.is_symlink():
            destination.symlink_to(os.readlink(child))
        elif child.is_dir():
            shutil.copytree(child, destination, symlinks=True)
        else:
            shutil.copy2(child, destination)
    main = state / "workspace-main"
    main.mkdir(exist_ok=True, mode=0o700)
    knowledge = main / "business_knowledge" / "business_knowledge.md"
    if knowledge.is_symlink() or knowledge.parent.is_symlink():
        raise ValueError("seed business knowledge must be a real file/directory")
    # Only a new seed is being customized. Existing volumes returned above.
    knowledge.parent.mkdir(exist_ok=True, mode=0o700)
    knowledge.write_text((overlay / "business-knowledge.md").read_text(), encoding="utf-8")
    os.chmod(knowledge, 0o600)
    (main / "USER.md").write_text(
        "# 服务对象\n\n味律 / WEILV Foods。企业主体：淮安禹希食品有限公司。"
        "中国大陆优先，面向餐饮采购、冻品经销商与食品零售采购。"
        "日常内容和已授权客户跟进自主执行；异常记录后继续其他任务。\n",
        encoding="utf-8",
    )
    mission = main / "missions" / "weilv-acquisition.md"
    write_private(mission, (overlay / "mission.md").read_text())
    agents = main / "AGENTS.md"
    with agents.open("a", encoding="utf-8") as stream:
        stream.write(
            "\n\n## 味律实例任务\n\n"
            "每次运营任务先读 `missions/weilv-acquisition.md` 和业务知识正文。"
            "日常内容及已授权跟进无需逐条审批；缺少业务事实时按任务规则补问或登记异常。"
            "本实例不得运行本地视频渲染、修改宿主服务、安装宿主软件或访问其他服务的数据。"
            "账号、询盘连接器和报价能力须按实际连通结果判断；不能把准备文件当作已启用。\n"
        )
    write_private(config_path, json.dumps(customize(template, secrets.token_urlsafe(32)), ensure_ascii=False, indent=2) + "\n")
    write_private(marker, json.dumps({"profile": PROFILE, "tasksActivated": False, "channelsVerified": False}, indent=2) + "\n")
    return {"status": "initialized", "profile": PROFILE, "tasksActivated": False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, default=Path("/root/.openclaw"))
    parser.add_argument("--seed", type=Path, default=Path("/opt/xiaobei/runtime-seed/openclaw"))
    parser.add_argument("--overlay", type=Path, default=Path(__file__).parent)
    args = parser.parse_args()
    key = os.environ.get("AWK_API_KEY", "").strip()
    if not key or key.startswith(("__FILL_", "<")):
        print("AWK_API_KEY missing from dedicated runtime.env", file=sys.stderr)
        return 2
    if args.state.is_symlink():
        raise ValueError("state may not be a symlink")
    args.state.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(args.state, 0o700)
    with (args.state / ".weilv-init.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        print(json.dumps(initialize(args.state, args.seed, args.overlay)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError) as error:
        print("WEILV initialization stopped: " + str(error), file=sys.stderr)
        sys.exit(1)
