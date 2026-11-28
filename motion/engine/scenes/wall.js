// cardWall: a grid of project cards; the camera starts close on one card and pulls back log-linearly
// to show the whole wall, which can then fade to a faint texture behind a typed title and subtitle.
import { el, px, prog, lerp, clamp01, ease, media, rgba, rng, measurer } from '../kit.js';

// Card geometry in units of the column pitch P (measured from the reference wall).
const CARD = { w: 0.887, h: 0.64, row: 0.835, inset: 0.016, imgAspect: 1.77, radius: 0.027, font: 0.043 };
const PULL_EASE = [0.25, 0.2, 0.75, 1]; // fitted: 21% of the log zoom at 0.2, 65% at 0.56, ~99% at 0.94
const START_DROP = 0.065; // the focus card starts a little below centre (0.565H)

function validate(p) {
  const need = (ok, msg) => { if (!ok) throw new Error(`cardWall: ${msg}`); };
  need(Array.isArray(p.images) && p.images.length > 0, '"images" is required (a list of at least one media)');
  need(Array.isArray(p.labels) && p.labels.length > 0, '"labels" is required (a list of at least one string)');
  need(p.title == null || typeof p.title === 'string' || typeof p.title?.text === 'string', '"title" needs "text"');
  need(p.subtitle == null || typeof p.subtitle === 'string' || typeof p.subtitle?.text === 'string', '"subtitle" needs "text"');
  for (const pair of p.links || []) need(Array.isArray(pair) && pair.length === 2, '"links" entries are [from, to] card indexes');
}

/** Split "**bold**" and "*accent*" markup into [{text, bold, accent}]. */
function parseMarks(text) {
  const out = [];
  const re = /\*\*(.+?)\*\*|\*(.+?)\*|([^*]+)/g;
  let m;
  while ((m = re.exec(text))) out.push(m[1] != null ? { text: m[1], bold: true } : m[2] != null ? { text: m[2], accent: true } : { text: m[3] });
  return out;
}

/** Character times for burst typing: 4-9 chars at 1 char per frame, 2-3 frame pauses, longer after punctuation. */
function burstTimes(text, start, seed, frame = 1 / 30) {
  const r = rng(seed);
  const times = [];
  let t = start, left = 0;
  for (const ch of text) {
    if (left === 0) { left = 4 + Math.floor(r() * 6); if (times.length) t += (2 + Math.floor(r() * 2)) * frame; }
    times.push(t);
    t += frame;
    left--;
    if (/[,.;:!?]/.test(ch)) { t += 4 * frame; left = 0; }
  }
  return times;
}

/** A typed line with bold/accent spans and a block caret that blinks after the last char, then goes. */
function typedLine(ctx, parent, text, { size, y, weight, caretColor, at, times, hold }) {
  const f = ctx.font('display');
  const segs = parseMarks(text);
  const plain = segs.map((s) => s.text).join('');
  const node = el('div', { position: 'absolute', left: '0', width: px(ctx.W), top: px(y - size * 0.6), textAlign: 'center', whiteSpace: 'pre', fontFamily: `"${f.family}"`, fontWeight: String(weight), fontSize: px(size), lineHeight: '1.2', color: ctx.pal.ink, zIndex: '20' }, parent);
  const spans = segs.map((s) => {
    const span = el('span', { fontWeight: s.bold || s.accent ? '700' : String(weight), color: s.accent ? ctx.accent : ctx.pal.ink }, node);
    return { span, text: s.text };
  });
  const caret = el('span', { display: 'inline-block', width: '0.6em', height: '0.82em', verticalAlign: '-0.08em', background: caretColor }, node);
  const charTimes = times(plain, at);
  const end = charTimes[charTimes.length - 1] ?? at;
  ctx.cue(charTimes[0] ?? at, 'typing', -2, Math.max(0.1, end - (charTimes[0] ?? at)));
  return {
    end,
    update(t, alpha) {
      let shown = charTimes.filter((c) => t >= c).length;
      for (const s of spans) {
        const n = Math.min(s.text.length, shown);
        s.span.textContent = s.text.slice(0, n);
        shown -= n;
      }
      const lead = 0.13;
      const blink = t > end ? Math.floor((t - end) / 0.35) % 2 === 0 : true;
      caret.style.opacity = t >= at - lead && t < end + hold && blink ? '1' : '0';
      node.style.opacity = String(alpha);
    },
  };
}

/** Grid size: at least what the caller asks, and enough to cover the frame at the end of the pull. */
function gridSize(p, ctx, endPx) {
  const needCols = Math.ceil(ctx.W / endPx) + 3, needRows = Math.ceil(ctx.H / (endPx * CARD.row)) + 3;
  const cols = Math.max(p.cols ?? 0, needCols), rows = Math.max(p.rows ?? 0, needRows);
  if (cols * rows > 2600) ctx.warn(`cardWall: ${cols} x ${rows} cards is heavy to render; raise endPitch`);
  return { cols, rows };
}

/** Pick image and label per card so neighbours rarely repeat. */
function assignCards(p, count, focus) {
  const r = rng(p.seed ?? 11);
  const cards = [];
  for (let i = 0; i < count; i++) {
    const left = cards[i - 1];
    let img = Math.floor(r() * p.images.length), lab = Math.floor(r() * p.labels.length);
    if (left && img === left.img && p.images.length > 1) img = (img + 1) % p.images.length;
    if (left && lab === left.lab && p.labels.length > 1) lab = (lab + 1) % p.labels.length;
    const tag = p.tags?.length && r() < (p.tagShare ?? 0.45) ? p.tags[Math.floor(r() * p.tags.length)] : '';
    const badge = p.badges?.length ? p.badges[Math.floor(r() * p.badges.length)] : '';
    cards.push({ img, lab, tag, badge });
  }
  if (cards[focus]) Object.assign(cards[focus], { img: p.focusImage != null ? -1 : 0, lab: p.focusLabel != null ? -1 : 0, focus: true });
  return cards;
}

function buildCard(ctx, world, P, x, y, c, p) {
  const w = CARD.w * P, h = CARD.h * P, inset = CARD.inset * P;
  const imgW = w - inset * 2, imgH = imgW / CARD.imgAspect;
  const card = el('div', { position: 'absolute', left: px(x), top: px(y), width: px(w), height: px(h), borderRadius: px(CARD.radius * P), background: ctx.pal.panel, border: `1px solid ${ctx.pal.line}`, boxShadow: ctx.shadow(0.3), overflow: 'hidden' }, world);
  const box = el('div', { position: 'absolute', left: px(inset), top: px(inset), width: px(imgW), height: px(imgH), borderRadius: px(CARD.radius * P * 0.6), overflow: 'hidden', background: ctx.pal.bg2 }, card);
  media(ctx, box, c.img < 0 ? p.focusImage : p.images[c.img]);
  const f = ctx.font('display'), fs = CARD.font * P;
  const row = el('div', { position: 'absolute', left: px(inset * 1.2), right: px(inset * 1.2), top: px(inset + imgH), bottom: '0', display: 'flex', alignItems: 'center', justifyContent: 'space-between', fontFamily: `"${f.family}"`, fontSize: px(fs), whiteSpace: 'nowrap', color: ctx.pal.panelInk || ctx.pal.ink }, card);
  const name = el('span', { overflow: 'hidden', textOverflow: 'clip', fontWeight: c.focus ? '700' : String(f.weight) }, row);
  name.textContent = c.lab < 0 ? p.focusLabel : p.labels[c.lab];
  if (c.tag) {
    const tag = el('span', { color: ctx.accent, fontWeight: '700', fontSize: px(fs * 0.86), marginLeft: px(fs) }, row);
    tag.textContent = c.tag;
  }
  if (c.badge) {
    const pill = el('div', { position: 'absolute', left: px(inset * 1.8), top: px(inset * 1.8), padding: `${px(fs * 0.18)} ${px(fs * 0.4)}`, borderRadius: px(fs), background: ctx.accent, color: ctx.accentInk, fontFamily: `"${f.family}"`, fontWeight: '700', fontSize: px(fs * 0.86), lineHeight: '1.2' }, card);
    pill.textContent = c.badge;
  }
  return card;
}

/** Dashed parent-to-fork curves from the bottom of one card into the row gap and onto another card's top. */
function drawLinks(ctx, world, P, pos, pairs, size) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  Object.assign(svg.style, { position: 'absolute', left: '0', top: '0', overflow: 'visible', pointerEvents: 'none' });
  svg.setAttribute('width', String(size.w));
  svg.setAttribute('height', String(size.h));
  world.appendChild(svg);
  const gap = (CARD.row - CARD.h) * P;
  for (const [a, b] of pairs) {
    if (!pos[a] || !pos[b]) continue;
    const ax = pos[a].x + CARD.w * P * 0.12, ay = pos[a].y + CARD.h * P;
    const bx = pos[b].x + CARD.w * P * 0.55, by = pos[b].y;
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    const d = by > ay ? `M${ax} ${ay} C${ax} ${ay + gap * 0.9} ${bx} ${by - gap * 1.4} ${bx} ${by}` : `M${ax} ${ay} C${ax} ${ay + gap * 0.8} ${bx} ${ay + gap * 0.3} ${bx} ${ay + gap * 0.5}`;
    path.setAttribute('d', d);
    Object.entries({ fill: 'none', stroke: rgba(ctx.accent, 0.55), 'stroke-width': String(P * 0.006), 'stroke-dasharray': `${P * 0.02} ${P * 0.014}`, 'stroke-linecap': 'round' }).forEach(([k, v]) => path.setAttribute(k, v));
    svg.appendChild(path);
  }
}

/** Default links: about one card in seven forks to a card in the next row; one always ends on the focus card. */
function autoLinks(cols, rows, focus, seed) {
  const r = rng(seed + 5);
  const out = [];
  for (let i = 0; i < cols * (rows - 1); i++) {
    if (r() > 0.14) continue;
    const c = i % cols, shift = 1 + Math.floor(r() * 2);
    if (c + shift < cols) out.push([i, i + cols + shift]);
  }
  if (focus >= cols + 1) out.push([focus - cols - 1, focus]);
  return out;
}

export const cardWall = {
  defaults: { startPitch: 0.53, endPitch: 0.04, wallOpacity: 0.12, tags: [], badges: [] },
  build(root, p, ctx, dur) {
    validate(p);
    const sec = (v, d) => (v != null ? ctx.sec(v) : d);
    const P = p.startPitch * ctx.W;
    const { cols, rows } = gridSize(p, ctx, p.endPitch * ctx.W);
    const focus = p.focus ?? Math.floor(rows / 2) * cols + Math.floor(cols / 2);
    if (focus < 0 || focus >= cols * rows) throw new Error(`cardWall: "focus" ${focus} is outside the ${cols} x ${rows} grid`);
    const world = el('div', { position: 'absolute', left: '0', top: '0', transformOrigin: '0 0' }, root);
    const cards = assignCards(p, cols * rows, focus);
    const pos = cards.map((_, i) => ({ x: (i % cols) * P, y: Math.floor(i / cols) * CARD.row * P }));
    const nodes = cards.map((c, i) => buildCard(ctx, world, P, pos[i].x, pos[i].y, c, p));
    drawLinks(ctx, world, P, pos, p.links || autoLinks(cols, rows, focus, p.seed ?? 11), { w: cols * P, h: rows * CARD.row * P });
    const others = nodes.filter((_, i) => i !== focus);
    const centre = (i) => ({ x: pos[i].x + CARD.w * P / 2, y: pos[i].y + CARD.h * P / 2 });
    const fc = centre(focus), wc = { x: (cols * P - (1 - CARD.w) * P) / 2, y: (rows * CARD.row * P - (CARD.row - CARD.h) * P) / 2 };

    const revealAt = sec(p.revealAt, 0);
    const pullFrom = sec(p.pullFrom, Math.min(0.6, dur * 0.1));
    const pullTo = sec(p.pullTo, Math.min(dur, pullFrom + 6.8));
    const title = typeof p.title === 'string' ? { text: p.title } : p.title;
    const sub = typeof p.subtitle === 'string' ? { text: p.subtitle } : p.subtitle;
    const fadeAt = p.fadeAt != null ? ctx.sec(p.fadeAt) : title || sub ? pullTo + 0.9 : Infinity;
    const endRatio = Math.log(p.endPitch / p.startPitch);
    const q = ease(PULL_EASE);

    ctx.cue(revealAt + 0.55, 'whoosh', -4);
    ctx.cue(pullFrom + 0.4, 'click', -6);
    if (pullTo < dur) ctx.cue(pullTo + 0.15, 'whoosh', -3);
    if (fadeAt < dur) ctx.cue(fadeAt + 0.4, 'whoosh', -5);
    const texts = buildTexts(ctx, root, title, sub, fadeAt, dur);

    return {
      update(t) {
        const k = q(clamp01((t - pullFrom) / Math.max(0.1, pullTo - pullFrom)));
        const s = Math.exp(endRatio * k);
        const cx = lerp(fc.x, wc.x, k), cy = lerp(fc.y, wc.y, k);
        world.style.transform = `translate(${px(ctx.W / 2 - cx * s)}, ${px(ctx.H * (0.5 + START_DROP * (1 - k)) - cy * s)}) scale(${s})`;
        const nb = String(prog(t, revealAt, 0.4, 'linear'));
        for (const n of others) n.style.opacity = nb;
        world.style.opacity = String(lerp(1, p.wallOpacity, prog(t, fadeAt, 0.8, 'linear')));
        for (const x of texts) x.update(t, 1);
      },
    };
  },
};

/** Title (bold mono, cap height 0.13H, accent caret) at y 0.43H; subtitle (accent/bold spans, ink caret) at 0.575H. */
function buildTexts(ctx, root, title, sub, fadeAt, dur) {
  const f = ctx.font('display');
  const fit = (text, want, weight) => {
    const plain = parseMarks(text).map((s) => s.text).join('');
    const w = measurer(f.family, weight, 0)(plain + ' ', 100) / 100;
    return Math.min(want, (ctx.W * 0.88) / Math.max(1, w));
  };
  const out = [];
  let next = fadeAt + 0.87;
  if (title) {
    const at = title.at != null ? ctx.sec(title.at) : next;
    const size = fit(title.text, (ctx.H * 0.13) / 0.73, 700);
    const line = typedLine(ctx, root, title.text, { size, y: ctx.H * 0.43, weight: 700, caretColor: ctx.accent, at, hold: 0.6, times: (s, a) => [...s].map((_, i, all) => a + 0.13 + i * Math.min(0.2, 0.75 / all.length)) });
    out.push(line);
    next = line.end + 0.73;
  }
  if (sub) {
    const at = sub.at != null ? ctx.sec(sub.at) : next;
    const size = fit(sub.text, Math.max(ctx.H * 0.037, (ctx.style.type.minPx ?? 44) * ctx.pxScale), 400);
    out.push(typedLine(ctx, root, sub.text, { size, y: ctx.H * 0.575, weight: 400, caretColor: ctx.pal.ink, at, hold: 1.0, times: (s, a) => burstTimes(s, a, 3) }));
    ctx.cue(at + 0.2, 'swish', -6);
  }
  for (const x of out) if (x.end >= dur) ctx.warn(`cardWall: typed text ends at ${x.end.toFixed(2)} s, past the ${dur.toFixed(2)} s scene`);
  return out;
}
