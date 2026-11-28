// agentWindow: a generic agent chat app window. Optional sidebar; a prompt types (or pastes) into the
// composer, the camera can push onto it with a stage dim, send flies it into a user bubble, then status
// rows, a progress row and a result line tick into the thread. Geometry is measured from the reference
// at 1920x1080 (window 1560 px wide) and scaled by `s`.
import { el, px, prog, lerp, clamp01, cursor, rgba, mix } from '../kit.js';
import { typeSchedule } from '../typing.js';

const PUSH_EASE = [0.6, 0.25, 0.4, 0.75];
const PUSH_SEC = 0.53, PULL_SEC = 0.57;
const ROW_PITCH = 51.4;
const DIM = 0.245; // #fafaf8 -> ~#bdbbb7
const GATE_PNG = 'data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==';

const ICONS = {
  plus: 'M12 5v14M5 12h14', search: 'M10.5 4a6.5 6.5 0 1 1 0 13a6.5 6.5 0 0 1 0-13zM15.5 15.5 20 20',
  box: 'M5 5h14v14H5z', panel: 'M3.5 5h17v14h-17zM9.5 5v14', back: 'M14.5 6 8.5 12l6 6', fwd: 'M9.5 6l6 6-6 6',
  chev: 'M7 10l5 5 5-5', up: 'M12 19V5M5.5 11.5 12 5l6.5 6.5', mic: 'M12 3.5a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0v-5a3 3 0 0 1 3-3zM6 11.5a6 6 0 0 0 12 0M12 17.5V21',
  lines: 'M4.5 5h15v14h-15zM8 9.5h8M8 12.5h8M8 15.5h5', term: 'M5 7l5 5-5 5M12.5 17.5H19', spark: 'M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6 5.6 18.4',
};
const icon = (name, color, w = 2) => `<svg viewBox="0 0 24 24" width="100%" height="100%"><path d="${ICONS[name]}" fill="none" stroke="${color}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

function fail(msg) { throw new Error(`agentWindow: ${msg}`); }

function validate(p) {
  if (typeof p.title !== 'string' || !p.title) fail('"title" (the conversation title) is required');
  const parts = p.prompt == null ? [] : [].concat(p.prompt);
  if (parts.some((x) => typeof x !== 'string' || !x)) fail('"prompt" must be a string or a list of strings');
  if (p.typeFrom != null || p.typeTo != null) {
    if (!parts.length) fail('"typeFrom"/"typeTo" need a "prompt"');
    const from = [].concat(p.typeFrom), to = [].concat(p.typeTo);
    if (from.length !== parts.length || to.length !== parts.length || from.some((v, i) => v == null || to[i] == null || to[i] <= v)) fail('"typeFrom" and "typeTo" need one number per prompt part, each typeTo after its typeFrom');
  }
  if ((p.sendAt != null || p.pasteAt != null) && !parts.length) fail('"sendAt"/"pasteAt" need a "prompt"');
  if (p.push && (p.push.at == null || p.push.until == null || p.push.until <= p.push.at)) fail('"push" needs "at" and a later "until"');
  if (p.push?.focus != null && p.push.focus !== 'composer' && !(Array.isArray(p.push.focus) && p.push.focus.length === 4)) fail('"push.focus" is "composer" or [x, y, w, h] in window fractions');
  (p.rows || []).forEach((r, i) => { if (!r || typeof r.text !== 'string') fail(`rows[${i}].text is required`); });
  if (p.progress && (typeof p.progress.label !== 'string' || typeof p.progress.to !== 'number')) fail('"progress" needs "label" and "to"');
  if (p.result && typeof p.result.label !== 'string') fail('"result" needs "label"');
  return parts;
}

/** Load the UI faces (Inter for the app, Geist Mono for tags). The runtime waits for every <img> after
 * build, so a src-less image whose src is set once the fonts load holds the first frame until they are ready. */
function loadFonts(root) {
  const gate = el('img', { display: 'none' }, root);
  const faces = [new FontFace('AW Sans', 'url("/fonts/InterVariable.woff2")', { weight: '100 900' }), new FontFace('AW Mono', 'url("/fonts/GeistMonoVariable.woff2")', { weight: '100 900' })];
  faces.forEach((f) => document.fonts.add(f));
  Promise.all(faces.map((f) => f.load())).then(() => { gate.src = GATE_PNG; }, () => { gate.src = 'data:,agentWindow-font-load-failed'; });
}

/** "*accent*" markup -> [{text, accent}]. */
function segments(text) {
  const out = [];
  const re = /\*(.+?)\*|([^*]+)/g;
  let m;
  while ((m = re.exec(text))) out.push(m[1] != null ? { text: m[1], accent: true } : { text: m[2] });
  return out;
}

function txt(parent, str, css) {
  const n = el('div', { whiteSpace: 'nowrap', ...css }, parent);
  n.textContent = str;
  return n;
}

function iconBox(parent, name, color, size, css = {}, w) {
  const n = el('div', { width: px(size), height: px(size), flex: 'none', ...css }, parent);
  n.innerHTML = icon(name, color, w);
  return n;
}

function colours(ctx) {
  const pal = ctx.pal, ink = pal.panelInk || pal.ink;
  const pane = mix(pal.panel, pal.bg2, 0.4);
  return { ink, muted: pal.panelMuted || pal.muted, pane, side: mix(pal.bg2, ink, 0.015), line: pal.line, field: pal.panel, edge: mix(pal.line, ink, 0.1), bubble: mix(pane, ink, 0.05), idle: mix(pal.line, ink, 0.12) };
}

function buildSidebar(win, p, c, s, sideW) {
  const sb = el('div', { position: 'absolute', left: '0', top: '0', bottom: '0', width: px(sideW), background: c.side, borderRight: `1px solid ${c.line}`, fontFamily: '"AW Sans"', color: c.ink }, win);
  ['#ff5f57', '#febc2e', '#28c840'].forEach((col, i) => el('div', { position: 'absolute', left: px((26 + i * 30) * s), top: px(29 * s), width: px(18 * s), height: px(18 * s), borderRadius: '50%', background: col }, sb));
  [['panel', 138], ['back', 186], ['fwd', 220]].forEach(([n, x]) => iconBox(sb, n, c.muted, 30 * s, { position: 'absolute', left: px(x * s), top: px(23 * s) }, 1.6));
  const cfg = p.sidebar || {};
  const items = cfg.items || ['New chat', 'Search', 'Projects', 'Library', 'Settings'];
  items.forEach((label, i) => {
    const row = el('div', { position: 'absolute', left: px(26 * s), top: px((115 + i * 54 - 16) * s), height: px(32 * s), display: 'flex', alignItems: 'center', gap: px(21 * s), fontSize: px(24 * s) }, sb);
    iconBox(row, i === 0 ? 'plus' : i === 1 ? 'search' : 'box', c.ink, 26 * s, {}, 1.7);
    txt(row, label, {});
  });
  let y = 115 + items.length * 54 + 30;
  const group = (head, list, draw) => {
    if (!list?.length) return;
    txt(sb, head, { position: 'absolute', left: px(32 * s), top: px((y - 12) * s), fontSize: px(20 * s), color: c.muted });
    y += 48;
    list.forEach((it) => { draw(it, y); y += 48; });
    y += 32;
  };
  group('Pinned', cfg.pinned, (it, yy) => {
    const label = typeof it === 'string' ? it : it.label;
    const row = el('div', { position: 'absolute', left: px(16 * s), right: px(16 * s), top: px((yy - 22) * s), height: px(44 * s), borderRadius: px(10 * s), display: 'flex', alignItems: 'center', gap: px(17 * s), paddingLeft: px(18 * s), fontSize: px(23 * s), background: label === p.title ? mix(c.side, c.ink, 0.05) : 'transparent' }, sb);
    el('div', { width: px(15 * s), height: px(15 * s), borderRadius: '50%', background: it.color || c.muted, flex: 'none' }, row);
    txt(row, label, {});
  });
  group('Recents', cfg.recents, (label, yy) => txt(sb, label, { position: 'absolute', left: px(32 * s), top: px((yy - 14) * s), fontSize: px(22 * s), color: mix(c.muted, c.ink, 0.25) }));
}

function buildTitleBar(main, p, c, s, withDots) {
  const bar = el('div', { position: 'absolute', left: '0', right: '0', top: '0', height: px(78 * s), borderBottom: `1px solid ${c.line}`, display: 'flex', alignItems: 'center', paddingLeft: px((withDots ? 120 : 38) * s), gap: px(10 * s), fontFamily: '"AW Sans"' }, main);
  if (withDots) ['#ff5f57', '#febc2e', '#28c840'].forEach((col, i) => el('div', { position: 'absolute', left: px((26 + i * 30) * s), top: px(30 * s), width: px(18 * s), height: px(18 * s), borderRadius: '50%', background: col }, bar));
  txt(bar, p.title, { fontSize: px(26 * s), fontWeight: '600', color: c.ink, overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '60%' });
  iconBox(bar, 'chev', c.ink, 22 * s, {}, 2.2);
  const right = el('div', { position: 'absolute', right: px(52 * s), top: px(22 * s), display: 'flex', gap: px(26 * s) }, bar);
  ['lines', 'term', 'box'].forEach((n) => iconBox(right, n, c.muted, 34 * s, {}, 1.6));
}

/** Composer (anchored at the bottom, grows upward as lines wrap), send button, mic, footer line. */
function buildComposer(ctx, main, p, c, s, parts) {
  const fontPx = 26 * s;
  const box = el('div', { position: 'absolute', left: px(80 * s), right: px(81 * s), bottom: px(83 * s), minHeight: px(87 * s), boxSizing: 'border-box', padding: `${px(24 * s)} ${px(150 * s)} ${px(24 * s)} ${px(37 * s)}`, borderRadius: px(28 * s), border: `${px(Math.max(1, 2 * s))} solid ${c.edge}`, background: c.field, fontFamily: '"AW Sans"', fontSize: px(fontPx), lineHeight: '1.46', color: c.ink }, main);
  const ph = txt(box, p.placeholder, { position: 'absolute', left: px(37 * s), top: '50%', transform: 'translateY(-50%)', color: c.muted });
  const text = el('div', { position: 'relative', whiteSpace: 'pre-wrap', overflowWrap: 'break-word' }, box);
  const segs = [];
  parts.forEach((part, i) => segments(part + (i < parts.length - 1 ? ' ' : '')).forEach((g) => segs.push(g)));
  let offset = 0;
  const spans = segs.map((g) => {
    const span = el('span', g.accent ? { color: ctx.accent, background: rgba(ctx.accent, 0.08), boxShadow: `0 0 0 ${px(1.5 * s)} ${rgba(ctx.accent, 0.35)}`, borderRadius: px(4 * s) } : {}, text);
    const out = { span, text: g.text, offset };
    offset += g.text.length;
    return out;
  });
  const caret = el('span', { display: 'inline-block', width: px(Math.max(1.5, 2.4 * s)), height: px(fontPx * 1.15), marginLeft: px(1 * s), verticalAlign: '-0.22em', background: c.ink }, text);
  const sendD = 46 * s;
  const send = el('div', { position: 'absolute', right: px(72 * s), top: '50%', width: px(sendD), height: px(sendD), marginTop: px(-sendD / 2), borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center' }, box);
  const arrow = iconBox(send, 'up', '#ffffff', sendD * 0.55, {}, 2.6);
  const stop = el('div', { position: 'absolute', left: '25%', top: '25%', width: '50%', height: '50%', borderRadius: px(4 * s), background: c.ink }, send);
  iconBox(box, 'mic', c.ink, 34 * s, { position: 'absolute', right: px(20 * s), top: '50%', marginTop: px(-17 * s) }, 1.6);
  if (p.footer) buildFooter(main, p.footer, c, s);
  return { box, ph, spans, caret, send, arrow, stop, total: offset };
}

function buildFooter(main, f, c, s) {
  const row = el('div', { position: 'absolute', left: px(92 * s), right: px(162 * s), bottom: px(28 * s), display: 'flex', justifyContent: 'space-between', fontFamily: '"AW Sans"', fontSize: px(22 * s), color: c.muted }, main);
  txt(row, f.left || '', {});
  const right = el('div', { display: 'flex', gap: px(20 * s) }, row);
  [].concat(f.right || []).forEach((v, i) => txt(right, v, { color: i === 0 ? c.ink : c.muted }));
}

/** A status row: spark dot, text, right-aligned mono tag. */
function statusRow(ctx, thread, r, c, s) {
  const row = el('div', { display: 'flex', alignItems: 'center', height: px(ROW_PITCH * s), flex: 'none', fontSize: px(25 * s), color: c.ink }, thread);
  const dot = iconBox(row, 'spark', ctx.accent, 22 * s, { marginRight: px(17 * s), opacity: '0.6' }, 2.4);
  const label = txt(row, r.text, { flex: '1', overflow: 'hidden', textOverflow: 'ellipsis' });
  if (r.meta) txt(row, r.meta, { marginLeft: px(24 * s), fontFamily: '"AW Mono"', fontWeight: '700', fontSize: px(22 * s), color: r.metaColor === 'accent' ? ctx.accent : c.muted });
  return { node: row, dot, label };
}

function buildThread(ctx, main, p, c, s, parts) {
  const thread = el('div', { position: 'absolute', left: px(80 * s), right: px(81 * s), top: px(128 * s), bottom: px(210 * s), display: 'flex', flexDirection: 'column', fontFamily: '"AW Sans"', overflow: 'hidden' }, main);
  let bubble = null;
  if (parts.length) {
    bubble = el('div', { alignSelf: 'flex-end', maxWidth: '62%', padding: `${px(18 * s)} ${px(27 * s)}`, borderRadius: px(24 * s), background: c.bubble, fontSize: px(26 * s), lineHeight: '1.46', color: c.ink, marginBottom: px(30 * s), whiteSpace: 'pre-wrap' }, thread);
    parts.forEach((part, i) => segments(part + (i < parts.length - 1 ? ' ' : '')).forEach((g) => { el('span', g.accent ? { color: ctx.accent } : {}, bubble).textContent = g.text; }));
  }
  const rows = (p.rows || []).map((r) => statusRow(ctx, thread, r, c, s));
  let progress = null;
  if (p.progress) {
    const wrap = el('div', { flex: 'none', paddingBottom: px(14 * s) }, thread);
    const head = statusRow(ctx, wrap, { text: p.progress.label, meta: p.progress.meta, metaColor: p.progress.metaColor }, c, s);
    const track = el('div', { marginLeft: px(39 * s), height: px(6 * s), borderRadius: px(3 * s), background: c.line, overflow: 'hidden' }, wrap);
    const fill = el('div', { height: '100%', width: '100%', background: ctx.accent, transformOrigin: 'left', transform: 'scaleX(0)' }, track);
    progress = { node: wrap, head, track, fill, cfg: p.progress };
  }
  let result = null;
  if (p.result) {
    result = el('div', { flex: 'none', marginTop: px(8 * s), fontSize: px(26 * s), fontWeight: '700', color: c.ink, whiteSpace: 'nowrap' }, thread);
    result.textContent = `${p.result.label} `;
    if (p.result.link) txt(result, p.result.link, { display: 'inline', fontWeight: '400', color: ctx.accent, textDecoration: 'underline', textUnderlineOffset: px(6 * s), textDecorationThickness: px(Math.max(1, 2 * s)) });
  }
  return { thread, bubble, rows, progress, result, mutedInk: c.muted };
}

function layout(ctx, p) {
  const portrait = ctx.portrait;
  const winW = ctx.W * (portrait ? 0.92 : 0.8125), winH = ctx.H * (portrait ? 0.7 : 0.805);
  const sidebar = p.sidebar !== false && !portrait;
  const sideW = sidebar ? winW * 0.234 : 0;
  const s = (winW - sideW) / 1195;
  return { winX: (ctx.W - winW) / 2, winY: portrait ? (ctx.H - winH) / 2 : ctx.H * 0.139, winW, winH, sidebar, sideW, s };
}

/** Every event time (seconds) and its cue, fired once at build. */
function schedule(ctx, p, parts, dur) {
  const T = (v, d) => (v != null ? ctx.sec(v) : d);
  const charT = [];
  if (p.typeFrom != null) {
    const from = [].concat(p.typeFrom).map((v) => ctx.sec(v)), to = [].concat(p.typeTo).map((v) => ctx.sec(v));
    parts.forEach((part, i) => {
      const plain = segments(part).map((g) => g.text).join('') + (i < parts.length - 1 ? ' ' : '');
      const sch = typeSchedule(ctx.style.text, plain, to[i] - from[i]);
      sch.times.forEach((x) => charT.push(from[i] + x));
      if (from[i] < dur) ctx.cue(from[i], 'typing', -2, sch.total);
    });
  } else if (p.pasteAt != null) {
    const at = ctx.sec(p.pasteAt);
    const n = parts.reduce((k, part, i) => k + segments(part).reduce((a, g) => a + g.text.length, 0) + (i < parts.length - 1 ? 1 : 0), 0);
    for (let i = 0; i < n; i++) charT.push(at);
    if (at < dur) ctx.cue(at, 'tick', -3);
  }
  const sendAt = T(p.sendAt, null);
  const rows = (p.rows || []).map((r, i) => T(r.at, (sendAt ?? 0) + 0.8 + i * 0.6));
  const prog0 = p.progress ? T(p.progress.at, (rows.length ? rows[rows.length - 1] : (sendAt ?? 0) + 0.2) + 0.6) : null;
  const progEnd = p.progress ? T(p.progress.until, prog0 + 1.6) : null;
  const resultAt = p.result ? T(p.result.at, (progEnd ?? (rows.length ? rows[rows.length - 1] : (sendAt ?? 0))) + 0.6) : null;
  const push = p.push ? { at: ctx.sec(p.push.at), until: ctx.sec(p.push.until), scale: p.push.scale ?? 1.6, dim: p.push.dim } : null;
  if (push) push.dimAt = push.dim === true ? push.at + PUSH_SEC : typeof push.dim === 'number' ? ctx.sec(push.dim) : null;
  const t = { charT, sendAt, rows, prog0, progEnd, resultAt, push, enter: p.enter !== false };
  const late = (v, what) => v != null && v >= dur && (ctx.warn(`agentWindow: ${what} at ${v.toFixed(2)} s is past the ${dur.toFixed(2)} s scene`), true);
  if (t.enter) ctx.cue(0.25, 'whoosh', -4);
  if (sendAt > 0 && !late(sendAt, 'sendAt') && p.cursor === false) ctx.cue(sendAt, 'click', -2);
  rows.forEach((at, i) => { if (!late(at, `rows[${i}]`)) ctx.cue(at, 'click', -5); });
  if (prog0 != null && !late(prog0, 'progress')) ctx.cue(prog0, 'click', -5);
  if (progEnd != null && !late(progEnd, 'progress.until')) ctx.cue(progEnd + 0.1, 'pop', -5);
  if (resultAt != null && !late(resultAt, 'result')) ctx.cue(resultAt + 0.12, 'pop', -3);
  return t;
}

function rise(node, t, at, s) {
  const k = prog(t, at, 0.133, 'out');
  node.style.opacity = String(k);
  node.style.transform = `translateY(${px((1 - k) * 18 * s)})`;
}

export const agentWindow = {
  defaults: { placeholder: 'Ask the agent anything', footer: { left: '~/projects/app', right: ['Model', 'High'] } },
  build(root, p, ctx, dur) {
    const parts = validate(p);
    loadFonts(root);
    const g = layout(ctx, p);
    const c = colours(ctx);
    const world = el('div', { position: 'absolute', left: '0', top: '0', width: px(ctx.W), height: px(ctx.H), transformOrigin: '0 0' }, root);
    const win = el('div', { position: 'absolute', left: px(g.winX), top: px(g.winY), width: px(g.winW), height: px(g.winH), borderRadius: px(ctx.W * 0.0125), overflow: 'hidden', background: c.pane, border: `1px solid ${c.line}`, boxShadow: ctx.shadow(), boxSizing: 'border-box' }, world);
    if (g.sidebar) buildSidebar(win, p, c, g.s, g.sideW);
    const main = el('div', { position: 'absolute', left: px(g.sideW), right: '0', top: '0', bottom: '0' }, win);
    buildTitleBar(main, p, c, g.s, !g.sidebar);
    const comp = buildComposer(ctx, main, p, c, g.s, parts);
    const th = buildThread(ctx, main, p, c, g.s, parts);
    const dim = el('div', { position: 'absolute', inset: '0', background: '#000000', opacity: '0', pointerEvents: 'none' }, root);
    const t0 = schedule(ctx, p, parts, dur);
    if (th.thread.scrollHeight > th.thread.clientHeight + 1) ctx.warn('agentWindow: the thread overflows the window; use fewer rows or a shorter prompt');
    const send = sendGeometry(g);
    const cur = t0.sendAt > 0 && p.cursor !== false ? cursor(ctx, world, [{ t: t0.sendAt - 0.75, x: send.x + g.winW * 0.1, y: send.y + g.winH * 0.12 }, { t: t0.sendAt, x: send.x, y: send.y, click: true }]) : null;
    const focus = t0.push ? focusRect(p.push.focus, g) : null;
    const target = p.push?.center || [ctx.portrait ? 0.5 : 0.53, ctx.portrait ? 0.55 : 0.57];
    return {
      update(t) {
        win.style.opacity = String(t0.enter ? prog(t, 0, 0.133, 'linear') : 1);
        updateComposer(ctx, comp, t0, t, c);
        updateThread(th, t0, t, g.s);
        if (cur) { cur.update(t); cur.node.style.opacity = String(Number(cur.node.style.opacity) * (1 - prog(t, t0.sendAt + 0.6, 0.2, 'linear'))); }
        updateCamera(ctx, world, dim, t0.push, focus, target, t);
      },
    };
  },
};

/** Composer box at rest in frame px (computed, not measured: scenes may be hidden while they build). */
function composerRect(g) {
  const s = g.s, x0 = g.winX + g.sideW + 80 * s, x1 = g.winX + g.winW - 81 * s, y1 = g.winY + g.winH - 83 * s;
  return { x0, x1, y0: y1 - 87 * s, y1 };
}

function sendGeometry(g) {
  const r = composerRect(g);
  return { x: r.x1 - (72 + 23 + 2) * g.s, y: (r.y0 + r.y1) / 2 };
}

/** Focus centre in frame px: the composer at rest, or [x, y, w, h] in window fractions. */
function focusRect(focus, g) {
  if (Array.isArray(focus)) return { x: g.winX + (focus[0] + focus[2] / 2) * g.winW, y: g.winY + (focus[1] + focus[3] / 2) * g.winH };
  const r = composerRect(g);
  return { x: (r.x0 + r.x1) / 2, y: (r.y0 + r.y1) / 2 };
}

function updateComposer(ctx, comp, t0, t, c) {
  const sent = t0.sendAt != null && t >= t0.sendAt + 0.033;
  let n = 0;
  if (!sent) while (n < t0.charT.length && t + 1e-6 >= t0.charT[n]) n++;
  for (const sp of comp.spans) {
    const k = Math.max(0, Math.min(sp.text.length, n - sp.offset));
    sp.span.textContent = sp.text.slice(0, k);
    sp.span.style.display = k > 0 ? 'inline' : 'none';
  }
  comp.ph.style.display = n > 0 ? 'none' : 'block';
  const typing = n > 0 && n < t0.charT.length || (t0.charT.length && t - t0.charT[Math.max(0, n - 1)] < 0.12 && n > 0);
  const caretOn = t0.charT.length > 0 && !sent && (typing || Math.floor(Math.max(0, t) / 0.5) % 2 === 0);
  comp.caret.style.visibility = caretOn ? 'visible' : 'hidden';
  comp.caret.style.position = n > 0 ? 'static' : 'absolute';
  const working = t0.sendAt != null && t >= t0.sendAt && (t0.resultAt == null || t < t0.resultAt);
  comp.send.style.background = working ? 'transparent' : n > 0 ? ctx.accent : c.idle;
  comp.stop.style.display = working ? 'block' : 'none';
  comp.arrow.style.display = working ? 'none' : 'block';
  const press = t0.sendAt != null ? Math.sin(Math.PI * clamp01((t - t0.sendAt + 0.06) / 0.2)) : 0;
  comp.send.style.transform = `scale(${1 - 0.12 * press})`;
}

function updateThread(th, t0, t, s) {
  if (th.bubble) {
    const k = t0.sendAt == null ? 0 : t0.sendAt <= 0 ? 1 : prog(t, t0.sendAt + 0.033, 0.1, 'out');
    th.bubble.style.opacity = String(k);
    th.bubble.style.transform = `translateY(${px((1 - k) * 60 * s)})`;
  }
  th.rows.forEach((r, i) => rise(r.node, t, t0.rows[i], s));
  if (th.progress) {
    const pr = th.progress, cfg = pr.cfg;
    rise(pr.node, t, t0.prog0, s);
    const k = prog(t, t0.prog0 + 0.1, t0.progEnd - t0.prog0 - 0.1, 'linear');
    const done = t >= t0.progEnd;
    pr.fill.style.transform = `scaleX(${k})`;
    pr.head.dot.style.opacity = done ? '0.6' : '1';
    pr.head.dot.style.transform = done ? 'none' : `rotate(${Math.round(t * 30) * 12}deg) scale(1.2)`;
    if (cfg) {
      const n = Math.round(lerp(cfg.from ?? 0, cfg.to, k));
      pr.head.label.textContent = done && cfg.doneLabel ? cfg.doneLabel : `${cfg.label} · ${n} / ${cfg.to}${cfg.suffix ? ` ${cfg.suffix}` : ''}`;
      pr.head.label.style.color = done ? '' : th.mutedInk;
      pr.track.style.display = done && cfg.doneLabel ? 'none' : 'block';
    }
  }
  if (th.result) rise(th.result, t, t0.resultAt, s);
}

function updateCamera(ctx, world, dim, push, focus, target, t) {
  if (!push) return;
  const k = prog(t, push.at, PUSH_SEC, PUSH_EASE) * (1 - prog(t, push.until, PULL_SEC, PUSH_EASE));
  const S = lerp(1, push.scale, k);
  const fx = lerp(focus.x, target[0] * ctx.W, k), fy = lerp(focus.y, target[1] * ctx.H, k);
  world.style.transform = k > 0 ? `translate(${px(fx - S * focus.x)}, ${px(fy - S * focus.y)}) scale(${S})` : 'none';
  if (push.dimAt == null) return;
  const d = prog(t, push.dimAt, 0.5, 'out') * (1 - prog(t, push.until - 0.2, 0.37, 'out'));
  dim.style.opacity = String(DIM * d);
}
