// Shared helpers, inlined into every scene by mk-scene.sh after scenes/_project.js
// (which defines `const PROJECT = { ... }`). Runs inside Playwright MCP's run_code
// sandbox: no require/import, helpers do not persist between calls, and every async
// callback must catch its own errors.
const sleep = ms => new Promise(r => setTimeout(r, ms));
const W = 1440, H = 810;            // CSS viewport; captured at DPR 2 = 2880x1620
const RX = `http://127.0.0.1:${PROJECT.port || 8765}`;
// The receiver only accepts requests that carry its per-run token. mk-scene.sh, mk-lib.sh and rec.mjs
// put RX_TOKENS (port -> token, from recordings/.rx-token) in front of this file.
const RX_TOKEN = (typeof RX_TOKENS === 'object' && RX_TOKENS && RX_TOKENS[String(PROJECT.port || 8765)]) || PROJECT.rxToken || '';
const RX_HEADERS = { 'x-rx-token': RX_TOKEN };
function rxPost(path, body) {
  if (!RX_TOKEN) throw new Error('no frame receiver token: start frame-receiver.mjs first, then re-run mk-scene.sh (or mk-lib.sh and its _lib.run.js)');
  return api.post(`${RX}${path}`, body === undefined ? { headers: RX_HEADERS }
    : { data: JSON.stringify(body), headers: { ...RX_HEADERS, 'content-type': 'application/json' } });
}
const ctx = page.context().browser().contexts().find(c => c !== page.context());
if (!ctx) throw new Error('2x recording context missing; run setup-context first');
const api = ctx.request;

const findTab = part => ctx.pages().find(p => p.url().includes(part));
async function openTab(url) { const p = await ctx.newPage(); await p.setViewportSize({ width: W, height: H }); await p.goto(url); return p; }
async function tabFor(part, url) { return findTab(part) || openTab(url || `https://${part}`); }

// Throws when the page drifted to another URL (redirects, wrong channel, logout).
function ensure(p, part) { if (!p.url().includes(part)) throw new Error(`expected ${part}, on ${p.url()}`); }

async function prep(p) {
  await p.bringToFront();
  await p.setViewportSize({ width: W, height: H });  // tab switches can reset the viewport
  await sleep(600);
  await p.evaluate(CURSOR_FN, CURSOR_STYLE).catch(() => {});
  await p.evaluate(MASK_FN, MASK_CFG);
  if (PROJECT.clutter) await hideClutter(p, PROJECT.clutter);
}

// Hides banners/popups whose text matches any of the given regex sources; stays active.
// An empty list hides nothing: joined into a pattern it would match every element on the page.
async function hideClutter(p, sources) {
  const patterns = (sources || []).filter(source => typeof source === 'string' && source.trim());
  if (!patterns.length) return;
  await p.evaluate(src => {
    const re = new RegExp(src.join('|'));
    const hide = () => {
      for (const el of document.querySelectorAll('div, section, aside, button, [role=button], [role=dialog]')) {
        if (el.dataset.demoHidden || el.children.length > 12) continue;
        const r = el.getBoundingClientRect();
        if (r.height < 12 || r.height > 160) continue;
        if (re.test((el.innerText || '').trim())) { el.dataset.demoHidden = '1'; el.style.setProperty('display', 'none', 'important'); }
      }
    };
    hide();
    if (!window.__demoClutter) { window.__demoClutter = new MutationObserver(hide); window.__demoClutter.observe(document.body, { childList: true, subtree: true }); }
  }, patterns);
}

// Starts a screencast take; returns stop() which flushes frames and returns the receiver summary.
async function record(p, take) {
  const [w, h, dpr] = await p.evaluate(() => [innerWidth, innerHeight, devicePixelRatio]);
  if (w !== W || h !== H || dpr !== 2) throw new Error(`bad viewport ${w}x${h}@${dpr}; call prep(p) first`);
  const started = await rxPost(`/start?take=${encodeURIComponent(take)}`);
  if (!started.ok()) throw new Error(`frame receiver refused start: ${await started.text()}`);
  ctx._recStart = Date.now();
  const cdp = await ctx.newCDPSession(p);
  let chain = Promise.resolve();
  // A refused or failed frame post (full disk, frame cap, receiver gone) would freeze the take
  // silently, so stop() reports them. 'skip' is the receiver dropping a repeat inside 1/30 s: fine.
  let dropped = 0, firstDrop = '';
  const drop = reason => { dropped += 1; if (!firstDrop) firstDrop = reason; };
  cdp.on('Page.screencastFrame', f => {
    cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {});
    chain = chain.then(async () => {
      const res = await rxPost('/frame', { ts: f.metadata.timestamp, b64: f.data });
      const text = await res.text();
      if (!res.ok()) drop(`HTTP ${res.status()}: ${text}`);
      else if (text === 'full') drop('the take reached the receiver frame cap (3 min at 30fps)');
    }).catch(e => drop(e.message));
  });
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 88, maxWidth: W * 2, maxHeight: H * 2 });
  let stopped = false;
  return async () => {
    if (stopped) return null; stopped = true;
    ctx._recStart = null;
    await sleep(300);
    await cdp.send('Page.stopScreencast').catch(() => {});
    await chain; await cdp.detach().catch(() => {});
    const summary = await (await rxPost('/stop')).json();
    if (dropped) throw new Error(`take ${take}: ${dropped} frame${dropped === 1 ? ' was' : 's were'} dropped, first: ${firstDrop}; re-record it`);
    // A headless Chrome started without --force-device-scale-factor=2 reports devicePixelRatio 2 but
    // sends 1x frames, and the cut's zooms come out blurry.
    if (summary.size && summary.size[0] < W * 2) throw new Error(`take ${take}: frames are ${summary.size.join('x')}, not ${W * 2}x${H * 2}; a headless browser needs --force-device-scale-factor=2 (open-window.sh --headless sets it). Restart it and re-record`);
    return summary;
  };
}

// Measures elements for the edit (docs/quality-bar.md W2, Z, H): highlight rects, crop regions and
// zoom focus points, in source px of the 1080p take (CSS px x 1920/1440 = 4/3; the 2x capture is
// scaled to 1920 wide). t = seconds since record() started, about the raw take's time (null before).
// Target the element's text where you can (getByText), since the box is padded around it in the cut.
// Usage: return { ..., scout: await scoutRects(p, { answer: p.getByTestId('answer-figure') }) };
const SOURCE_SCALE = 1920 / W;
async function scoutRects(p, targets) {
  const out = {};
  for (const [name, loc] of Object.entries(targets)) {
    const b = await loc.boundingBox();
    if (!b) throw new Error(`scout target ${name} is not visible`);
    out[name] = { rect: [b.x, b.y, b.width, b.height].map(v => Math.round(v * SOURCE_SCALE)),
      focus: [Math.round((b.x + b.width / 2) * SOURCE_SCALE), Math.round((b.y + b.height / 2) * SOURCE_SCALE)],
      t: ctx._recStart ? Math.round((Date.now() - ctx._recStart) / 100) / 10 : null };
  }
  return out;
}

// Post-encode blur box for secrets the in-page mask cannot catch (canvas, images).
// Pass `since` = now() taken BEFORE the click that reveals the secret.
const now = () => Date.now() / 1000 - 0.2;
async function blur(loc, since, until) {
  const b = await loc.boundingBox();
  if (!b) throw new Error('blur target not visible');
  const res = await rxPost('/blur', { x: b.x, y: b.y, w: b.width, h: b.height, t: since || now(), ...(until ? { until } : {}) });
  if (!res.ok()) throw new Error(`frame receiver refused blur box: ${await res.text()}`);
}
async function blurRect(x, y, w, h, since) {
  const res = await rxPost('/blur', { x, y, w, h, t: since || now() });
  if (!res.ok()) throw new Error(`frame receiver refused blur box: ${await res.text()}`);
}

// Human-looking pointer: eased (slow-fast-slow) along a gentle arc, never a straight constant-speed line.
// The last position lives on ctx because nothing else survives between run_code calls.
const easeInOut = t => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
async function moveHuman(p, x, y, steps = 30) {
  const from = ctx._mouse || { x: W * 0.62, y: H * 0.4 };
  const dist = Math.hypot(x - from.x, y - from.y);
  const n = Math.max(8, Math.round(steps * Math.min(1.4, 0.6 + dist / 900)));
  const bend = Math.min(60, dist * 0.08) * (Math.random() < 0.5 ? -1 : 1);
  const nx = -(y - from.y) / (dist || 1), ny = (x - from.x) / (dist || 1);
  for (let i = 1; i <= n; i++) {
    const t = easeInOut(i / n), arc = Math.sin(Math.PI * t) * bend;
    await p.mouse.move(from.x + (x - from.x) * t + nx * arc, from.y + (y - from.y) * t + ny * arc);
    await sleep(14);
  }
  ctx._mouse = { x, y };
}
async function glide(p, loc, dx = 0.5, dy = 0.5, steps = 30) {
  const b = await loc.boundingBox();
  if (!b) throw new Error('glide target not visible');
  await moveHuman(p, b.x + b.width * dx, b.y + b.height * dy, steps);
  return b;
}
// While a take records, every press is logged so the cut can play a click sound on it.
async function tap(p) {
  if (ctx._recStart) {
    const res = await rxPost('/click', { t: Date.now() / 1000 });
    if (!res.ok()) throw new Error(`frame receiver refused click: ${await res.text()}`);
  }
  await p.mouse.down(); await sleep(70); await p.mouse.up();
}
async function click(p, loc, dx, dy) { await glide(p, loc, dx, dy); await sleep(350); await tap(p); }
async function typeHuman(p, text, delay = 55) { await p.keyboard.type(text, { delay }); }
async function smoothScroll(p, dy, steps = 25) { for (let i = 0; i < steps; i++) { await p.mouse.wheel(0, dy / steps); await sleep(16); } }
async function scrollIntoCenter(p, loc) {
  const top = await loc.evaluate(el => el.getBoundingClientRect().top + scrollY - innerHeight * 0.3);
  await p.evaluate(t => window.scrollTo({ top: t, behavior: 'smooth' }), top);
  await sleep(1200);
}
// Moves the pointer off the content so it does not cover what the viewer should read.
async function park(p, x = W * 0.62, y = H * 0.4) { await moveHuman(p, x, y, 25); }
// Puts the pointer at a resting spot before record() starts (an instant jump, off camera).
async function placeCursor(p, x = W * 0.62, y = H * 0.4) { await p.mouse.move(x, y); ctx._mouse = { x, y }; }

// Visible cursor (headless screencasts have no OS cursor). PROJECT.cursor:
//   'auto'  (default) a large macOS-style arrow that turns into a pointing hand over anything
//           clickable (computed `cursor: pointer`), the way a real pointer does
//   'arrow' always the arrow (developer tools, terminals)
//   'hand'  always the pointing hand
// It is drawn about 1.5x the system size so it still reads once the cut zooms out to the whole
// window, presses in on mousedown and springs back on mouseup. Never a dot or click circle: those
// read as a screen recorder, not a person.
const CURSOR_STYLE = ['arrow', 'hand'].includes(PROJECT.cursor) ? PROJECT.cursor : 'auto';
const CURSOR_FN = style => {
  if (document.getElementById('demo-cursor')) return;
  const ARROW = '<svg width="28" height="40" viewBox="0 0 16 23" xmlns="http://www.w3.org/2000/svg"><path transform="translate(1.5 1.5)" d="M0 0V16.5L4 12.7L6.6 18.9L9.2 17.8L6.6 11.7H12Z" fill="#000" stroke="#fff" stroke-width="1.25" stroke-linejoin="round"/></svg>';
  const HAND = '<svg width="41" height="47" viewBox="0 0 24 28" xmlns="http://www.w3.org/2000/svg"><path d="M8.5 13V3a1.5 1.5 0 0 1 3 0v8.5v-1a1.5 1.5 0 0 1 3 0V12v-.5a1.5 1.5 0 0 1 3 0v1a1.5 1.5 0 0 1 3 0V19c0 3-2 6-5 6h-4.5c-2 0-3-1-4-2.5L3.8 17.8a1.4 1.4 0 0 1 2-2L8.5 18Z" fill="#fff" stroke="#111" stroke-width="1.1" stroke-linejoin="round"/><path d="M11.5 15.5v4M14.5 15.5v4M17.5 15.5v4" stroke="#111" stroke-width="0.9" stroke-linecap="round"/></svg>';
  // [svg, width, height, hotspot x, hotspot y]: the arrow's tip, the hand's fingertip.
  const SHAPES = { arrow: [ARROW, 28, 40, 3.2, 3.2], hand: [HAND, 41, 47, 17.2, 2.7] };
  const c = document.createElement('div'); c.id = 'demo-cursor';
  Object.assign(c.style, { position: 'fixed', left: '-80px', top: '-80px', zIndex: 2147483647, pointerEvents: 'none',
    filter: 'drop-shadow(0 2px 3px rgba(0,0,0,0.28)) drop-shadow(0 0 1px rgba(0,0,0,0.25))',
    transition: 'transform 220ms cubic-bezier(0.34, 1.56, 0.64, 1)' });
  let shown = '';
  const show = name => {
    if (name === shown) return;
    shown = name;
    const [svg, w, h, hx, hy] = SHAPES[name];
    c.innerHTML = svg;
    Object.assign(c.style, { width: w + 'px', height: h + 'px', marginLeft: -hx + 'px', marginTop: -hy + 'px',
      transformOrigin: `${hx}px ${hy}px` });
  };
  show(style === 'hand' ? 'hand' : 'arrow');
  document.body.appendChild(c);
  const clickable = (x, y) => {
    const el = document.elementFromPoint(x, y);
    return !!el && getComputedStyle(el).cursor === 'pointer';
  };
  document.addEventListener('mousemove', e => {
    c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px';
    if (style === 'auto') show(clickable(e.clientX, e.clientY) ? 'hand' : 'arrow');
  }, true);
  document.addEventListener('mousedown', () => {
    c.style.transition = 'transform 90ms ease-out'; c.style.transform = 'scale(0.82)';
  }, true);
  document.addEventListener('mouseup', () => {
    c.style.transition = 'transform 220ms cubic-bezier(0.34, 1.56, 0.64, 1)'; c.style.transform = 'scale(1)';
  }, true);
};

// Blurs secrets inside the page itself, so the blur follows scrolling and animation.
// Re-scans on every DOM change. Extend via PROJECT.maskPatterns (regex sources) / PROJECT.maskLabels
// (literal label text). Both are checked here, in Node, so a bad entry stops the scene before
// anything records instead of throwing inside the page and leaving every secret unmasked.
const nonBlank = list => (list || []).filter(v => typeof v === 'string' && v.trim());
const escapeRegex = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
for (const source of nonBlank(PROJECT.maskPatterns)) {
  try { new RegExp(source); } catch (e) { throw new Error(`PROJECT.maskPatterns entry ${JSON.stringify(source)} is not a valid regex: ${e.message}`); }
}
const MASK_CFG = {
  tokens: [
    '(xapp|xoxb|xoxp|xoxe)-[\\w-]{10,}', '\\bsk-[\\w-]{20,}', '\\bsk_(live|test)_\\w{10,}', '\\bvck_\\w{20,}',
    '\\bgh[pousr]_\\w{20,}', '\\beyJ[\\w-]{10,}\\.[\\w-]{10,}\\.[\\w-]{10,}', '\\b[0-9a-f]{64,}\\b', '\\bAKIA[0-9A-Z]{16}\\b',
    ...nonBlank(PROJECT.maskPatterns),
  ],
  labels: ['Verification Token', 'Signing Secret', 'Client Secret', 'Bot User OAuth Token', 'API key', 'Client ID', 'Secret key', 'Access token', ...nonBlank(PROJECT.maskLabels)].map(escapeRegex),
};
new RegExp(MASK_CFG.tokens.join('|'));
const MASK_FN = cfg => {
  if (window.__maskObs) return;
  const TOKEN = new RegExp(cfg.tokens.join('|'));
  const LABELS = new RegExp(`^(${cfg.labels.join('|')})$`, 'i');
  const mark = el => { if (el && el.style && !el.dataset.masked) { el.dataset.masked = '1'; el.style.setProperty('filter', 'blur(7px)', 'important'); } };
  const scan = () => {
    for (const el of document.querySelectorAll('input, textarea')) if (TOKEN.test(el.value || '')) mark(el);
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const t = n.textContent.trim();
      if (TOKEN.test(t)) mark(n.parentElement);
      if (LABELS.test(t)) {
        const box = n.parentElement.closest('div, section, label, dt, th') || n.parentElement;
        for (const v of box.parentElement ? box.parentElement.querySelectorAll('input, code, pre, span') : []) {
          const val = (v.value || (v.children.length === 0 ? v.textContent : '') || '').trim();
          if (val && val !== t && val.length >= 16 && !/\s/.test(val) && !/^[•*]+$/.test(val)) mark(v);
        }
      }
    }
  };
  scan();
  window.__maskObs = new MutationObserver(scan);
  window.__maskObs.observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['value'] });
};
async function maskSecrets(p) { await p.evaluate(MASK_FN, MASK_CFG); }
// Lists what the mask caught (first 6 chars only) so a scene can assert before recording.
async function maskedSummary(p) { return p.evaluate(() => [...document.querySelectorAll('[data-masked]')].map(e => (e.value || e.textContent || '').slice(0, 6))); }

// Cursor + masking on every page load in the recording context (installed once per context).
if (!ctx._demoInit) {
  ctx._demoInit = true;
  await ctx.addInitScript({ content: `window.addEventListener('DOMContentLoaded', () => { try { (${CURSOR_FN.toString()})(${JSON.stringify(CURSOR_STYLE)}); } catch (e) { console.error('[demo-studio] cursor failed:', e); } try { (${MASK_FN.toString()})(${JSON.stringify(MASK_CFG)}); } catch (e) { console.error('[demo-studio] masking failed, secrets are NOT blurred on this page:', e); } });` });
}
