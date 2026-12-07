// Linux CI only: real managed browser, fully intercepted local creator fixtures.
// This is not a live-platform or real-account acceptance test.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {launchBrowser} from 'file:///opt/xiaobei/browser/dist/driver/sdk.js';

const source = readFileSync('/opt/xiaobei/deploy/weilv/domestic_dom.js', 'utf8');
// Keep valid chunk CRCs: Gecko rejects a corrupt IDAT instead of showing media.
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=', 'base64');
const browser = await launchBrowser({headless: true});
const context = await browser.newContext();
let unexpectedNetwork = 0;
try {
  for (const platform of ['douyin', 'xiaohongshu']) {
    const page = await context.newPage();
    const host = platform === 'douyin' ? 'creator.douyin.com' : 'creator.xiaohongshu.com';
    const ownerLabel = platform === 'douyin' ? '抖音号' : '小红书号';
    const officialLink = platform === 'douyin' ? 'https://www.douyin.com/note/123456789' :
      'https://www.xiaohongshu.com/explore/0123456789abcdef01234567';
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.hostname !== host || route.request().resourceType() !== 'document') {
        unexpectedNetwork++;
        return route.abort();
      }
      await route.fulfill({contentType: 'text/html; charset=utf-8', body: `<!doctype html><html><body>
        <div class="user-info">${ownerLabel}：fixture-account</div>
        <input type="file" accept="image/png,image/jpeg">
        <input class="d-text" placeholder="${platform === 'douyin' ? '添加作品标题' : '填写标题'}">
        <div class="tiptap" contenteditable="true" style="width:300px;height:100px"></div>
        <label><input type="checkbox">含有AI生成内容</label>
        <div class="image-item img-container"></div><button id="publish">发布</button><output id="count">0</output>
        <script>
          document.querySelector('input[type=file]').addEventListener('change',e=>{
            const image=document.createElement('img');image.src=URL.createObjectURL(e.target.files[0]);
            image.style.width='40px';image.style.height='40px';document.querySelector('.image-item').append(image);
          });
          document.querySelector('#publish').addEventListener('click',()=>{
            const count=document.querySelector('#count');count.textContent=String(Number(count.textContent)+1);
            const panel=document.createElement('div');panel.className='publish-success';
            panel.textContent='发布成功';const link=document.createElement('a');link.href=${JSON.stringify(officialLink)};
            link.textContent='查看作品';panel.append(link);document.body.append(panel);
          });
        </script></body></html>`});
    });
    await page.goto('https://' + host + '/publish/publish');
    const job = {accountId: 'fixture-account', draftNonce: 'fixture-'+platform, kind: 'image',
      title: '采购规格核对', caption: '第一行采购说明\n第二行采购说明', declaration: 'ai',
      files: [{name: 'owned.png', bytes: png.length, sha256: createHash('sha256').update(png).digest('hex')}]};
    const dom = action => page.evaluate(`(${source})(${JSON.stringify({platform, action, payload: job})})`);
    assert.equal((await dom('inspect')).accountId, 'fixture-account');
    const watched = await dom('watch-upload');
    await page.locator(watched.selector).setInputFiles({name: 'owned.png', mimeType: 'image/png', buffer: png});
    await page.locator('.image-item img').evaluate(image => image.decode());
    let ready = false;
    for (let n = 0; n < 50; n++) {
      if ((await dom('upload-status')).ready) { ready = true; break; }
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    if (!ready) {
      console.log('Fixture file hashing probe:', JSON.stringify(await page.evaluate(async () => {
        const file = document.querySelector('input[type=file]').files[0];
        let stage = 'array-buffer';
        try {
          const bytes = await file.arrayBuffer();
          stage = 'sha256';
          const hashed = await crypto.subtle.digest('SHA-256', bytes);
          stage = 'hex-encoding';
          const view = new DataView(hashed);
          return {ok: true, bytes: bytes.byteLength, sha256: Array.from({length: view.byteLength}, (_, index) =>
            view.getUint8(index).toString(16).padStart(2, '0')).join('')};
        } catch (error) {
          return {ok: false, stage, name: error.name, message: error.message};
        }
      })));
      // This isolated fixture has only owned test bytes and a synthetic account.
      // Report enough state to distinguish event/hash and preview failures.
      console.log('Fixture upload diagnostic:', JSON.stringify(await page.evaluate(() => ({
        secureContext: isSecureContext, hasSubtle: !!globalThis.crypto?.subtle,
        marker: window.__weilvDraft || null,
        selected: [...document.querySelector('input[type=file]').files]
          .map(file => ({name: file.name, bytes: file.size})),
        previews: [...document.querySelectorAll('.image-item img')]
          .map(image => ({complete: image.complete, width: image.naturalWidth,
            visible: !!image.getClientRects().length, src: image.currentSrc || image.src})),
      }))));
    }
    assert.equal(ready, true, platform + ' selected bytes and decoded preview must both be ready');
    assert.equal((await dom('fill')).ok, true);
    for (let n = 0; n < 4; n++) if ((await dom('declare-ai')).ready) break;
    const verified = await dom('verify');
    assert.equal(verified.ready, true);
    job.mediaSignature = verified.mediaSignature;
    assert.equal((await dom('submit')).clicked, true);
    assert.equal((await dom('submit')).error, 'DRAFT_CHANGED_NO_SUBMISSION');
    assert.equal(await page.locator('#count').innerText(), '1');
    const receipt = await dom('result');
    assert.equal(receipt.accepted, true);
    assert.equal(receipt.url, officialLink);
    await page.close();
  }
  assert.equal(unexpectedNetwork, 0);
  console.log('Managed browser DOM fixtures passed for both platforms; no live-platform acceptance claimed.');
} finally {
  await context.close();
  await browser.close();
}
