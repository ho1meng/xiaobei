// Runs inside the official creator page. No HTTP client, cookies or signing API.
async function ({platform, action, payload: p}) {
  const host = platform === 'douyin' ? 'creator.douyin.com' : 'creator.xiaohongshu.com';
  if (location.protocol !== 'https:' || location.hostname !== host) return {error: 'UNEXPECTED_PLATFORM_ORIGIN'};
  const visible = e => !!e?.getClientRects().length;
  const nodes = (s, root = document) => [...root.querySelectorAll(s)];
  const unique = (s, filter = visible) => {
    const found = nodes(s).filter(filter);
    if (found.length !== 1) throw new Error('CONTROL_MISSING_OR_AMBIGUOUS');
    return found[0];
  };
  const normal = text => String(text ?? '').replace(/\r\n/g, '\n').trim();
  const text = e => normal(e.innerText || e.textContent);
  const clickText = (labels, root = document) => {
    const found = nodes('button,[role="button"],label,[role="tab"],.creator-tab,.tab-item,span', root)
      .filter(e => visible(e) && !e.disabled && labels.includes(text(e)) &&
        (!e.children.length || e.matches('button,[role="button"],label,[role="tab"]')));
    const targets = [...new Set(found.map(e => e.closest('button,[role="button"],label,[role="tab"]') || e))];
    if (targets.length !== 1) return false;
    targets[0].click();
    return true;
  };
  const pageText = normal(document.body?.innerText);
  const challenge = nodes('iframe[src*="captcha"],[class*="captcha"],[class*="verify-dialog"],[role="dialog"]')
    .some(e => visible(e) && (e.tagName === 'IFRAME' || /验证码|安全验证|身份验证|扫码验证|人脸识别|滑块/.test(text(e))));
  const login = /(?:^|\/)login(?:\/|$)/.test(location.pathname) ||
    (!challenge && /扫码登录|手机验证码登录|登录后使用/.test(pageText));
  // Owner IDs only come from the official account header/profile or home page.
  // Never match IDs from other creators' posts, comments or conversation text.
  const ownerRoots = nodes('[data-testid="user-info"],[class*="user-info"],[class*="account-info"],[class*="userInfo"],[class*="accountInfo"]')
    .filter(visible);
  if (/\/(?:creator-micro\/home|creator\/home)\/?$/.test(location.pathname)) ownerRoots.push(document.body);
  const ids = new Set();
  const idPattern = platform === 'douyin' ? /抖音号\s*[:：]\s*([\w.-]+)/g : /(?:小红书号|小红书ID|用户ID)\s*[:：]\s*([\w.-]+)/g;
  for (const root of ownerRoots) for (const m of text(root).matchAll(idPattern)) ids.add(m[1]);
  const ownLinks = new Set();
  for (const root of ownerRoots) for (const link of nodes('a[href]', root)) {
    try {
      const url = new URL(link.href, location.origin);
      if (url.protocol === 'https:' && !url.username && !url.password &&
          (platform === 'douyin' ? url.hostname === 'www.douyin.com' && /^\/user\/[\w.-]+\/?$/.test(url.pathname) :
            url.hostname === 'www.xiaohongshu.com' && /^\/user\/profile\/[a-fA-F0-9]{24}\/?$/.test(url.pathname)))
        ownLinks.add(url.origin + url.pathname);
    } catch {}
  }
  const ownerLink = ownLinks.size === 1 ? [...ownLinks][0] : null;
  // A link can act as an alias only after bind observed the explicit account ID
  // together with that same link in the owner's official profile. A display
  // name or arbitrary link elsewhere on the page is never sufficient.
  const accountId = ids.size === 1 ? [...ids][0] : ids.size === 0 && ownerLink && ownerLink === p.ownerLink ? p.accountId : null;
  const status = challenge ? 'verification_required' : login ? 'login_required' :
    ids.size > 1 ? 'account_ambiguous' : accountId ? 'ready' : 'account_identity_unavailable';
  if (action === 'inspect') return {ok: status === 'ready', status, accountId, ownerLink, url: location.origin + location.pathname};
  if (challenge || login) return {error: challenge ? 'VERIFICATION_REQUIRED' : 'LOGIN_REQUIRED'};
  try {
    if (action === 'select-kind') {
      const labels = p.kind === 'image' ? (platform === 'douyin' ? ['发布图文'] : ['上传图文']) : ['上传视频', '发布视频'];
      const selector = p.kind === 'image' ? 'input[type="file"][accept*="image"]' : 'input[type="file"][accept*="video"]';
      if (nodes(selector).length !== 1 && !clickText(labels)) return {error: 'MEDIA_TAB_UNAVAILABLE'};
      return {ok: true};
    }
    if (action === 'watch-upload') {
      const selector = p.kind === 'image' ? 'input[type="file"][accept*="image"]' : 'input[type="file"][accept*="video"]';
      const input = unique(selector, () => true);
      // Bind the selected bytes, not only a filename or an unrelated thumbnail.
      const marker = {nonce: p.draftNonce, owner: p.accountId, selected: [], media: null, submitted: false};
      window.__weilvDraft = marker;
      input.addEventListener('change', async () => {
        try {
          const selected = [...input.files];
          marker.selected = await Promise.all(selected.map(async file => {
            const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
            // Gecko Xrays forbid indexed/iterated access to a foreign TypedArray.
            // DataView's native byte reader keeps the hash in the isolated world.
            const view = new DataView(digest);
            const sha256 = Array.from({length: view.byteLength}, (_, index) =>
              view.getUint8(index).toString(16).padStart(2, '0')).join('');
            return {name: file.name, bytes: file.size, sha256};
          }));
        } catch { marker.uploadError = true; }
      }, {once: true});
      return {selector, ok: true};
    }
    const titleSelector = platform === 'douyin' ?
      'input[placeholder="添加作品标题"],input[placeholder*="填写作品标题"]' :
      'input[placeholder*="填写标题"],input[placeholder*="添加标题"],input.d-text';
    const captionSelector = platform === 'douyin' ? 'div[contenteditable="true"]' :
      '.tiptap[contenteditable="true"],.ql-editor[contenteditable="true"],textarea[placeholder*="正文"]';
    const readCaption = e => normal(e instanceof HTMLTextAreaElement ? e.value : e.innerText);
    const mediaView = () => {
      if (p.kind === 'video') return nodes('video').filter(visible)
        .filter(e => e.currentSrc && e.readyState >= 2).map(e => e.currentSrc);
      const selector = platform === 'douyin' ?
        '[class*="image-item"] img,[class*="image-card"] img,[class*="image-preview"] img' :
        '.img-container img,.image-item img,.uploaded-image img,[class*="image-card"] img';
      return [...new Set(nodes(selector).filter(visible).filter(e => e.complete && e.naturalWidth > 0)
        .map(e => e.currentSrc || e.src).filter(Boolean))];
    };
    const aiDeclared = () => {
      if (p.declaration === 'none') return true;
      const label = /内容由AI生成|含有AI生成内容|AI生成内容|使用了AI工具/;
      const checked = nodes('label,[role="checkbox"],[role="radio"]').filter(visible).some(e =>
        label.test(text(e)) && (e.getAttribute('aria-checked') === 'true' ||
          !!e.querySelector('input:checked') || e.matches('input:checked')));
      const summary = nodes('[class*="declare"],[class*="declaration"]').filter(visible).some(e =>
        !e.closest('[role="dialog"]') && label.test(text(e)) && !/请选择|未声明/.test(text(e)) &&
        !e.querySelector('input[type="radio"],input[type="checkbox"]'));
      return checked || summary;
    };
    const selectedMatches = () => {
      const marker = window.__weilvDraft;
      return marker && marker.nonce === p.draftNonce && marker.owner === p.accountId && !marker.uploadError &&
        JSON.stringify(marker.selected) === JSON.stringify(p.files.map(({name, bytes, sha256}) => ({name, bytes, sha256})));
    };
    if (action === 'upload-status') {
      const media = mediaView();
      const busy = nodes('[role="progressbar"],[class*="upload-loading"],[class*="upload-progress"]').some(visible);
      return {ready: !!selectedMatches() && media.length === p.files.length && !busy};
    }
    if (action === 'fill') {
      if (!selectedMatches()) return {error: 'UPLOADED_MEDIA_MISMATCH'};
      const title = unique(titleSelector);
      const caption = unique(captionSelector);
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
      setter.call(title, p.title);
      title.dispatchEvent(new Event('input', {bubbles: true}));
      title.dispatchEvent(new Event('change', {bubbles: true}));
      caption.focus();
      if (caption instanceof HTMLTextAreaElement) {
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(caption, p.caption);
        caption.dispatchEvent(new Event('input', {bubbles: true}));
      } else {
        const range = document.createRange(); range.selectNodeContents(caption);
        const selection = window.getSelection(); selection.removeAllRanges(); selection.addRange(range);
        document.execCommand('insertText', false, p.caption);
      }
      return {ok: true};
    }
    if (action === 'declare-ai') {
      if (aiDeclared()) {
        const dialogs = nodes('[role="dialog"]').filter(visible).filter(e => /声明/.test(text(e)));
        if (dialogs.length === 1) clickText(['确定'], dialogs[0]);
        return {ready: !nodes('[role="dialog"]').some(e => visible(e) && /声明/.test(text(e)))};
      }
      const dialogs = nodes('[role="dialog"]').filter(visible).filter(e => /声明/.test(text(e)));
      if (dialogs.length > 1) return {error: 'DECLARATION_CONTROL_AMBIGUOUS'};
      if (dialogs.length === 1) {
        if (!clickText(['内容由AI生成', '含有AI生成内容', '使用了AI工具'], dialogs[0])) return {error: 'AI_DECLARATION_UNAVAILABLE'};
        return {ready: false};
      }
      if (!clickText(['请选择自主声明', '自主声明', '内容声明', '含有AI生成内容', '使用了AI工具']))
        return {error: 'AI_DECLARATION_UNAVAILABLE'};
      return {ready: false};
    }
    const verification = () => {
      const media = mediaView();
      const signature = JSON.stringify(media);
      const fields = unique(titleSelector).value === p.title && readCaption(unique(captionSelector)) === normal(p.caption);
      const ready = status === 'ready' && accountId === p.accountId && !!selectedMatches() &&
        !window.__weilvDraft.submitted && fields && aiDeclared() && media.length === p.files.length &&
        !nodes('[role="dialog"],[role="progressbar"],[class*="upload-loading"]').some(visible);
      return {ready, mediaSignature: signature};
    };
    if (action === 'verify') return verification();
    if (action === 'submit') {
      const checked = verification();
      if (!checked.ready || checked.mediaSignature !== p.mediaSignature) return {error: 'DRAFT_CHANGED_NO_SUBMISSION'};
      const buttons = nodes('button,[role="button"]').filter(e => visible(e) && !e.disabled &&
        e.getAttribute('aria-disabled') !== 'true' && ['发布', '立即发布'].includes(text(e)));
      if (buttons.length !== 1) return {error: 'PUBLISH_CONTROL_MISSING_OR_AMBIGUOUS'};
      window.__weilvDraft.submitted = true;
      window.__weilvDraft.submittedAt = Date.now();
      sessionStorage.setItem('weilv-publication-intent', JSON.stringify({nonce: p.draftNonce,
        owner: p.accountId, submitted: true, submittedAt: window.__weilvDraft.submittedAt}));
      buttons[0].click();
      return {clicked: true};
    }
    if (action === 'result') {
      const marker = window.__weilvDraft || JSON.parse(sessionStorage.getItem('weilv-publication-intent') || 'null');
      // A toast alone, a navigation, or an old post link never proves this job.
      if (!marker || marker.nonce !== p.draftNonce || !marker.submitted || marker.owner !== p.accountId ||
          status !== 'ready' || accountId !== p.accountId)
        return {accepted: false, unknown: true};
      const roots = nodes('[class*="publish-success"],[class*="publishSuccess"],[role="status"],.d-message-success')
        .filter(e => visible(e) && /发布成功|笔记发布成功|提交成功/.test(text(e)));
      const candidates = new Set();
      const pattern = platform === 'douyin' ? /^https:\/\/www\.douyin\.com\/(?:video|note)\/[0-9]+(?:\?|$)/ :
        /^https:\/\/www\.xiaohongshu\.com\/(?:explore|discovery\/item)\/[a-fA-F0-9]{24}(?:\?|$)/;
      for (const root of roots) for (const a of nodes('a[href]', root)) if (pattern.test(a.href)) candidates.add(a.href);
      return {accepted: roots.length > 0, url: candidates.size === 1 ? [...candidates][0] : null};
    }
    return {error: 'UNSUPPORTED_DOM_ACTION'};
  } catch {
    return {error: 'PAGE_LAYOUT_UNRECOGNIZED'};
  }
}
