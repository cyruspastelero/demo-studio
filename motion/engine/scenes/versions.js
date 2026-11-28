// versionStory: prompt cards with connected version thumbnails ('cards'), or a version graph with
// nodes, forks, a repo label and an optional glide ('graph').
import { el, px, prog, lerp, clamp01, textBlock, media, rgba } from '../kit.js';

const DRAW_EASE = [0.5, 0, 0.15, 1];
const GLIDE_EASE = [0.57, 0.3, 0.38, 0.79];
const POP_EASE = [0.25, 1, 0.5, 1.03];
const ICON = (c) => `<svg viewBox="0 0 24 24" width="100%" height="100%"><rect x="3" y="4" width="18" height="16" rx="3.5" fill="none" stroke="${c}" stroke-width="2.2"/><path d="M7.5 9.5 10.5 12 7.5 14.5M12.5 15h4" fill="none" stroke="${c}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
const ARROW = (c) => `<svg viewBox="0 0 24 24" width="55%" height="55%"><path d="M12 19V5M5.5 11.5 12 5l6.5 6.5" fill="none" stroke="${c}" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`;

function fail(msg) { throw new Error(`versionStory: ${msg}`); }

function validate(p) {
  if (p.layout !== 'cards' && p.layout !== 'graph') fail(`"layout" must be "cards" or "graph" (got ${JSON.stringify(p.layout)})`);
  if (p.layout === 'cards') {
    if (!Array.isArray(p.cards) || !p.cards.length || p.cards.length > 4) fail('"cards" (1 to 4 items) is required for layout "cards"');
    p.cards.forEach((c, i) => {
      if (!c || typeof c.prompt !== 'string' || !c.prompt) fail(`cards[${i}].prompt is required`);
      if (!c.media) fail(`cards[${i}].media is required`);
    });
    return;
  }
  if (!Array.isArray(p.nodes) || !p.nodes.length) fail('"nodes" (at least 1) is required for layout "graph"');
  p.nodes.forEach((n, i) => { if (!n || typeof n.label !== 'string' || !n.label) fail(`nodes[${i}].label is required`); });
  (p.forks || []).forEach((f, i) => {
    if (!f || f.from == null) fail(`forks[${i}].from is required`);
    if (nodeIndex(p.nodes, f.from) < 0) fail(`forks[${i}].from ${JSON.stringify(f.from)} matches no node (use an index or a node label)`);
  });
  if (p.glide && (!Array.isArray(p.glide.from) || !Array.isArray(p.glide.to))) fail('"glide" needs "from" and "to" as [x, y] fractions');
}

function nodeIndex(nodes, from) {
  return typeof from === 'number' ? (from >= 0 && from < nodes.length ? from : -1) : nodes.findIndex((n) => n.label === from);
}

function text(ctx, parent, str, { sizePx, weight, color, font = 'body' }) {
  const f = ctx.font(font);
  const n = el('div', { position: 'absolute', fontFamily: `"${f.family}"`, fontWeight: String(weight ?? f.weight), fontSize: px(sizePx), color, whiteSpace: 'nowrap', lineHeight: '1.2' }, parent);
  n.textContent = str;
  return n;
}

/** Per-character reveal times: `cps`, with small pauses after punctuation and spaces in bursts. */
function charTimes(str, start, cps) {
  const out = [];
  let t = start;
  for (let i = 0; i < str.length; i++) {
    out.push(t);
    t += 1 / cps + (/[.,;:!?]/.test(str[i]) ? 0.12 : 0) + (i % 7 === 6 ? 0.05 : 0);
  }
  return { times: out, end: t };
}

/** Text laid out at its final size; unrevealed letters are hidden so lines never re-wrap. */
function typedText(parent, str, css) {
  const box = el('div', { position: 'absolute', whiteSpace: 'pre-wrap', overflowWrap: 'break-word', ...css }, parent);
  const shown = el('span', {}, box);
  const rest = el('span', { visibility: 'hidden' }, box);
  let last = -1;
  return {
    box,
    set(n) {
      if (n === last) return;
      last = n;
      shown.textContent = str.slice(0, n);
      rest.textContent = str.slice(n);
    },
  };
}

function fade(node, p, ctx, rise = 0) {
  node.style.opacity = String(clamp01(p));
  node.style.transform = rise ? `translateY(${px((1 - p) * ctx.u * rise)})` : 'none';
}

function caption(ctx, root, p, y) {
  if (!p.caption) return null;
  const cap = typeof p.caption === 'string' ? { text: p.caption } : p.caption;
  const b = textBlock(ctx, root, cap.text, { size: 'body', maxWidth: ctx.W * (ctx.portrait ? 0.88 : 0.62), maxLines: 2 });
  b.node.style.left = px(ctx.W / 2 - b.width / 2);
  b.node.style.top = px(y - b.height / 2);
  const at = cap.at != null ? ctx.sec(cap.at) : 0.05;
  b.typeCue(at);
  return { update: (t) => b.reveal(t, at) };
}

// ---------- cards ----------

function buildCard(ctx, root, c, i, geo, p, sel) {
  const { x, cw, top, ch, thumbTop, th, fontPx, smallPx } = geo;
  const panelInk = ctx.pal.panelInk || ctx.pal.ink, muted = ctx.pal.panelMuted || ctx.pal.muted;
  const head = el('div', { position: 'absolute', left: px(x), top: px(top - smallPx * 2.1), height: px(smallPx * 1.4), display: 'flex', alignItems: 'center', gap: px(smallPx * 0.5) }, root);
  const icon = el('div', { width: px(smallPx * 1.15), height: px(smallPx * 1.15) }, head);
  icon.innerHTML = ICON(ctx.accent);
  const headText = text(ctx, head, c.label || `Prompt for Version ${c.version ?? i + 1}`, { sizePx: smallPx, weight: 600, color: ctx.pal.ink });
  headText.style.position = 'static';
  const pad = cw * 0.055;
  const card = el('div', { position: 'absolute', left: px(x), top: px(top), width: px(cw), height: px(ch), borderRadius: px(ctx.W * 0.011), background: ctx.pal.panel, border: `${px(Math.max(1, ctx.pxScale * 1.5))} solid ${ctx.pal.line}`, boxShadow: ctx.shadow(0.6), boxSizing: 'border-box' }, root);
  const f = ctx.font('body');
  const typed = typedText(card, c.prompt, { left: px(pad), top: px(pad), right: px(pad), fontFamily: `"${f.family}"`, fontSize: px(fontPx), lineHeight: '1.45', color: panelInk });
  typed.set(c.prompt.length);
  if (typed.box.scrollHeight > ch - pad * 2 - smallPx * 2.2) ctx.warn(`cards[${i}].prompt is too long for its card: "${c.prompt.slice(0, 40)}..."`);
  const sendD = smallPx * 1.75;
  const footY = ch - pad * 0.75 - sendD;
  const path = text(ctx, card, p.footer?.path ?? '', { sizePx: smallPx * 0.82, color: muted });
  Object.assign(path.style, { left: px(pad), top: px(footY + sendD / 2 - smallPx * 0.5) });
  const model = text(ctx, card, p.footer?.model ?? '', { sizePx: smallPx * 0.82, color: muted });
  Object.assign(model.style, { right: px(pad + sendD + smallPx * 0.7), top: px(footY + sendD / 2 - smallPx * 0.5) });
  const send = el('div', { position: 'absolute', right: px(pad), top: px(footY), width: px(sendD), height: px(sendD), borderRadius: '50%', background: ctx.accent, display: 'flex', alignItems: 'center', justifyContent: 'center' }, card);
  send.innerHTML = ARROW(ctx.accentInk);
  const lineW = Math.max(2, ctx.pxScale * 3), dot = lineW * 3.2;
  const cx = x + cw / 2, y0 = top + ch, y1 = thumbTop;
  const line = el('div', { position: 'absolute', left: px(cx - lineW / 2), top: px(y0), width: px(lineW), height: px(y1 - y0), background: ctx.pal.ink, transformOrigin: 'top', transform: 'scaleY(0)' }, root);
  const dots = [y0, y1].map((y) => el('div', { position: 'absolute', left: px(cx - dot / 2), top: px(y - dot / 2), width: px(dot), height: px(dot), borderRadius: '50%', background: ctx.pal.ink, opacity: '0', zIndex: '3' }, root));
  const thumb = el('div', { position: 'absolute', left: px(x), top: px(thumbTop), width: px(cw), height: px(th), borderRadius: px(ctx.W * 0.009), overflow: 'hidden', boxShadow: ctx.shadow(0.6), boxSizing: 'border-box', border: sel ? `${px(Math.max(2, ctx.pxScale * 3))} solid ${ctx.accent}` : 'none', background: ctx.pal.panel }, root);
  const m = media(ctx, thumb, c.media);
  const pill = text(ctx, thumb, `Version ${c.version ?? i + 1}`, { sizePx: smallPx * 0.95, weight: 700, color: sel ? ctx.accentInk : '#ffffff' });
  Object.assign(pill.style, { left: px(smallPx * 0.9), top: px(smallPx * 0.8), padding: `${px(smallPx * 0.2)} ${px(smallPx * 0.5)}`, borderRadius: px(smallPx * 0.45), background: sel ? ctx.accent : 'rgba(20,20,18,0.88)', zIndex: '2' });
  return { head, card, typed, send, line, dots, thumb, m };
}

function cardsLayout(ctx, n) {
  const gap = ctx.W * 0.058;
  const cw = Math.min(ctx.W * 0.27, (ctx.W * 0.93 - gap * (n - 1)) / n);
  const total = n * cw + (n - 1) * gap;
  const top = ctx.H * 0.194, ch = Math.max(ctx.H * 0.231, cw * 0.46);
  const th = cw * 0.5625;
  const thumbTop = top + ch + ctx.H * 0.122;
  const fontPx = Math.max(ctx.H * 0.0215, cw * 0.043);
  const smallPx = fontPx * 0.86;
  return { gap, cw, total, top, ch, th: Math.min(th, ctx.H * 0.93 - thumbTop), thumbTop, fontPx, smallPx, left: ctx.W / 2 - total / 2 };
}

function buildCards(root, p, ctx, dur) {
  if (ctx.portrait) ctx.warn('versionStory layout "cards" is made for landscape; cards get narrow in portrait');
  const geo = cardsLayout(ctx, p.cards.length);
  const cps = p.cps ?? 38;
  const items = p.cards.map((c, i) => {
    const sel = Boolean(c.selected);
    const parts = buildCard(ctx, root, c, i, { ...geo, x: geo.left + i * (geo.cw + geo.gap) }, p, sel);
    const at = c.at != null ? ctx.sec(c.at) : 0.1 + i * 2.1;
    const typing = charTimes(c.prompt, at + 0.2, cps);
    const sendAt = typing.end + 0.1, lineAt = typing.end + 0.25, thumbAt = lineAt + 0.33;
    if (at < dur) ctx.cue(at, 'whoosh', -4);
    if (at + 0.2 < dur) ctx.cue(at + 0.2, 'typing', -2, typing.end - at - 0.2);
    if (sendAt < dur) ctx.cue(sendAt, 'click', -2);
    if (thumbAt < dur) ctx.cue(thumbAt, 'tick', -4);
    else ctx.warn(`cards[${i}] thumbnail lands at ${thumbAt.toFixed(2)} s, past the ${dur.toFixed(2)} s scene; make the scene longer or start the card earlier`);
    return { ...parts, at, typing, sendAt, lineAt, thumbAt };
  });
  return {
    update(t) {
      for (const it of items) {
        const pin = prog(t, it.at, 0.15, 'linear');
        it.card.style.opacity = String(pin);
        it.head.style.opacity = String(pin);
        let n = 0;
        while (n < it.typing.times.length && t >= it.typing.times[n]) n++;
        it.typed.set(n);
        const press = Math.sin(Math.PI * clamp01((t - it.sendAt + 0.06) / 0.22));
        it.send.style.transform = `scale(${1 - 0.14 * press})`;
        const lp = prog(t, it.lineAt, 0.3, 'linear');
        it.line.style.transform = `scaleY(${lp})`;
        it.dots[0].style.opacity = String(prog(t, it.lineAt, 0.06, 'linear'));
        it.dots[1].style.opacity = String(prog(t, it.lineAt + 0.26, 0.06, 'linear'));
        it.thumb.style.opacity = String(prog(t, it.thumbAt, 0.2, 'linear'));
        it.m.update(Math.max(0, t - it.thumbAt));
      }
    },
  };
}

// ---------- graph ----------

function nodeEl(ctx, parent, label, d) {
  const n = el('div', { position: 'absolute', width: px(d), height: px(d), marginLeft: px(-d / 2), marginTop: px(-d / 2), borderRadius: '50%', boxSizing: 'border-box', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: '2' }, parent);
  const f = ctx.font('body');
  Object.assign(n.style, { fontFamily: `"${f.family}"`, fontWeight: '700', fontSize: px(d * 0.32), letterSpacing: '-0.02em' });
  n.textContent = label;
  return n;
}

function setNodeLook(ctx, n, filled, stroke) {
  n.style.background = filled ? ctx.accent : ctx.pal.panel;
  n.style.color = filled ? ctx.accentInk : ctx.pal.ink;
  n.style.border = `${px(stroke)} solid ${filled ? ctx.accent : ctx.pal.ink}`;
}

function popScale(t, at) {
  const p = prog(t, at, 0.24, POP_EASE);
  return { s: lerp(0.3, 1, p), o: clamp01((t - at) / 0.06) };
}

function graphGeometry(ctx, p) {
  const pitch = ctx.W * (p.pitch ?? 0.104);
  const d = Math.min(ctx.W * 0.042, pitch * 0.55);
  const tailLen = p.tail === false ? 0 : pitch * 1.08;
  const rowW = (p.nodes.length - 1) * pitch + tailLen;
  const y = p.anchor?.[1] != null ? p.anchor[1] * ctx.H : (p.caption ? ctx.H * 0.435 : ctx.H * 0.45);
  const x = p.anchor?.[0] != null ? p.anchor[0] * ctx.W : ctx.W / 2 - rowW / 2;
  return { pitch, d, tailLen, x, y, stroke: Math.max(1.5, d * 0.03) };
}

function buildForks(ctx, layer, p, g, nodes, dur) {
  const svgNs = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(svgNs, 'svg');
  Object.assign(svg.style, { position: 'absolute', left: '0', top: '0', width: px(ctx.W), height: px(ctx.H), overflow: 'visible' });
  layer.appendChild(svg);
  return (p.forks || []).map((f, i) => {
    const k = nodeIndex(p.nodes, f.from);
    const x0 = k * g.pitch, y0 = g.d / 2;
    const x1 = x0 + g.pitch * 0.7, y1 = ctx.H * (f.drop ?? 0.23);
    const xe = x1 - g.d / 2;
    const path = document.createElementNS(svgNs, 'path');
    path.setAttribute('d', `M${x0} ${y0} C${x0} ${y0 + (y1 - y0) * 0.92} ${x0 + (xe - x0) * 0.08} ${y1} ${xe} ${y1}`);
    path.setAttribute('pathLength', '1');
    Object.assign(path.style, { fill: 'none', stroke: ctx.accent, strokeWidth: px(g.stroke * 1.2), strokeDasharray: '1', strokeDashoffset: '1' });
    svg.appendChild(path);
    const node = nodeEl(ctx, layer, f.label || 'V1', g.d);
    Object.assign(node.style, { left: px(x1), top: px(y1) });
    setNodeLook(ctx, node, true, g.stroke);
    const handle = f.handle ? text(ctx, layer, f.handle, { sizePx: g.d * 0.3, weight: 700, color: ctx.accent }) : null;
    if (handle) Object.assign(handle.style, { left: px(x1), top: px(y1 + g.d * 0.68), transform: 'translateX(-50%)' });
    const at = f.at != null ? ctx.sec(f.at) : 0.6 + i * 1.2;
    const popAt = at + 0.63;
    if (at < dur) ctx.cue(Math.max(0, at - 0.15), 'click', -4);
    if (popAt < dur) ctx.cue(popAt, 'pop', -4);
    else ctx.warn(`forks[${i}] node pops at ${popAt.toFixed(2)} s, past the ${dur.toFixed(2)} s scene`);
    return { path, node, handle, at, popAt, parent: nodes[k] };
  });
}

function buildGraph(root, p, ctx, dur) {
  const g = graphGeometry(ctx, p);
  const cap = caption(ctx, root, p, ctx.H * 0.19);
  const layer = el('div', { position: 'absolute', left: '0', top: '0', width: px(ctx.W), height: px(ctx.H), transformOrigin: '0 0' }, root);
  const at0 = (n) => (n.at != null ? ctx.sec(n.at) : 0);
  const nodes = p.nodes.map((n, i) => {
    const at = at0(n);
    const node = nodeEl(ctx, layer, n.label, g.d);
    Object.assign(node.style, { left: px(i * g.pitch), top: '0' });
    const line = i ? el('div', { position: 'absolute', left: px((i - 1) * g.pitch), top: px(-g.stroke / 2), width: px(g.pitch), height: px(g.stroke), background: ctx.pal.ink, transformOrigin: 'left', zIndex: '1' }, layer) : null;
    const popAt = at > 0 && line ? at + 0.27 : at;
    if (at > 0 && popAt < dur) ctx.cue(popAt, 'pop', -6);
    return { node, line, at, popAt, current: Boolean(n.current) };
  });
  const last = nodes[nodes.length - 1];
  const tail = g.tailLen ? el('div', { position: 'absolute', left: px((nodes.length - 1) * g.pitch), top: px(-g.stroke / 2), width: px(g.tailLen), height: '0', borderTop: `${px(g.stroke)} dashed ${rgba(ctx.pal.muted, 0.8)}`, transformOrigin: 'left', zIndex: '0' }, layer) : null;
  const tailAt = last.at > 0 ? last.popAt + 0.5 : 0;
  const repo = p.repoLabel ? text(ctx, layer, p.repoLabel, { sizePx: g.d * 0.33, color: ctx.pal.muted }) : null;
  if (repo) Object.assign(repo.style, { left: px(-g.d / 2 - g.d * 0.1), top: px(-g.d * 1.3) });
  const forks = buildForks(ctx, layer, p, g, nodes, dur);
  const glide = p.glide ? { at: ctx.sec(p.glide.at ?? 0), from: p.glide.from, to: p.glide.to, dur: p.glide.duration ?? 0.73 } : null;
  if (nodes.some((n) => n.at <= 0)) ctx.cue(0, 'whoosh', -6);
  const pos = (t) => {
    if (!glide) return [g.x, g.y];
    const q = prog(t, glide.at, glide.dur, GLIDE_EASE);
    return [lerp(glide.from[0], glide.to[0], q) * ctx.W, lerp(glide.from[1], glide.to[1], q) * ctx.H];
  };
  return {
    update(t) {
      const [x, y] = pos(t);
      layer.style.transform = `translate(${px(x)}, ${px(y)})`;
      const fade0 = prog(t, 0, 0.1, 'linear');
      const shown = nodes.filter((n) => t >= n.popAt && n.current);
      const cur = shown[shown.length - 1];
      nodes.forEach((n) => {
        const { s, o } = n.at > 0 ? popScale(t, n.popAt) : { s: 1, o: fade0 };
        n.node.style.opacity = String(o);
        n.node.style.transform = `scale(${s})`;
        const flash = cur && cur !== n && n.current && t - cur.popAt < 1 / 30 && t >= cur.popAt;
        setNodeLook(ctx, n.node, n === cur, g.stroke);
        if (flash) n.node.style.background = ctx.pal.ink;
        if (n.line) n.line.style.transform = `scaleX(${n.at > 0 ? prog(t, n.at, 0.27, 'linear') : 1})`;
        if (n.line) n.line.style.opacity = String(n.at > 0 ? 1 : fade0);
      });
      if (tail) { tail.style.transform = `scaleX(${tailAt ? prog(t, tailAt, 1.2, 'linear') : 1})`; tail.style.opacity = String(fade0); }
      if (repo) repo.style.opacity = String(fade0);
      forks.forEach((f) => {
        f.path.style.strokeDashoffset = String(1 - prog(t, f.at, 0.63, DRAW_EASE));
        const { s, o } = popScale(t, f.popAt);
        f.node.style.opacity = String(o);
        f.node.style.transform = `scale(${s})`;
        if (f.handle) fade(f.handle, prog(t, f.popAt + 0.15, 0.12, 'linear'), ctx);
        if (f.handle) f.handle.style.transform = 'translateX(-50%)';
      });
      if (cap) cap.update(t);
    },
  };
}

export const versionStory = {
  defaults: { layout: 'graph' },
  build(root, p, ctx, dur) {
    validate(p);
    return p.layout === 'cards' ? buildCards(root, p, ctx, dur) : buildGraph(root, p, ctx, dur);
  },
};
