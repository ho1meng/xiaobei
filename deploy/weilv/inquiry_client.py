#!/usr/bin/env python3
"""Runtime-only client for the dedicated first-party inquiry connector."""
import argparse
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

ORIGIN = "https://weilvfoods-inquiry-agent.ho1meng000.workers.dev"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["health", "list", "record"])
    parser.add_argument("--status", default="new")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--after")
    parser.add_argument("--id")
    parser.add_argument("--file", type=Path)
    args = parser.parse_args()
    # This process receives only the fixed Compose runtime.env or the current
    # project's explicit env loader. Never search global stores or other apps.
    if os.environ.get("WEILV_INSTANCE") != "weilv-20261206-v1":
        raise ValueError("verified WEILV runtime environment required")
    if os.environ.get("INQUIRY_AUTOMATION_URL") != ORIGIN:
        raise ValueError("dedicated INQUIRY_AUTOMATION_URL missing or mismatched")
    token = os.environ.get("INQUIRY_AUTOMATION_TOKEN", "")
    if not 43 <= len(token) <= 96:
        raise ValueError("INQUIRY_AUTOMATION_TOKEN missing from private runtime.env")
    method, body = "GET", None
    if args.command == "health":
        route = "/v1/health"
    elif args.command == "list":
        query = {"status": args.status, "limit": args.limit}
        if args.after:
            query["after"] = args.after
        route = "/v1/leads?" + urlencode(query)
    else:
        if not args.id or not args.file:
            raise ValueError("record requires --id and --file")
        path = args.file.resolve(strict=True)
        path.relative_to(Path.cwd().resolve())
        if args.file.is_symlink() or path.stat().st_size > 16384:
            raise ValueError("event must be a small real workspace file")
        body = json.dumps(json.loads(path.read_text()), ensure_ascii=False).encode()
        route, method = "/v1/leads/" + args.id, "PUT"
    request = Request(ORIGIN + route, data=body, method=method, headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "User-Agent": "WEILV-Inquiry-Agent/1.0",
    })
    try:
        with build_opener(NoRedirect).open(request, timeout=30) as response:
            data = response.read(2 * 1024 * 1024 + 1)
            if len(data) > 2 * 1024 * 1024:
                raise ValueError("connector response exceeded size limit")
            result = json.loads(data)
    except HTTPError as error:
        print(json.dumps({"ok": False, "httpStatus": error.code,
                          "action": "reread_state" if error.code == 409 else "record_exception"}))
        return 1
    except URLError:
        print(json.dumps({"ok": False, "error": "connector_unavailable",
                          "action": "retry_same_event_later"}))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError):
        print(json.dumps({"ok": False, "error": "invalid_runtime_configuration_or_input"}))
        sys.exit(2)
