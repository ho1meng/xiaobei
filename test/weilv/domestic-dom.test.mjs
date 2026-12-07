import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import {createHash, webcrypto} from 'node:crypto';

const source = readFileSync(new URL('../../deploy/weilv/domestic_dom.js', import.meta.url), 'utf8');
function fixture(platform = 'douyin') {
  const button = {innerText: '发布', disabled: false, getClientRects: () => [1], getAttribute: () => null,
    click() { this.clicks = (this.clicks || 0) + 1; }};
  const header = {innerText: (platform === 'douyin' ? '抖音号' : '小红书号') + '：owned-account',
    getClientRects: () => [1], querySelectorAll: () => []};
  const title = {value: '采购规格核对', getClientRects: () => [1]};
  const caption = {innerText: '采购需求', getClientRects: () => [1]};
  const image = {complete: true, naturalWidth: 100, currentSrc: 'blob:owned-image', getClientRects: () => [1]};
  const p = {draftNonce: 'nonce-one', accountId: 'owned-account', title: title.value,
    caption: caption.innerText, kind: 'image', declaration: 'none', mediaSignature: '["blob:owned-image"]',
    files: [{name: 'owned.png', bytes: 20, sha256: 'checksum'}]};
  const window = {__weilvDraft: {nonce: p.draftNonce, owner: p.accountId,
    selected: [{name: 'owned.png', bytes: 20, sha256: 'checksum'}], submitted: false}};
  const storage = new Map();
  const context = {window, URL, location: {protocol: 'https:', hostname: platform === 'douyin' ? 'creator.douyin.com' : 'creator.xiaohongshu.com',
    origin: 'https://creator.douyin.com', pathname: '/creator-micro/content/upload'},
    HTMLTextAreaElement: class {}, HTMLInputElement: class {},
    sessionStorage: {getItem: k => storage.get(k), setItem: (k,v) => storage.set(k,v)},
    document: {body: {innerText: 'editor'}, querySelectorAll(selector) {
      if (selector.startsWith('[data-testid="user-info"]')) return [header];
      if (selector.startsWith('input[placeholder')) return [title];
      if (selector === 'div[contenteditable="true"]' || selector.startsWith('.tiptap')) return [caption];
      if (selector.startsWith('[class*="image-item"]') || selector.startsWith('.img-container')) return [image];
      if (selector === 'button,[role="button"]') return [button];
      return [];
    }}};
  const run = vm.runInNewContext('('+source+')', context);
  return {p, context, window, button, header, title, caption, image,
    run: (action, payload = p) => run({platform, action, payload})};
}

test('editor verifies the owner, selected media bytes, text and same draft nonce', async () => {
  const f = fixture();
  assert.equal((await f.run('verify')).ready, true);
  for (const update of [{draftNonce: 'other'}, {accountId: 'other'}, {title: 'changed'}, {caption: 'changed'}])
    assert.equal((await f.run('verify', {...f.p, ...update})).ready, false);
  f.window.__weilvDraft.selected[0].sha256 = 'wrong-file';
  assert.equal((await f.run('verify')).ready, false);
  assert.equal(f.button.clicks || 0, 0);
});

test('upload hashes actual binary bytes across realms and rejects a different file', async () => {
  for (const length of [0, 1, 55, 56, 64, 257]) {
    const f = fixture();
    const bytes = Buffer.from(Array.from({length}, (_, index) => index % 256));
    const file = {name: 'owned.png', size: bytes.length,
      arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength)};
    let changed;
    const input = {files: [file], addEventListener: (event, listener) => {
      assert.equal(event, 'change'); changed = listener;
    }};
    const query = f.context.document.querySelectorAll;
    f.context.document.querySelectorAll = selector => selector.startsWith('input[type="file"]') ? [input] : query(selector);
    // WebCrypto returns an ArrayBuffer from another realm, as Gecko does.
    f.context.crypto = webcrypto;
    f.p.files = [{name: file.name, bytes: file.size, sha256: createHash('sha256').update(bytes).digest('hex')}];
    const watched = await f.run('watch-upload');
    assert.equal(watched.ok, true);
    await changed();
    assert.equal((await f.run('upload-status')).ready, true, 'actual selected bytes: ' + length);
    assert.equal(f.window.__weilvDraft.selected[0].sha256, f.p.files[0].sha256);
    f.p.files[0].sha256 = '0'.repeat(64);
    assert.equal((await f.run('upload-status')).ready, false);
  }
});

test('submit is unique and persists its own navigation marker before one click', async () => {
  const f = fixture();
  assert.equal((await f.run('submit')).clicked, true);
  assert.equal(f.button.clicks, 1);
  assert.equal(JSON.parse(f.context.sessionStorage.getItem('weilv-publication-intent')).nonce, f.p.draftNonce);
  assert.equal((await f.run('submit')).error, 'DRAFT_CHANGED_NO_SUBMISSION');
  assert.equal(f.button.clicks, 1);
});

test('unrelated page text does not establish the owner of the editor', async () => {
  const f = fixture();
  f.header.innerText = 'Account';
  f.context.document.body.innerText = 'customer message: 抖音号：owned-account';
  assert.equal((await f.run('inspect')).status, 'account_identity_unavailable');
  assert.equal((await f.run('submit')).error, 'DRAFT_CHANGED_NO_SUBMISSION');
});

test('ambiguous owners and duplicate publish buttons cannot submit', async () => {
  const f = fixture();
  f.header.innerText += '\n抖音号：other-account';
  assert.equal((await f.run('inspect')).status, 'account_ambiguous');
  f.header.innerText = '抖音号：owned-account';
  const query = f.context.document.querySelectorAll;
  f.context.document.querySelectorAll = s => s === 'button,[role="button"]' ? [f.button, {...f.button}] : query(s);
  assert.equal((await f.run('submit')).error, 'PUBLISH_CONTROL_MISSING_OR_AMBIGUOUS');
  assert.equal(f.button.clicks || 0, 0);
});

test('login, origin changes and missing AI declaration block submission', async () => {
  const f = fixture();
  f.context.location.hostname = 'example.invalid';
  assert.equal((await f.run('submit')).error, 'UNEXPECTED_PLATFORM_ORIGIN');
  f.context.location.hostname = 'creator.douyin.com';
  f.context.location.pathname = '/login';
  assert.equal((await f.run('submit')).error, 'LOGIN_REQUIRED');
  f.context.location.pathname = '/creator-micro/content/upload';
  assert.equal((await f.run('verify', {...f.p, declaration: 'ai'})).ready, false);
  assert.equal(f.button.clicks || 0, 0);
});

test('an old post link or success-free navigation is not a publication receipt', async () => {
  const f = fixture();
  await f.run('submit');
  delete f.window.__weilvDraft;
  const result = await f.run('result');
  assert.equal(result.accepted, false);
  assert.equal(result.url, null);
});

test('Xiaohongshu uses its own origin, account label and editor controls', async () => {
  const f = fixture('xiaohongshu');
  assert.equal((await f.run('verify')).ready, true);
  assert.equal((await f.run('submit')).clicked, true);
  assert.equal(f.button.clicks, 1);
});

test('only a previously ID-bound profile link may identify the editor owner', async () => {
  const f = fixture();
  const own = 'https://www.douyin.com/user/owned-profile';
  f.header.innerText = '味律食品';
  f.header.querySelectorAll = s => s === 'a[href]' ? [{href: own}] : [];
  assert.equal((await f.run('inspect')).accountId, null);
  assert.equal((await f.run('verify', {...f.p, ownerLink: own})).ready, true);
  assert.equal((await f.run('verify', {...f.p, ownerLink: own+'-other'})).ready, false);
});
