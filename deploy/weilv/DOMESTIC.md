# Self-hosted domestic creator transport

This deployment selects `XIAOBEI_DOMESTIC_TRANSPORT=selfhosted-browser` and
`XIAOBEI_VENDOR_SERVICES=disabled`. Douyin and Xiaohongshu publishing wrappers
invoke `deploy/weilv/domestic.py` before importing the old API clients. Vendor
signing calls fail before credential loading, budget/cache access or HTTP.
`OFB_KEY` is neither required nor injected into this instance.

The implementation uses the installation's managed Camoufox bridge and the
official creator pages. It adds no browser package, private signing algorithm,
cookie exporter, CAPTCHA solver or paid middleware. Login profiles remain in the
instance browser volume. Its own bindings and ledger are under
`/root/.openclaw/weilv-domestic/`. A global lock and a persistent browser slot serialize both platforms. A pending
login or publication reserves that slot. A finished check/receipt stops its
browser while retaining the profile; another platform cannot start concurrently.

## Commands

Use `douyin-publish` for Douyin and `xhs-publish` for Xiaohongshu. Commands in the
selected transport have the same syntax:

```sh
douyin-publish status
douyin-publish login
douyin-publish check
douyin-publish bind --account-id <observed-public-account-id>
douyin-publish create-request --product escargots
douyin-publish preview --request-file /root/.openclaw/workspace-main/operations/post.json
douyin-publish prepare --request-file /root/.openclaw/workspace-main/operations/post.json
douyin-publish publish --id <requestId> --confirm
douyin-publish receipt --id <requestId>
```

Login opens the official creator home, leaves its persistent browser available
in the private noVNC view and, if needed, returns a private screenshot. A person
completes QR login, account registration, terms, SMS and identity checks there.
The adapter never sends an SMS or accepts a login agreement. Bind only the actual
owner ID observed by `check`; a display name, other creator's ID or a prior app
login does not establish the runtime owner. A bound instance cannot switch
accounts. Pending publications block navigation/relogin. Complete a pending login on its
original platform or use `stop` to retire only that browser and retain its profile.
`stop` cannot discard a pending publication.

The UTF-8 request JSON contains exactly:

```json
{
  "requestId": "campaign-date-product",
  "accountId": "observed-public-account-id",
  "kind": "image",
  "title": "采购规格核对",
  "caption": "请通过平台私信说明产品、预计箱数和收货城市。",
  "media": ["business_knowledge/assets/owned-product.png"],
  "declaration": "ai"
}
```

`create-request` builds this JSON from one of the reviewed campaign product pairs
(`escargots`, `fish`, `duck`), the actual bound account and reviewed image hashes.
It reports the request path, never uploads or publishes, and refuses changed or
unapproved media. The main agent may also create a fresh reviewed request with
the same schema for new original content. Reusing an identical first-post draft
on a later date does not bypass the duplicate-content guard.

Keep requests and media within `XIAOBEI_DOMESTIC_WORKSPACE`. Media paths are
relative, cannot traverse symlinks, and must refer to owned reviewed images.
Request IDs are durable: changing an existing request is rejected. Equivalent
content and media hashes under a new ID are also rejected. Preparation uploads
and fills the editor but never clicks Publish. Check real AI declaration controls
when `declaration=ai`; an unavailable control blocks publication. Use `none` only
when the content actually needs no AI declaration under the applicable rules.

`publish --confirm` uses existing publication authorization, rechecks the account,
editor, selected file hashes, declaration, media previews and same draft nonce,
and fsyncs its intent before clicking once. At most one submission per platform
per rolling 24 hours is permitted. A timeout, verification dialog, navigation or
missing ID cannot trigger replay. Do not edit the ledger or change request IDs to
retry. `receipt` only observes this job; it never clicks Publish. A matching
success panel with the official link establishes an accepted work, while public
visibility remains unverified. Missing identity or changed layout blocks actions
instead of guessing controls.

Before submission, `abandon --id <id> --confirm` closes a local draft and retains
its history. After an uncertain submission it is unavailable. Once a person has
confirmed the actual work, `confirm-published --id <id> --url <official-url>
--confirmation <confirmation-text>` retains that evidence separately from
automatic verification. Never mark a failed or unknown job as published merely
to release a lock.

## Capability boundaries and acceptance

Implemented: session inspection/login, immutable account binding, image draft
preparation, one-time submission and receipt handling. Offline tests exercise
these branches and DOM fixtures; they do not establish compatibility with a live
account or the current platform UI. Perform runtime login, correct-owner, draft,
declaration, one real publication and receipt acceptance before enabling a daily
publication task. Keep `publishVerified=false` until that evidence exists.

Video approval/dual-cover integration, private inbox/history, replies, native
lead cards, searching and creator metrics are not implemented for this new
transport. Legacy wrappers report unsupported when vendor services are disabled;
they do not silently use Relay. Saving a business WeChat ID or phone does not
enable a native lead component or WeChat inbox. Preserve confirmed product facts,
prepared domestic content, overseas English assets and inquiry drafts separately.

The shared GitLab host is unchanged by this source modification. Build and run the
custom image with its restricted Compose file; do not use the upstream privileged
Compose or compile the engine on the shared host.
