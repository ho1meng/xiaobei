#!/usr/bin/env python3
"""Self-hosted domestic creator transport. No signing service or cookie export."""
from __future__ import annotations

import argparse
import contextlib
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
PLATFORMS = {
    "douyin": {"home": "https://creator.douyin.com/creator-micro/home",
               "upload": "https://creator.douyin.com/creator-micro/content/upload"},
    "xiaohongshu": {"home": "https://creator.xiaohongshu.com/creator/home",
                    "upload": "https://creator.xiaohongshu.com/publish/publish"},
}
FINAL = {"published", "human_confirmed", "abandoned"}
SAFE_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}\Z")


class LocalError(RuntimeError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def real_path(path):
    path = Path(path)
    if not path.is_absolute() or any(p.is_symlink() for p in (path, *path.parents)):
        raise LocalError("UNSAFE_STATE_PATH")
    return path


def configured(name):
    value = os.environ.get(name, "")
    if not value:
        raise LocalError("MISSING_" + name)
    return real_path(value)


def write_json(path, value):
    real_path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".staged-" + secrets.token_hex(8))
    with staged.open("x", encoding="utf-8") as stream:
        os.chmod(staged, 0o600)
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(staged, path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def read_json(path, default=None):
    real_path(path)
    if not path.exists():
        return default
    if not path.is_file() or path.stat().st_mode & 0o077:
        raise LocalError("PRIVATE_STATE_PERMISSIONS_REQUIRED")
    try:
        return json.loads(path.read_text())
    except (ValueError, OSError) as exc:
        raise LocalError("STATE_CORRUPT") from exc


class Store:
    def __init__(self, root):
        self.root = real_path(root)

    @contextlib.contextmanager
    def lock(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = real_path(self.root / "operation.lock")
        with path.open("a") as handle:
            os.chmod(path, 0o600)
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise LocalError("DOMESTIC_OPERATION_BUSY") from exc
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def load(self):
        result = read_json(self.root / "ledger.json", {"version": 1, "bindings": {}, "jobs": {}})
        if (not isinstance(result, dict) or result.get("version") != 1
                or not isinstance(result.get("jobs"), dict) or not isinstance(result.get("bindings"), dict)):
            raise LocalError("STATE_CORRUPT")
        return result

    def save(self, ledger):
        write_json(self.root / "ledger.json", ledger)


def plan(path, workspace, platform):
    # Request paths and every media component stay inside the explicit workspace.
    path = real_path(path)
    workspace = real_path(workspace)
    try:
        path.relative_to(workspace)
    except ValueError as exc:
        raise LocalError("REQUEST_OUTSIDE_WORKSPACE") from exc
    if path.stat().st_size > 65536:
        raise LocalError("REQUEST_TOO_LARGE")
    try:
        value = json.loads(path.read_text())
    except (ValueError, OSError) as exc:
        raise LocalError("INVALID_REQUEST_JSON") from exc
    keys = {"requestId", "accountId", "kind", "title", "caption", "media", "declaration"}
    if not isinstance(value, dict) or set(value) != keys:
        raise LocalError("INVALID_REQUEST_FIELDS")
    for key in ["requestId", "accountId"]:
        if not isinstance(value[key], str) or not SAFE_ID.fullmatch(value[key]):
            raise LocalError("INVALID_" + key.upper())
    if value["kind"] not in {"image", "video"} or value["declaration"] not in {"ai", "none"}:
        raise LocalError("INVALID_MEDIA_KIND_OR_DECLARATION")
    if value["kind"] == "video":
        raise LocalError("VIDEO_APPROVAL_AND_COVER_FLOW_NOT_IMPLEMENTED")
    if (not isinstance(value["title"], str) or not 1 <= len(value["title"].strip()) <= 20
            or value["title"].strip() != value["title"] or "\n" in value["title"]
            or not isinstance(value["caption"], str) or len(value["caption"]) > 1000):
        raise LocalError("INVALID_CONTENT_LENGTH")
    text = value["title"] + "\n" + value["caption"]
    if re.search(r"https?://|\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|(?<!\d)1[3-9]\d{9}(?!\d)", text):
        raise LocalError("EXTERNAL_CONTACT_IN_PUBLIC_CONTENT")
    for name in ["XIAOBEI_DOMESTIC_WECHAT_ID", "XIAOBEI_DOMESTIC_PHONE", "XIAOBEI_MODEL_API_KEY"]:
        private = os.environ.get(name, "")
        if private and private in text:
            raise LocalError("PRIVATE_VALUE_IN_PUBLIC_CONTENT")
    value["caption"] = value["caption"].replace("\r\n", "\n").strip()
    names = value["media"]
    limit = 1 if value["kind"] == "video" else (9 if platform == "xiaohongshu" else 35)
    if not isinstance(names, list) or not 1 <= len(names) <= limit or len(set(map(str, names))) != len(names):
        raise LocalError("INVALID_MEDIA_COUNT")
    files = []
    for name in names:
        if not isinstance(name, str) or Path(name).is_absolute() or ".." in Path(name).parts:
            raise LocalError("MEDIA_OUTSIDE_WORKSPACE")
        media = real_path(workspace / name)
        suffixes = {".mp4", ".mov"} if value["kind"] == "video" else {".jpg", ".jpeg", ".png", ".webp"}
        max_bytes = (100 if value["kind"] == "video" else 20) * 1024 * 1024
        if not media.is_file() or media.suffix.lower() not in suffixes or not 0 < media.stat().st_size <= max_bytes:
            raise LocalError("INVALID_MEDIA_FILE")
        with media.open("rb") as stream:
            checksum = hashlib.file_digest(stream, "sha256").hexdigest()
        files.append({"path": str(media), "name": media.name, "bytes": media.stat().st_size, "sha256": checksum})
    semantic = {key: value[key] for key in ["accountId", "kind", "title", "caption", "declaration"]}
    semantic.update(platform=platform, media=[file["sha256"] for file in files])
    return {**value, "platform": platform, "files": files, "fingerprint": digest(semantic)}


def campaign_request(store, workspace, platform, product, day):
    workspace = real_path(workspace)
    binding = store.load()["bindings"].get(platform)
    if not binding:
        raise LocalError("ACCOUNT_BINDING_REQUIRED")
    source = read_json(workspace / "operations/launch-content/domestic-reviewed.json")
    if not source or source.get("reviewed") is not True or source.get("published") is not False or source.get("language") != "zh-CN":
        raise LocalError("REVIEWED_DOMESTIC_CONTENT_REQUIRED")
    rows = [row for row in source.get("drafts", []) if row.get("product") == product]
    if len(rows) != 1:
        raise LocalError("REVIEWED_PRODUCT_NOT_UNIQUE")
    row = rows[0][platform]
    manifest = read_json(workspace / "business_knowledge/assets/manifest.json")
    if not isinstance(manifest, list):
        raise LocalError("REVIEWED_MEDIA_MANIFEST_REQUIRED")
    assets = {item["path"]: item for item in manifest}
    for name in row["assets"]:
        if name not in assets or assets[name].get("domesticApproved") is not True:
            raise LocalError("MEDIA_NOT_APPROVED_FOR_DOMESTIC")
    value = {"requestId": "domestic-" + day + "-" + platform + "-" + product,
             "accountId": binding["accountId"], "kind": "image", "title": row["title"],
             "caption": "\n\n".join(row[key].strip() for key in ["body", "cta", "hashtags"] if row.get(key)),
             "media": row["assets"], "declaration": "ai"}
    path = real_path(workspace / "operations/publication-requests" / (value["requestId"] + ".json"))
    previous = read_json(path)
    if previous is not None and previous != value:
        raise LocalError("EXISTING_CAMPAIGN_REQUEST_DIFFERS")
    if previous is None:
        write_json(path, value)
    request = plan(path, workspace, platform)
    for file, name in zip(request["files"], row["assets"]):
        if file["sha256"] != assets[name]["sha256"]:
            raise LocalError("REVIEWED_ASSET_CHECKSUM_MISMATCH")
    return {"ok": True, "requestFile": str(path), "requestId": request["requestId"],
            "requiresRelay": False, "publishAttempted": False}


class Browser:
    """Use the installation's one managed browser. Never attach a user browser."""
    def __init__(self, platform, home):
        spec = importlib.util.spec_from_file_location("weilv_browser_bridge", ROOT / "browser/bridge/xiaobei_browser.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.bridge = module
        self.platform = platform
        self.home = real_path(home)
        self.session = "weilv-" + platform
        self.token = None

    def call(self, action, params=None, request_id=None):
        try:
            return self.bridge.request(action, params, session=self.session, runtime_root=ROOT / "browser",
                                       home=self.home, launch_args=("--persistent", "--headed"),
                                       lease_token=self.token, request_id=request_id)
        except self.bridge.BrowserError as exc:
            # Messages can contain page/form data; only safe categories leave this layer.
            code = exc.code if re.fullmatch(r"[A-Z_]{2,80}", exc.code) else "BROWSER_FAILED"
            raise LocalError(code) from None

    @contextlib.contextmanager
    def lease(self):
        self.call("start")
        self.token = self.call("lease.acquire", {"ttlMs": 3600000})["leaseToken"]
        try:
            yield
        finally:
            try:
                self.call("lease.release")
            finally:
                self.token = None

    def open(self, url):
        return self.call("open", {"url": url})

    def dom(self, action, payload=None):
        source = (HERE / "domestic_dom.js").read_text()
        expression = "(" + source + ")(" + json.dumps({"platform": self.platform, "action": action,
                                                        "payload": payload or {}}, ensure_ascii=False) + ")"
        data = self.call("eval", {"expression": expression})
        result = data.get("result")
        if not isinstance(result, dict):
            raise LocalError("INVALID_BROWSER_RESULT")
        if result.get("error"):
            raise LocalError(result["error"] if re.fullmatch(r"[A-Z_]{2,80}", str(result["error"])) else "DOM_FAILED")
        return result

    def upload(self, selector, files):
        return self.call("upload", {"selector": selector, "paths": [file["path"] for file in files]})


class Transport:
    def __init__(self, store, platform, browser):
        self.store, self.platform, self.browser = store, platform, browser

    def key(self, request_id):
        if not SAFE_ID.fullmatch(request_id):
            raise LocalError("INVALID_REQUEST_ID")
        return self.platform + ":" + request_id

    def pending(self, ledger, excluding=None):
        return any(key != excluding and job["state"] not in FINAL
                   for key, job in ledger["jobs"].items())

    def claim_browser(self, ledger):
        if ledger.get("browserSlot") not in {None, self.platform}:
            raise LocalError("OTHER_PLATFORM_BROWSER_AWAITS_COMPLETION")
        ledger["browserSlot"] = self.platform
        self.store.save(ledger)

    def release_browser(self, ledger):
        if ledger.get("browserSlot") not in {None, self.platform}:
            raise LocalError("OTHER_PLATFORM_BROWSER_AWAITS_COMPLETION")
        self.browser.call("stop")  # Preserve its persistent profile and login.
        ledger.pop("browserSlot", None)
        self.store.save(ledger)

    def status(self):
        ledger = self.store.load()
        return {"ok": True, "transport": "selfhosted-browser", "requiresRelay": False,
                "binding": ledger["bindings"].get(self.platform),
                "browserSlot": ledger.get("browserSlot"),
                "jobs": [{"requestId": j["requestId"], "state": j["state"],
                          "submissionAttempted": j["submissionAttempted"], "url": j.get("url")}
                         for j in ledger["jobs"].values() if j["platform"] == self.platform],
                "implementation": {"login": True, "imagePublish": True, "videoPublish": False,
                                   "inboxRead": False, "messageSend": False, "nativeLeadCard": False},
                "realAccountAcceptanceVerified": False}

    def check(self, login=False):
        ledger = self.store.load()
        if self.pending(ledger):
            raise LocalError("PUBLICATION_PENDING_USE_RECEIPT")
        self.claim_browser(ledger)
        with self.browser.lease():
            self.browser.open(PLATFORMS[self.platform]["home"])
            result = self.browser.dom("inspect")
            result.update(transport="selfhosted-browser", requiresRelay=False)
            if login and result.get("status") != "ready":
                target = self.store.root / (self.platform + "-login.png")
                self.browser.call("screenshot", {"path": str(real_path(target))})
                target.chmod(0o600)
                result["manualLoginScreenshot"] = str(target)
        if result.get("status") == "ready":
            self.release_browser(ledger)
        return result

    def bind(self, account_id):
        if not SAFE_ID.fullmatch(account_id):
            raise LocalError("INVALID_ACCOUNT_ID")
        ledger = self.store.load()
        if self.pending(ledger):
            raise LocalError("PUBLICATION_PENDING_USE_RECEIPT")
        old = ledger["bindings"].get(self.platform)
        if old and old["accountId"] != account_id:
            raise LocalError("ACCOUNT_REBIND_REQUIRES_SEPARATE_INSTANCE")
        self.claim_browser(ledger)
        with self.browser.lease():
            self.browser.open(PLATFORMS[self.platform]["home"])
            identity = self.assert_owner(account_id)
        ledger["bindings"][self.platform] = {"accountId": account_id, "boundAt": now(),
                                              "ownerLink": identity.get("ownerLink")}
        self.store.save(ledger)
        self.release_browser(ledger)
        return {"ok": True, "accountId": account_id, "platform": self.platform, "publishVerified": False}

    def assert_owner(self, account_id):
        binding = self.store.load()["bindings"].get(self.platform) or {}
        result = self.browser.dom("inspect", {"accountId": account_id, "ownerLink": binding.get("ownerLink")})
        if result.get("status") != "ready":
            raise LocalError(result.get("status", "ACCOUNT_UNAVAILABLE").upper())
        if result.get("accountId") != account_id:
            raise LocalError("ACCOUNT_MISMATCH")
        return result

    def prepare(self, request):
        ledger = self.store.load()
        key = self.key(request["requestId"])
        if key in ledger["jobs"]:
            job = ledger["jobs"][key]
            if job["fingerprint"] != request["fingerprint"]:
                raise LocalError("REQUEST_ID_CONTENT_MISMATCH")
            return self.public(job, reused=True)
        for job in ledger["jobs"].values():
            if job["fingerprint"] == request["fingerprint"] and not (
                    job["state"] == "abandoned" and not job["submissionAttempted"]):
                raise LocalError("DUPLICATE_CONTENT_USE_ORIGINAL_RECEIPT")
        if self.pending(ledger):
            raise LocalError("PUBLICATION_PENDING_USE_RECEIPT")
        binding = ledger["bindings"].get(self.platform)
        if not binding or binding["accountId"] != request["accountId"]:
            raise LocalError("ACCOUNT_BINDING_REQUIRED")
        self.check_legacy()
        self.claim_browser(ledger)
        job = {**request, "state": "preparing", "createdAt": now(), "submissionAttempted": False,
               "draftNonce": secrets.token_hex(20), "ownerLink": binding.get("ownerLink")}
        ledger["jobs"][key] = job
        self.store.save(ledger)
        try:
            with self.browser.lease():
                self.browser.open(PLATFORMS[self.platform]["home"])
                self.assert_owner(job["accountId"])
                self.browser.open(PLATFORMS[self.platform]["upload"])
                self.browser.dom("select-kind", job)
                watched = self.browser.dom("watch-upload", job)
                self.browser.upload(watched["selector"], job["files"])
                self.wait(lambda: self.browser.dom("upload-status", job).get("ready"), 180)
                self.browser.dom("fill", job)
                if job["declaration"] == "ai":
                    self.wait(lambda: self.browser.dom("declare-ai", job).get("ready"), 8)
                check = self.browser.dom("verify", job)
                if not check.get("ready"):
                    raise LocalError("DRAFT_VERIFICATION_FAILED")
                job.update(state="prepared", preparedAt=now(), mediaSignature=check["mediaSignature"])
                self.store.save(ledger)
        except LocalError as exc:
            job.update(state="preparation_blocked", error=exc.code)
            self.store.save(ledger)
            raise
        return self.public(job)

    @staticmethod
    def wait(predicate, timeout):
        end = time.monotonic() + timeout
        while True:
            if predicate():
                return
            if time.monotonic() >= end:
                raise LocalError("PAGE_NOT_READY_MANUAL_REVIEW_REQUIRED")
            time.sleep(1)

    def check_legacy(self):
        # Read receipts only. Do not import old clients or read their credentials.
        state = self.store.root.parent
        candidates = [state / "douyin-api/publication.json"] if self.platform == "douyin" else []
        if self.platform == "douyin":
            browser_home = self.browser.home
            candidates.append(browser_home.parent / "publications/douyin-video.json")
        for path in candidates:
            previous = read_json(path)
            if previous and previous.get("state") not in {"confirmed", "published", "cancelled"}:
                raise LocalError("LEGACY_PUBLICATION_REQUIRES_RECONCILIATION")

    def publish(self, request_id):
        ledger = self.store.load()
        job = ledger["jobs"].get(self.key(request_id))
        if not job:
            raise LocalError("REQUEST_NOT_FOUND")
        if job["submissionAttempted"] or job["state"] in FINAL:
            return self.public(job, reused=True)
        if job["state"] != "prepared":
            raise LocalError("PREPARED_DRAFT_REQUIRED")
        for other in ledger["jobs"].values():
            if other is job or other["platform"] != self.platform or not other["submissionAttempted"]:
                continue
            submitted = datetime.fromisoformat(other["submittedAt"])
            if (datetime.now(timezone.utc) - submitted).total_seconds() < 86400:
                raise LocalError("ONE_SUBMISSION_PER_PLATFORM_PER_DAY")
        for file in job["files"]:
            path = real_path(file["path"])
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != file["sha256"]:
                    raise LocalError("MEDIA_CHANGED_AFTER_PREPARATION")
        with self.browser.lease():
            self.assert_owner(job["accountId"])
            check = self.browser.dom("verify", job)
            if not check.get("ready") or check.get("mediaSignature") != job["mediaSignature"]:
                raise LocalError("DRAFT_CHANGED_NO_SUBMISSION")
            # fsync the intent BEFORE dispatch. A crash, timeout or uncertain click
            # can never trigger a second submission, including under a new ID.
            job.update(state="submission_unknown", submissionAttempted=True, submittedAt=now())
            self.store.save(ledger)
            try:
                result = self.browser.dom("submit", job)
                if not result.get("clicked"):
                    raise LocalError("SUBMISSION_OUTCOME_UNKNOWN")
                job["state"] = "submitted"
                self.store.save(ledger)
            except LocalError:
                return self.public(job)
        return self.public(job)

    def receipt(self, request_id):
        ledger = self.store.load()
        job = ledger["jobs"].get(self.key(request_id))
        if not job:
            raise LocalError("REQUEST_NOT_FOUND")
        if not job["submissionAttempted"] or job["state"] in FINAL:
            return self.public(job)
        with self.browser.lease():
            result = self.browser.dom("result", job)
        if result.get("accepted"):
            job.update(state="accepted_unresolved", accepted=True)
            if result.get("url"):
                job.update(state="published", url=valid_url(self.platform, result["url"]))
            self.store.save(ledger)
            if job["state"] == "published":
                self.release_browser(ledger)
        return self.public(job)

    def close(self, request_id, url=None, confirmation=None):
        ledger = self.store.load()
        job = ledger["jobs"].get(self.key(request_id))
        if not job:
            raise LocalError("REQUEST_NOT_FOUND")
        if url:
            if not confirmation or not confirmation.strip() or not job["submissionAttempted"]:
                raise LocalError("HUMAN_PUBLICATION_CONFIRMATION_REQUIRED")
            job.update(state="human_confirmed", url=valid_url(self.platform, url),
                       humanConfirmation=confirmation, automaticVerification=False)
        else:
            if job["submissionAttempted"]:
                raise LocalError("UNKNOWN_SUBMISSION_CANNOT_BE_ABANDONED")
            job.update(state="abandoned")
        self.store.save(ledger)
        self.release_browser(ledger)
        return self.public(job)

    @staticmethod
    def public(job, reused=False):
        return {"ok": job["state"] in {"prepared", "published", "human_confirmed", "abandoned"},
                "requestId": job["requestId"], "state": job["state"], "platform": job["platform"],
                "transport": "selfhosted-browser", "requiresRelay": False, "reused": reused,
                "submissionAttempted": job["submissionAttempted"], "url": job.get("url"),
                "automaticVerification": job["state"] == "published", "publicVisibilityVerified": False,
                "next": "receipt; never republish an uncertain submission" if job["submissionAttempted"] else "publish or abandon"}


def valid_url(platform, value):
    parsed = urlsplit(value)
    host = "www.douyin.com" if platform == "douyin" else "www.xiaohongshu.com"
    pattern = r"/(video|note)/[0-9]+/?" if platform == "douyin" else r"/(explore|discovery/item)/[a-fA-F0-9]{24}/?"
    if (parsed.scheme != "https" or parsed.hostname != host or parsed.port not in {None, 443}
            or parsed.username or parsed.password or not re.fullmatch(pattern, parsed.path)):
        raise LocalError("INVALID_OFFICIAL_PUBLICATION_URL")
    return "https://" + host + parsed.path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=PLATFORMS)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ["status", "login", "check", "stop"]:
        commands.add_parser(name)
    bind = commands.add_parser("bind")
    bind.add_argument("--account-id", required=True)
    create = commands.add_parser("create-request")
    create.add_argument("--product", choices=["escargots", "fish", "duck"], required=True)
    create.add_argument("--date", default=datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat())
    for name in ["preview", "prepare"]:
        command = commands.add_parser(name)
        command.add_argument("--request-file", type=Path, required=True)
    for name in ["publish", "receipt", "abandon", "confirm-published"]:
        command = commands.add_parser(name)
        command.add_argument("--id", required=True)
        if name in {"publish", "abandon"}:
            command.add_argument("--confirm", action="store_true")
        if name == "confirm-published":
            command.add_argument("--url", required=True)
            command.add_argument("--confirmation", required=True)
    unsupported = commands.add_parser("unsupported")
    unsupported.add_argument("--operation", required=True)
    args = parser.parse_args(argv)
    if args.command == "unsupported":
        raise LocalError("CAPABILITY_NOT_IMPLEMENTED_WITHOUT_VENDOR")
    if args.command == "preview":
        request = plan(args.request_file, configured("XIAOBEI_DOMESTIC_WORKSPACE"), args.platform)
        result = {"ok": True, "preview": True, "requestId": request["requestId"], "files": len(request["files"]),
                  "fingerprint": request["fingerprint"], "requiresRelay": False, "publishAttempted": False}
    else:
        store = Store(configured("XIAOBEI_DOMESTIC_STATE"))
        browser = Browser(args.platform, configured("XIAOBEI_BROWSER_HOME"))
        transport = Transport(store, args.platform, browser)
        with store.lock():
            if args.command == "status":
                result = transport.status()
            elif args.command == "stop":
                ledger = store.load()
                if transport.pending(ledger):
                    raise LocalError("PUBLICATION_PENDING_USE_RECEIPT")
                transport.release_browser(ledger)
                result = {"ok": True, "browserStopped": True, "persistentProfilePreserved": True}
            elif args.command in {"login", "check"}:
                result = transport.check(login=args.command == "login")
            elif args.command == "bind":
                result = transport.bind(args.account_id)
            elif args.command == "create-request":
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.date):
                    raise LocalError("INVALID_CAMPAIGN_DATE")
                datetime.strptime(args.date, "%Y-%m-%d")
                result = campaign_request(store, configured("XIAOBEI_DOMESTIC_WORKSPACE"), args.platform, args.product, args.date)
            elif args.command == "prepare":
                result = transport.prepare(plan(args.request_file, configured("XIAOBEI_DOMESTIC_WORKSPACE"), args.platform))
            elif args.command == "publish":
                if not args.confirm:
                    raise LocalError("EXISTING_PUBLICATION_AUTHORIZATION_REQUIRED")
                result = transport.publish(args.id)
            elif args.command == "receipt":
                result = transport.receipt(args.id)
            else:
                if args.command == "abandon" and not args.confirm:
                    raise LocalError("CONFIRM_LOCAL_ABANDONMENT_REQUIRED")
                result = transport.close(args.id, getattr(args, "url", None), getattr(args, "confirmation", None))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 3


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except Exception as exc:
        code = exc.code if isinstance(exc, LocalError) else "LOCAL_TRANSPORT_ERROR"
        print(json.dumps({"ok": False, "error": code, "transport": "selfhosted-browser", "requiresRelay": False}))
        sys.exit(2)
