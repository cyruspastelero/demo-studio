// Rank candidate fonts by how closely they reproduce one line of text from a reference video frame.
// Usage: node font-match.mjs <video> <t> <x:y:w:h> "<text>" [--fonts=dir1,dir2] [--system] [--weights=300,400,500,600,700] [--save=dir]
// Method:
//  1. Grab the frame at t, crop the rect, build the ink mask like type.mjs (bg = border mode; ink where distance
//     to bg >= half the local +-48 px maximum), take the tight ink bbox, the baseline (last row with >= 30% of
//     peak density), and the median horizontal stroke run.
//  2. In one headless Chrome page, render the same text for every candidate (font file or family) and weight:
//     black on transparent canvas at 200 px, measure the ink bbox, rescale the font size so the ink height
//     equals the reference ink height, re-render and threshold alpha at 50%.
//     Default candidates: every font file in assets/fonts and site/fonts (+ any --fonts dirs). Variable files
//     take every --weights value; static files keep the weight in their name. --system adds installed families.
//  3. Align the rendered mask to the reference: left edges and baselines. Score (higher is better):
//        score = IoU - widthErr - 0.5 * |1 - strokeRatio|
//     widthErr = |renderW - refW| / refW, IoU = intersection / union of the two masks, strokeRatio = rendered
//     median stroke run / reference median stroke run.
//  4. Print `score family weight widthErr iou strokeRatio` best first, then `pick: <family> <weight>`.
//     --save=dir writes ref-mask.png and the top 3 rendered masks (aligned to the reference) as PNGs.
// Mixed weights in the line (e.g. a bold word) lower every score a little; compare scores, not absolutes.
import { readFileSync, readdirSync, existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { deflateSync } from 'node:zlib';
import { basename, extname, join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { grab, dist, median, round, parseRect } from './lib.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const SYSTEM_FAMILIES = ['SF Pro Display', 'SF Mono', 'Menlo', 'Helvetica Neue', 'Arial', 'Georgia', 'Times New Roman', 'Courier New', 'JetBrains Mono'];
const NAME_WEIGHTS = [['thin', 100], ['extralight', 200], ['light', 300], ['regular', 400], ['medium', 500], ['semibold', 600], ['extrabold', 800], ['bold', 700], ['black', 900]];

const fail = (msg) => { console.error(`font-match: ${msg}`); process.exit(1); };
const args = process.argv.slice(2);
const pos = args.filter((a) => !a.startsWith('--'));
const opt = Object.fromEntries(args.filter((a) => a.startsWith('--')).map((a) => { const [k, ...v] = a.slice(2).split('='); return [k, v.length ? v.join('=') : true]; }));
const [video, tArg, rectArg, text] = pos;
if (!text) { console.error('usage: node font-match.mjs <video> <t> <x:y:w:h> "<text>" [--fonts=dir1,dir2] [--system] [--weights=300,400,500,600,700] [--save=dir]'); process.exit(2); }
const rect = parseRect(rectArg);
if (![rect.x, rect.y, rect.w, rect.h].every(Number.isFinite) || rect.w < 8 || rect.h < 8) fail(`bad rect "${rectArg}", expected x:y:w:h in frame pixels`);
const weights = String(opt.weights || '300,400,500,600,700').split(',').map(Number);
if (!weights.every(Number.isFinite)) fail(`bad --weights "${opt.weights}"`);

// ---- 1. reference mask ----
let frame;
try { frame = await grab(video, Number(tArg)); } catch (e) { fail(`could not grab frame at t=${tArg} from ${video}: ${e.message}`); }
if (rect.x < 0 || rect.y < 0 || rect.x + rect.w > frame.w || rect.y + rect.h > frame.h) fail(`rect ${rectArg} is outside the ${frame.w}x${frame.h} frame`);
const ref = referenceMask(frame, rect);
if (!ref) fail(`no ink found in rect ${rectArg} at t=${tArg}`);

function referenceMask(f, { x: rx, y: ry, w: rw, h: rh }) {
  const P = (x, y) => { const i = ((ry + y) * f.w + rx + x) * 3; return [f.buf[i], f.buf[i + 1], f.buf[i + 2]]; };
  const bins = new Map();
  const add = (p) => { const k = (p[0] >> 3) << 10 | (p[1] >> 3) << 5 | (p[2] >> 3); const e = bins.get(k) || { s: [0, 0, 0], c: 0 }; e.s = e.s.map((v, i) => v + p[i]); e.c++; bins.set(k, e); };
  for (let x = 0; x < rw; x++) { add(P(x, 0)); add(P(x, rh - 1)); }
  for (let y = 0; y < rh; y++) { add(P(0, y)); add(P(rw - 1, y)); }
  const top = [...bins.values()].sort((a, b) => b.c - a.c)[0];
  const bg = top.s.map((v) => v / top.c);
  const D = new Float32Array(rw * rh);
  for (let y = 0; y < rh; y++) for (let x = 0; x < rw; x++) D[y * rw + x] = dist(P(x, y), bg);
  const colMax = Array.from({ length: rw }, (_, x) => { let m = 0; for (let y = 0; y < rh; y++) m = Math.max(m, D[y * rw + x]); return m; });
  const localMax = colMax.map((_, x) => Math.max(...colMax.slice(Math.max(0, x - 48), Math.min(rw, x + 49))));
  const m = new Uint8Array(rw * rh);
  for (let y = 0; y < rh; y++) for (let x = 0; x < rw; x++) m[y * rw + x] = localMax[x] > 40 && D[y * rw + x] >= 0.5 * localMax[x] ? 1 : 0;
  return cropMask(m, rw, rh);
}

// Tight bbox crop of a mask, plus baseline (relative to the bbox top) and median stroke run.
function cropMask(m, w, h) {
  let x0 = w, x1 = -1, y0 = h, y1 = -1;
  const rows = new Array(h).fill(0);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (m[y * w + x]) { rows[y]++; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  if (x1 < 0) return null;
  const cw = x1 - x0 + 1, ch = y1 - y0 + 1, data = new Uint8Array(cw * ch);
  for (let y = 0; y < ch; y++) for (let x = 0; x < cw; x++) data[y * cw + x] = m[(y + y0) * w + x + x0];
  const peak = Math.max(...rows); let baseline = y0; rows.forEach((c, y) => { if (c >= 0.3 * peak) baseline = y; });
  const runs = [];
  for (let y = 0; y < ch; y++) { let r = 0; for (let x = 0; x <= cw; x++) { if (x < cw && data[y * cw + x]) r++; else if (r) { if (r <= ch * 0.5) runs.push(r); r = 0; } } }
  return { w: cw, h: ch, data, baseline: baseline - y0, stroke: median(runs) };
}

// ---- 2. candidates ----
const candidates = [];
const dirs = [join(HERE, '../../assets/fonts'), join(HERE, '../../site/fonts'), ...String(opt.fonts || '').split(',').filter(Boolean).map((d) => resolve(d))];
for (const dir of dirs) {
  if (!existsSync(dir)) { if (dir.includes(String(opt.fonts))) fail(`--fonts directory not found: ${dir}`); continue; }
  for (const file of readdirSync(dir).sort()) {
    const ext = extname(file).toLowerCase(); if (!['.woff2', '.woff', '.ttf', '.otf'].includes(ext)) continue;
    const stem = basename(file, extname(file)); const lower = stem.toLowerCase();
    const variable = /variable|\[wght\]|-vf/.test(lower) || !NAME_WEIGHTS.some(([n]) => lower.includes(n)) && !/-/.test(stem);
    const staticWeight = (NAME_WEIGHTS.find(([n]) => lower.includes(n)) || [0, 400])[1];
    candidates.push({ label: stem.replace(/Variable$/, ''), file: join(dir, file), ext, weights: variable ? weights : [staticWeight], family: `fm-${candidates.length}` });
  }
}
if (opt.system) for (const fam of SYSTEM_FAMILIES) candidates.push({ label: fam, system: fam, weights, family: fam });
if (!candidates.length) fail('no candidate fonts: no font files in assets/fonts, site/fonts or --fonts, and --system not set');

const pageFn = async ({ cands, text, refH }) => {
  const mime = { '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.otf': 'font/otf' };
  const cv = document.createElement('canvas'); const ctx = cv.getContext('2d', { willReadFrequently: true });
  const present = (fam) => ['monospace', 'serif', 'sans-serif'].some((g) => { const t = 'mmmmmlliWW@#'; ctx.font = `100px ${g}`; const a = ctx.measureText(t).width; ctx.font = `100px "${fam}", ${g}`; return ctx.measureText(t).width !== a; });
  const render = (family, weight, size) => {
    ctx.font = `${weight} ${size}px "${family}"`;
    const w = Math.ceil(ctx.measureText(text).width + size), h = Math.ceil(size * 2), base = Math.round(size * 1.4);
    cv.width = w; cv.height = h; ctx.font = `${weight} ${size}px "${family}"`; ctx.fillStyle = '#000'; ctx.textBaseline = 'alphabetic';
    ctx.fillText(text, size / 2, base);
    const d = ctx.getImageData(0, 0, w, h).data; let x0 = w, x1 = -1, y0 = h, y1 = -1;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (d[(y * w + x) * 4 + 3] >= 128) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
    return { d, w, x0, x1, y0, y1, base };
  };
  const out = [];
  for (const c of cands) {
    let family = c.family;
    if (c.fileB64) {
      const bin = Uint8Array.from(atob(c.fileB64), (ch) => ch.charCodeAt(0));
      const wr = c.weights.length > 1 ? '1 1000' : String(c.weights[0]);
      try { const face = new FontFace(family, bin.buffer, { weight: wr }); await face.load(); document.fonts.add(face); }
      catch (e) { out.push({ label: c.label, error: `font failed to load: ${e.message}` }); continue; }
    } else if (!present(family)) { out.push({ label: c.label, error: 'not installed' }); continue; }
    for (const weight of c.weights) {
      const a = render(family, weight, 200);
      if (a.x1 < 0) { out.push({ label: c.label, weight, error: 'rendered no ink' }); continue; }
      const size = 200 * refH / (a.y1 - a.y0 + 1);
      const b = render(family, weight, size);
      if (b.x1 < 0) { out.push({ label: c.label, weight, error: 'rendered no ink' }); continue; }
      const cw = b.x1 - b.x0 + 1, ch = b.y1 - b.y0 + 1; let bits = '';
      for (let y = b.y0; y <= b.y1; y++) for (let x = b.x0; x <= b.x1; x++) bits += b.d[(y * b.w + x) * 4 + 3] >= 128 ? '1' : '0';
      out.push({ label: c.label, weight, w: cw, h: ch, baseline: b.base - b.y0, bits });
    }
  }
  return out;
};

let browser;
let rendered;
try {
  const { chromium } = createRequire(import.meta.url)(process.env.MOTION_PLAYWRIGHT || 'playwright-core');
  try { browser = await chromium.launch({ channel: 'chrome', args: ['--font-render-hinting=none', '--disable-lcd-text', '--force-color-profile=srgb'] }); }
  catch (e) { fail(`browser launch failed: ${e.message.split('\n')[0]}`); }
  const page = await browser.newPage({ viewport: { width: 800, height: 600 }, deviceScaleFactor: 1 });
  const cands = candidates.map((c) => ({ label: c.label, family: c.family, weights: c.weights, fileB64: c.file ? readFileSync(c.file).toString('base64') : null }));
  rendered = await page.evaluate(pageFn, { cands, text, refH: ref.h });
} catch (e) { fail(`rendering candidates failed: ${e.message}`); }
finally { if (browser) await browser.close().catch((e) => console.error(`font-match: closing browser failed: ${e.message}`)); }

// ---- 3. score ----
function place(r) { // rendered mask on a grid aligned to the reference (left edges, baselines)
  const dy = ref.baseline - r.baseline, pad = Math.ceil(ref.h), W = Math.max(ref.w, r.w), H = Math.max(ref.h, r.h) + 2 * pad;
  const refG = new Uint8Array(W * H), rG = new Uint8Array(W * H);
  for (let y = 0; y < ref.h; y++) for (let x = 0; x < ref.w; x++) refG[(y + pad) * W + x] = ref.data[y * ref.w + x];
  for (let y = 0; y < r.h; y++) for (let x = 0; x < r.w; x++) { const gy = y + dy + pad; if (gy >= 0 && gy < H && r.bits[y * r.w + x] === '1') rG[gy * W + x] = 1; }
  return { W, H, refG, rG };
}
const results = [], skipped = [];
for (const r of rendered) {
  if (r.error) { skipped.push(`${r.label}${r.weight ? ' ' + r.weight : ''}: ${r.error}`); continue; }
  const g = place(r); let inter = 0, union = 0;
  for (let i = 0; i < g.refG.length; i++) { const a = g.refG[i], b = g.rG[i]; inter += a & b; union += a | b; }
  const runs = [];
  for (let y = 0; y < r.h; y++) { let n = 0; for (let x = 0; x <= r.w; x++) { if (x < r.w && r.bits[y * r.w + x] === '1') n++; else if (n) { if (n <= r.h * 0.5) runs.push(n); n = 0; } } }
  const iou = inter / union, widthErr = Math.abs(r.w - ref.w) / ref.w, strokeRatio = median(runs) / ref.stroke;
  results.push({ score: iou - widthErr - 0.5 * Math.abs(1 - strokeRatio), label: r.label, weight: r.weight, widthErr, iou, strokeRatio, g });
}
if (!results.length) fail(`no candidate rendered: ${skipped.join('; ')}`);
results.sort((a, b) => b.score - a.score);
// Installed fonts without a requested weight fall back to the nearest face: merge identical renders.
const seen = new Map();
for (const r of results.slice()) {
  const key = `${r.label}|${r.g.rG.join('')}`; const first = seen.get(key);
  if (first) { first.weight = `${first.weight}/${r.weight}`; results.splice(results.indexOf(r), 1); } else seen.set(key, r);
}
console.log('score   family  weight  widthErr  iou  strokeRatio');
for (const r of results) console.log([round(r.score, 3).toFixed(3), r.label, r.weight, round(r.widthErr, 3), round(r.iou, 3), round(r.strokeRatio, 2)].join('  '));
for (const s of skipped) console.error(`skipped ${s}`);
console.log(`pick: ${results[0].label} ${results[0].weight}`);

// ---- 4. save PNGs ----
if (opt.save && opt.save !== true) {
  mkdirSync(opt.save, { recursive: true });
  const writeMask = (name, g, W, H) => { writeFileSync(join(opt.save, name), png(W, H, g)); };
  const top1 = results[0].g;
  writeMask('ref-mask.png', top1.refG, top1.W, top1.H);
  results.slice(0, 3).forEach((r, i) => writeMask(`rank${i + 1}-${r.label}-${r.weight}.png`.replace(/[\s/]+/g, "_"), r.g.rG, r.g.W, r.g.H));
  console.log(`saved masks to ${resolve(opt.save)}`);
}
function png(w, h, m) { // 8-bit gray PNG, ink black on white
  const raw = Buffer.alloc((w + 1) * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) raw[y * (w + 1) + 1 + x] = m[y * w + x] ? 0 : 255;
  const crcT = Array.from({ length: 256 }, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
  const crc = (b) => { let c = 0xffffffff; for (const v of b) c = crcT[(c ^ v) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
  const chunk = (type, data) => { const t = Buffer.concat([Buffer.from(type), data]); const len = Buffer.alloc(4); len.writeUInt32BE(data.length); const c = Buffer.alloc(4); c.writeUInt32BE(crc(t)); return Buffer.concat([len, t, c]); };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 0;
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ihdr), chunk('IDAT', deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]);
}
