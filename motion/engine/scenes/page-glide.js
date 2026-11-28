// pageGlide: a tall page in a flat window under an optional typed caption. The page scrolls inside
// the window in stops; a stop can push the camera in onto a region (rest of the stage dimmed), hold
// and pull back. Optional accent outline rings, sticky (non-scrolling) regions and a cursor.
import { el, px, prog, lerp, clamp01, textBlock, media, panel, cursor, mix } from '../kit.js';

const SCROLL_EASE = [0.55, 0.22, 0.4, 0.79]; // page scroll, 600 ms
const PUSH_EASE = [0.6, 0.25, 0.4, 0.75]; // camera push and pull-back
const FRAME = 1 / 30;

function fail(msg) { throw new Error(`pageGlide: ${msg}`); }

const isRect = (r) => Array.isArray(r) && r.length === 4 && r.every((n) => typeof n === 'number');

function validate(p) {
  if (!p.media) fail('"media" is required (a tall page screenshot or clip)');
  if (p.caption != null && typeof p.caption !== 'string' && typeof p.caption?.text !== 'string') fail('"caption" needs "text"');
  (p.stops || []).forEach((s, i) => {
    if (!s || typeof s.at !== 'number') fail(`stops[${i}].at is required`);
    if ((s.zoom ?? 1) > 1 && !isRect(s.focus)) fail(`stops[${i}].focus [x, y, w, h] is required when zoom > 1`);
  });
  (p.highlights || []).forEach((h, i) => {
    if (!h || typeof h.at !== 'number') fail(`highlights[${i}].at is required`);
    if (!isRect(h.rect)) fail(`highlights[${i}].rect [x, y, w, h] is required`);
  });
  (p.sticky || []).forEach((r, i) => { if (!isRect(r)) fail(`sticky[${i}] must be [x, y, w, h]`); });
  (p.cursor || []).forEach((c, i) => {
    if (!c || typeof c.at !== 'number') fail(`cursor[${i}].at is required`);
    if (!Array.isArray(c.point) || c.point.length !== 2) fail(`cursor[${i}].point [x, y] is required`);
  });
}

/** Window rect in px: under a caption x 0.15-0.85, y 0.22-0.96 (reference); centred without one. */
function windowRect(ctx, withCaption) {
  const [x0, x1] = ctx.portrait ? [0.06, 0.94] : [0.15, 0.85];
  const [y0, y1] = withCaption ? (ctx.portrait ? [0.2, 0.94] : [0.22, 0.96]) : (ctx.portrait ? [0.1, 0.9] : [0.13, 0.87]);
  return { x: x0 * ctx.W, y: y0 * ctx.H, w: (x1 - x0) * ctx.W, h: (y1 - y0) * ctx.H };
}

function buildCaption(ctx, root, p) {
  if (!p.caption) return null;
  const cap = typeof p.caption === 'string' ? { text: p.caption } : p.caption;
  const b = textBlock(ctx, root, cap.text, { size: 'body', maxWidth: ctx.W * (ctx.portrait ? 0.88 : 0.6), maxLines: 2 });
  b.node.style.left = px(ctx.W / 2 - b.width / 2);
  b.node.style.top = px(ctx.H * (ctx.portrait ? 0.1 : 0.115) - b.height / 2);
  b.node.style.zIndex = '2';
  const at = cap.at != null ? ctx.sec(cap.at) : 0;
  b.typeCue(at);
  return (t) => b.reveal(t, at);
}

/** The page: one scrolling image, plus sticky regions copied from the unscrolled page on top. */
function buildPage(ctx, body, p, pageW, pageH) {
  const layer = el('div', { position: 'absolute', left: '0', top: '0', width: px(pageW), height: px(pageH) }, body);
  const views = [media(ctx, layer, p.media, { height: px(pageH), objectFit: 'fill' })];
  const fixed = el('div', { position: 'absolute', inset: '0', pointerEvents: 'none' }, body);
  for (const [x, y, w, h] of p.sticky || []) {
    const box = el('div', { position: 'absolute', left: px(x * pageW), top: px(y * pageH), width: px(w * pageW), height: px(h * pageH), overflow: 'hidden' }, fixed);
    views.push(media(ctx, box, p.media, { left: px(-x * pageW), top: px(-y * pageH), width: px(pageW), height: px(pageH), objectFit: 'fill' }));
  }
  return { layer, fixed, update: (t) => views.forEach((v) => v.update(t)) };
}

const inside = (r, s) => r[0] >= s[0] && r[1] >= s[1] && r[0] + r[2] <= s[0] + s[2] && r[1] + r[3] <= s[1] + s[3];

/** Accent outline rings that fade in over 4 frames; rings inside a sticky region do not scroll. */
function buildRings(ctx, page, p, pageW, pageH, dur) {
  const u1080 = ctx.H / 1080;
  const gap = 3 * u1080, line = Math.max(2, 2.5 * u1080);
  return (p.highlights || []).map((h) => {
    const [x, y, w, hh] = h.rect;
    const parent = (p.sticky || []).some((s) => inside(h.rect, s)) ? page.fixed : page.layer;
    const node = el('div', { position: 'absolute', left: px(x * pageW - gap), top: px(y * pageH - gap), width: px(w * pageW + gap * 2), height: px(hh * pageH + gap * 2), borderRadius: px(8 * u1080), boxShadow: `inset 0 0 0 ${px(line)} ${ctx.accent}`, opacity: '0', pointerEvents: 'none' }, parent);
    const at = ctx.sec(h.at), until = h.until != null ? ctx.sec(h.until) : Infinity;
    if (at < dur) ctx.cue(at, 'tick', -8);
    return (t) => { node.style.opacity = String(prog(t, at, 4 * FRAME, [0, 0, 1, 1]) * (1 - prog(t, until, 4 * FRAME, [0, 0, 1, 1]))); };
  });
}

/** Scroll value in source px: 0..1 is a share of the scroll range, larger numbers are source px. */
function scrollPx(v, maxSrc) { return Math.max(0, Math.min(maxSrc, v <= 1 ? v * maxSrc : v)); }

/**
 * Timeline from the stops: scroll moves (600 ms) and camera moves. A stop with zoom pushes in after its
 * scroll ends, holds for `hold` if given, then pulls back; a later stop with zoom 1 also pulls back.
 */
function plan(ctx, p, geo) {
  const pushSec = (p.pushMs ?? 700) / 1000, scrollSec = (p.scrollMs ?? 600) / 1000;
  const scrolls = [], cams = [];
  let y = scrollPx(p.scroll ?? 0, geo.maxSrc) * geo.k, zoomed = false;
  for (const s of p.stops || []) {
    let t = ctx.sec(s.at);
    if (s.scroll != null) {
      const to = scrollPx(s.scroll, geo.maxSrc) * geo.k;
      if (Math.abs(to - y) > 0.5) { scrolls.push({ t, dur: scrollSec, from: y, to }); t += scrollSec; y = to; }
    }
    const zoom = s.zoom ?? 1;
    if (zoom > 1) {
      const [fx, fy, fw, fh] = s.focus;
      const focus = [geo.x + (fx + fw / 2) * geo.pageW, geo.y + (fy + fh / 2) * geo.pageH - y];
      cams.push({ t, dur: pushSec, zoom, focus, dim: s.dim ?? 0 });
      zoomed = true;
      if (s.hold != null) { cams.push({ t: t + pushSec + ctx.sec(s.hold), dur: pushSec, zoom: 1 }); zoomed = false; }
    } else if (zoomed) { cams.push({ t, dur: pushSec, zoom: 1 }); zoomed = false; }
  }
  return { scrolls, cams, startY: scrollPx(p.scroll ?? 0, geo.maxSrc) * geo.k };
}

function scrollAt(t, tl) {
  let y = tl.startY;
  for (const s of tl.scrolls) if (t >= s.t) y = lerp(s.from, s.to, prog(t, s.t, s.dur, SCROLL_EASE));
  return y;
}

/** Camera: screen point `a` is drawn at the frame centre, scaled by s. Rest = {s:1, a: centre}. */
function cameraAt(t, tl, centre) {
  let cam = { s: 1, a: centre, dim: 0 };
  for (const c of tl.cams) {
    if (t < c.t) break;
    const k = prog(t, c.t, c.dur, PUSH_EASE);
    const to = c.zoom > 1 ? { s: c.zoom, a: c.focus, dim: c.dim } : { s: 1, a: centre, dim: 0 };
    const dimK = c.zoom > 1 ? prog(t, c.t, 15 * FRAME, 'out') : prog(t, c.t, 11 * FRAME, 'out');
    cam = { s: lerp(cam.s, to.s, k), a: [lerp(cam.a[0], to.a[0], k), lerp(cam.a[1], to.a[1], k)], dim: lerp(cam.dim, to.dim, dimK) };
  }
  return cam;
}

function buildCursor(ctx, cam, p, win) {
  const steps = (p.cursor || []).map((c) => ({ t: ctx.sec(c.at), x: win.x + c.point[0] * win.w, y: win.y + c.point[1] * win.h, click: Boolean(c.click) }));
  return steps.length ? cursor(ctx, cam, steps) : null;
}

export const pageGlide = {
  defaults: { chrome: 'plain' },
  build(root, p, ctx, dur) {
    validate(p);
    const probe = ctx.asset(p.media);
    const win = windowRect(ctx, Boolean(p.caption));
    const barGuess = p.chrome === 'window' && ctx.style.panel.chromeBar !== false ? Math.max(14, win.h * 0.045) : 0;
    const fullH = win.w * probe.height / probe.width + barGuess;
    if (fullH < win.h) { win.y += (win.h - fullH) / 2; win.h = fullH; } // a short page: the window hugs it
    const stage = el('div', { position: 'absolute', inset: '-50%', background: mix(ctx.pal.bg, ctx.pal.ink, 0.25), opacity: '0', zIndex: '1' }, root);
    const caption = buildCaption(ctx, root, p);
    // Translate on the outer layer, CSS zoom on the inner one: zoom re-lays out and rasterises at the
    // pushed size, so page text stays sharp (a transform scale upsamples a 1x raster).
    const shift = el('div', { position: 'absolute', left: '0', top: '0', width: px(ctx.W), height: px(ctx.H), zIndex: '3' }, root);
    const cam = el('div', { position: 'absolute', left: '0', top: '0', width: px(ctx.W), height: px(ctx.H) }, shift);
    const pan = panel(ctx, cam, { w: win.w, h: win.h, cx: win.x + win.w / 2, cy: win.y + win.h / 2, chrome: p.chrome, fill: ctx.pal.panel });
    pan.card.style.borderRadius = px(0.0125 * ctx.W);
    pan.card.style.willChange = 'auto'; // a will-change layer rasterises at 1x and blurs when the camera pushes in
    const bodyH = win.h - pan.barH;
    const pageW = win.w, pageH = pageW * probe.height / probe.width;
    const geo = { x: win.x, y: win.y + pan.barH, pageW, pageH, k: pageW / probe.width, maxSrc: Math.max(0, probe.height - bodyH * probe.width / pageW) };
    const page = buildPage(ctx, pan.body, p, pageW, pageH);
    const rings = buildRings(ctx, page, p, pageW, pageH, dur);
    const tl = plan(ctx, p, geo);
    const maxZoom = Math.max(1, ...tl.cams.map((c) => c.zoom));
    if (probe.width < pageW * maxZoom * 0.95) ctx.warn(`pageGlide: the page is ${probe.width} px wide but shows at ${Math.round(pageW * maxZoom)} px when zoomed; text will soften`);
    const cur = buildCursor(ctx, cam, p, { x: win.x, y: geo.y, w: win.w, h: bodyH });
    const enterAt = p.enterAt != null ? ctx.sec(p.enterAt) : 0;
    if (enterAt < dur) ctx.cue(enterAt + 4 * FRAME + 0.1, 'whoosh');
    const centre = [ctx.W / 2, ctx.H / 2];
    return {
      update(t) {
        pan.wrap.style.opacity = String(prog(t, enterAt, 4 * FRAME, [0, 0, 1, 1]));
        page.layer.style.transform = `translateY(${px(-scrollAt(t, tl))})`;
        const c = cameraAt(t, tl, centre);
        const tx = centre[0] - c.a[0] * c.s, ty = centre[1] - c.a[1] * c.s;
        shift.style.transform = Math.abs(tx) < 0.01 && Math.abs(ty) < 0.01 ? 'none' : `translate(${px(tx)}, ${px(ty)})`;
        cam.style.zoom = String(Math.round(c.s * 1e4) / 1e4);
        stage.style.opacity = String(clamp01(c.dim));
        page.update(t);
        rings.forEach((r) => r(t));
        if (cur) cur.update(t);
        if (caption) caption(t);
      },
    };
  },
};
