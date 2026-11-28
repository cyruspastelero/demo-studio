// Sound design of a reference: every sound event, what kind it is, and its numbers.
// Usage: node sounds.mjs <video> <out.json> [--from=s] [--to=s]
// 1. ffmpeg (heavy-locked) decodes to mono f32le at 22050 Hz.
// 2. STFT (2048 / hop 128, Hann): level (dBFS), positive log-magnitude flux, spectral flatness, centroid.
// 3. Onsets are flux peaks over a running median + 4 MADs that also rise 6 dB over the noise floor.
//    An event runs until its level drops 30 dB under its peak, to the floor, or to the next onset.
// 4. Each event gets attack, length, decay (dB/s, a line fitted from the peak), level relative to the
//    loudest event, centroid, flatness, its centroid path (start/middle/end: a rising-falling swish shows
//    as low-high-low) and, when tonal, its partials and fundamental with the nearest note name.
// 5. Kinds: `tick` (< 90 ms, bright), `click` (< 90 ms, dull), `note` (tonal), `swish` (noisy, >= 150 ms),
//    `other`. Runs of 4+ ticks/clicks under 350 ms apart become a `train` (typing) with its gap and evenness.
// 6. The summary gives each kind's count and medians, the floor and whether a music bed runs under it.
// Use the numbers to rebuild the sounds (make your own, never cut the reference's audio into a video).
import fs from 'node:fs';
import { run, round, median } from './lib.mjs';

const [video, outPath] = process.argv.slice(2).filter((a) => !a.startsWith('--'));
if (!video || !outPath) { console.error('usage: node sounds.mjs <video> <out.json> [--from=s] [--to=s]'); process.exit(2); }
const opt = Object.fromEntries(process.argv.slice(2).filter((a) => a.startsWith('--')).map((a) => a.slice(2).split('=')));
const SR = 22050, N = 2048, HOP = 128, FR = SR / HOP, BIN = SR / N;
const from = Number(opt.from ?? 0), to = opt.to != null ? Number(opt.to) : null;

const args = ['-v', 'error', '-ss', String(from), ...(to != null ? ['-to', String(to)] : []), '-i', video, '-vn', '-ac', '1', '-ar', String(SR), '-f', 'f32le', '-'];
const { stdout } = await run('ffmpeg', args, { heavy: true, collectStdout: true });
// Half a second of silence on each side, so a sound that starts on the first sample (a single SFX file)
// still has an onset and a floor. Times below are shifted back by PAD.
const PAD = 0.5, raw = new Float32Array(stdout.buffer, stdout.byteOffset, Math.floor(stdout.length / 4));
if (!raw.length) { console.error(`sounds: ${video} has no audio in the window`); process.exit(1); }
const pcm = new Float32Array(raw.length + 2 * Math.round(PAD * SR)); pcm.set(raw, Math.round(PAD * SR));

function fft(re, im) { // in-place radix-2
  const n = re.length;
  for (let i = 1, j = 0; i < n; i++) { let bit = n >> 1; for (; j & bit; bit >>= 1) j ^= bit; j ^= bit; if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; } }
  for (let len = 2; len <= n; len <<= 1) {
    const a = -2 * Math.PI / len, wr = Math.cos(a), wi = Math.sin(a);
    for (let i = 0; i < n; i += len) { let cr = 1, ci = 0;
      for (let k = 0; k < len / 2; k++) { const ur = re[i + k], ui = im[i + k];
        const vr = re[i + k + len / 2] * cr - im[i + k + len / 2] * ci, vi = re[i + k + len / 2] * ci + im[i + k + len / 2] * cr;
        re[i + k] = ur + vr; im[i + k] = ui + vi; re[i + k + len / 2] = ur - vr; im[i + k + len / 2] = ui - vi;
        const t = cr * wr - ci * wi; ci = cr * wi + ci * wr; cr = t; } }
  }
}

// Per-frame features. Magnitude spectra are kept (as Float32, 0-5.5 kHz) for the partial search.
const hann = Float32Array.from({ length: N }, (_, i) => 0.5 - 0.5 * Math.cos(2 * Math.PI * i / N));
const frames = Math.floor((pcm.length - N) / HOP);
const KEEP = Math.round(5500 / BIN);
const db = new Float32Array(frames), flux = new Float32Array(frames), flat = new Float32Array(frames), cen = new Float32Array(frames);
const spec = new Array(frames);
let prev = new Float32Array(N / 2);
for (let f = 0; f < frames; f++) {
  const re = new Float32Array(N), im = new Float32Array(N); let e = 0;
  for (let i = 0; i < N; i++) { const s = pcm[f * HOP + i]; re[i] = s * hann[i]; e += s * s; }
  // Level from the middle 256 samples (12 ms), so short ticks keep their true length.
  let ec = 0; for (let i = N / 2 - 128; i < N / 2 + 128; i++) ec += pcm[f * HOP + i] ** 2;
  db[f] = 10 * Math.log10(ec / 256 + 1e-12);
  fft(re, im);
  const mag = new Float32Array(N / 2); let fl = 0, logSum = 0, sum = 0, wsum = 0;
  for (let k = 1; k < N / 2; k++) {
    const m = Math.hypot(re[k], im[k]); mag[k] = m;
    const lm = Math.log1p(100 * m), d = lm - Math.log1p(100 * prev[k]); if (d > 0) fl += d;
    logSum += Math.log(m + 1e-9); sum += m; wsum += m * k * BIN;
  }
  flux[f] = fl; flat[f] = Math.exp(logSum / (N / 2 - 1)) / (sum / (N / 2 - 1) + 1e-12); cen[f] = sum > 0 ? wsum / sum : 0;
  spec[f] = mag.slice(0, KEEP); prev = mag;
}

const sorted = [...db].sort((a, b) => a - b);
const floor = sorted[Math.floor(sorted.length * 0.1)];
// Onsets: local flux peaks over a 1 s running median + 4 MADs, 40 ms apart, 6 dB over the floor.
const W = Math.round(FR * 0.5), onsets = [];
for (let f = 1; f < frames - 1; f++) {
  if (flux[f] < flux[f - 1] || flux[f] < flux[f + 1]) continue;
  const win = Array.from(flux.subarray(Math.max(0, f - W), Math.min(frames, f + W)));
  const med = median(win), mad = median(win.map((v) => Math.abs(v - med)));
  const peakDb = Math.max(...db.subarray(f, Math.min(frames, f + Math.round(FR * 0.05))));
  if (flux[f] > med + 4 * mad + 1 && peakDb > floor + 6 && (!onsets.length || f - onsets[onsets.length - 1] > FR * 0.04)) onsets.push(f);
}

const NOTES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const noteName = (hz) => { const m = Math.round(69 + 12 * Math.log2(hz / 440)); return `${NOTES[((m % 12) + 12) % 12]}${Math.floor(m / 12) - 1}`; };

/** Partials of a tonal event: peaks of the mean spectrum over its first 300 ms after the peak. */
function partials(a, b) {
  const mean = new Float32Array(KEEP);
  for (let f = a; f < b; f++) for (let k = 0; k < KEEP; k++) mean[k] += spec[f][k] / (b - a);
  const top = Math.max(...mean);
  const peaks = [];
  for (let k = 3; k < KEEP - 1; k++) {
    if (mean[k] < mean[k - 1] || mean[k] < mean[k + 1] || mean[k] < top * 0.06) continue;
    const p = 0.5 * (mean[k - 1] - mean[k + 1]) / (mean[k - 1] - 2 * mean[k] + mean[k + 1] || 1);
    peaks.push({ hz: (k + p) * BIN, rel: 20 * Math.log10(mean[k] / top) });
  }
  peaks.sort((x, y) => y.rel - x.rel);
  const strong = peaks.slice(0, 6).sort((x, y) => x.hz - y.hz);
  // Fundamental: the lowest strong peak that most others sit near whole multiples of.
  let f0 = strong[0]?.hz ?? null, best = -1;
  for (const c of strong) {
    const fit = strong.filter((p) => { const r = p.hz / c.hz; return r > 0.95 && Math.abs(r - Math.round(r)) < 0.06; }).length;
    if (fit > best) { best = fit; f0 = c.hz; }
  }
  return { f0, partials: strong.map((p) => ({ hz: round(p.hz, 1), relDb: round(p.rel, 1) })) };
}

// Spectral frames are centred N/2 samples after their start; level frames use the same centre.
const events = onsets.map((o, i) => {
  const next = onsets[i + 1] ?? frames;
  // The local floor is the quietest level in the 150 ms before the onset (a bed or a ringing note).
  const local = o > 0 ? Math.min(...db.subarray(Math.max(0, o - Math.round(FR * 0.15)), o)) : floor;
  let pk = o; for (let f = o; f < Math.min(next, o + FR * 0.12); f++) if (db[f] > db[pk]) pk = f;
  let end = pk; while (end + 1 < next && db[end + 1] > Math.max(floor + 3, local + 4, db[pk] - 30)) end++;
  const span = (x, a, b) => median(Array.from(x.subarray(a, Math.max(a + 1, b))));
  const third = Math.max(1, Math.floor((end - o) / 3));
  // Decay: least-squares slope of level (dB) from the peak to the end.
  let sx = 0, sy = 0, sxx = 0, sxy = 0, n = 0;
  for (let f = pk; f <= end; f++) { const x = (f - pk) / FR; sx += x; sy += db[f]; sxx += x * x; sxy += x * db[f]; n++; }
  const decay = n > 3 ? (n * sxy - sx * sy) / (n * sxx - sx * sx) : null;
  const flatness = span(flat, o, end), centroid = span(cen, o, end), dur = (end - o + 1) / FR;
  const ev = {
    t: round(from - PAD + (o * HOP + N / 2) / SR, 3), dur: round(dur, 3), attackMs: Math.round(((pk - o) * 1000) / FR),
    peakDb: round(db[pk], 1), decayDbPerS: decay != null ? round(decay, 1) : null,
    centroidHz: Math.round(centroid), flatness: round(flatness, 3),
    centroidPath: [span(cen, o, o + third), span(cen, o + third, o + 2 * third), span(cen, o + 2 * third, end)].map(Math.round),
  };
  const tonal = flatness < 0.12 && dur >= 0.12;
  if (tonal) {
    const p = partials(pk, Math.min(end, pk + Math.round(FR * 0.3)) + 1);
    Object.assign(ev, { f0Hz: p.f0 ? round(p.f0, 1) : null, note: p.f0 ? noteName(p.f0) : null, partials: p.partials });
  }
  ev.kind = dur < 0.09 ? (centroid > 2000 ? 'tick' : 'click') : tonal ? 'note' : dur >= 0.15 ? 'swish' : 'other';
  if (ev.kind === 'swish') { const [a, b, c] = ev.centroidPath; ev.sweep = b > a * 1.15 && b > c * 1.15 ? 'rise-fall' : c > a * 1.2 ? 'rise' : a > c * 1.2 ? 'fall' : 'flat'; }
  return ev;
});
const loudest = Math.max(...events.map((e) => e.peakDb), -120);
for (const e of events) e.relDb = round(e.peakDb - loudest, 1);

// Trains: 4+ short events (< 250 ms) in a row, each under 350 ms after the last and of a similar
// brightness (centroid within 35%): typing, scrubbing, a ticking counter.
const trains = [];
let run_ = [];
const flush = () => { if (run_.length >= 4) { const gaps = run_.slice(1).map((e, i) => e.t - run_[i].t); const g = median(gaps);
  const sd = Math.sqrt(gaps.reduce((s, x) => s + (x - g) ** 2, 0) / gaps.length);
  trains.push({ t: run_[0].t, dur: round(run_[run_.length - 1].t - run_[0].t + run_[run_.length - 1].dur, 2), count: run_.length, gapMs: Math.round(g * 1000), evenness: round(1 - sd / g, 2), relDb: round(median(run_.map((e) => e.relDb)), 1), centroidHz: Math.round(median(run_.map((e) => e.centroidHz))) }); }
  run_ = []; };
for (const e of events) {
  const last = run_[run_.length - 1];
  const fits = e.dur < 0.25 && e.kind !== 'note' && (!last || (e.t - last.t <= 0.35 && Math.abs(e.centroidHz - last.centroidHz) <= 0.35 * last.centroidHz));
  if (!fits) { flush(); if (e.dur < 0.25 && e.kind !== 'note') run_.push(e); } else run_.push(e);
}
flush();
const inTrain = (e) => trains.some((tr) => e.t >= tr.t - 0.001 && e.t <= tr.t + tr.dur);

const kinds = {};
for (const k of ['note', 'swish', 'tick', 'click', 'other']) {
  const es = events.filter((e) => e.kind === k && !inTrain(e));
  if (!es.length) continue;
  const m = (key) => { const v = es.map((e) => e[key]).filter((x) => x != null); return v.length ? round(median(v), 2) : null; };
  kinds[k] = { count: es.length, durS: m('dur'), attackMs: m('attackMs'), decayDbPerS: m('decayDbPerS'), relDb: m('relDb'), centroidHz: m('centroidHz') };
  if (k === 'note') {
    const names = {}; es.forEach((e) => e.note && (names[e.note] = (names[e.note] || 0) + 1));
    kinds[k].f0Hz = m('f0Hz'); kinds[k].notes = Object.entries(names).sort((a, b) => b[1] - a[1]).map(([n, c]) => `${n} x${c}`);
  }
  if (k === 'swish') { const s = {}; es.forEach((e) => (s[e.sweep] = (s[e.sweep] || 0) + 1)); kinds[k].sweeps = s; }
}
// A music bed shows as sound between events: the share of frames 10 dB over the floor that no event covers.
const covered = new Uint8Array(frames);
events.forEach((e) => { const a = Math.round(((e.t - from + PAD) * SR - N / 2) / HOP); for (let f = a; f < Math.min(frames, a + Math.round(e.dur * FR)); f++) covered[f] = 1; });
let bedFrames = 0; for (let f = 0; f < frames; f++) if (!covered[f] && db[f] > floor + 10) bedFrames++;

// Key: chroma of every frame 6 dB over the floor (60 Hz to 5.5 kHz), matched to the Krumhansl-Kessler
// major and minor profiles. Sparse effects give a weak correlation; trust it above about 0.6.
const chroma = new Float64Array(12);
for (let f = 0; f < frames; f++) {
  if (db[f] < floor + 6) continue;
  for (let k = Math.ceil(60 / BIN); k < KEEP; k++) chroma[(((Math.round(12 * Math.log2((k * BIN) / 440)) + 9) % 12) + 12) % 12] += spec[f][k] ** 2;
}
const MAJOR = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], MINOR = [6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17];
const corr = (a, b) => { const ma = a.reduce((x, y) => x + y) / 12, mb = b.reduce((x, y) => x + y) / 12; let n = 0, da = 0, dbb = 0;
  for (let i = 0; i < 12; i++) { n += (a[i] - ma) * (b[i] - mb); da += (a[i] - ma) ** 2; dbb += (b[i] - mb) ** 2; } return n / Math.sqrt(da * dbb || 1); };
let key = null;
for (let r = 0; r < 12; r++) for (const [mode, prof] of [['major', MAJOR], ['minor', MINOR]]) {
  const c = corr(Array.from({ length: 12 }, (_, i) => chroma[(i + r) % 12]), prof);
  if (!key || c > key.r) key = { name: `${NOTES[r]} ${mode}`, r: round(c, 2) };
}

const summary = {
  durationS: round(raw.length / SR, 2), floorDb: round(floor, 1), loudestDb: round(loudest, 1),
  bed: { shareOfTime: round(bedFrames / frames, 3), verdict: bedFrames / frames > 0.3 ? 'music or a bed under everything' : bedFrames / frames > 0.08 ? 'a quiet bed' : 'sound effects only, near silence between' },
  key,
  events: events.length, eventsPerMinute: round(events.length / (raw.length / SR / 60), 1),
  kinds, trains: { count: trains.length, gapMs: trains.length ? Math.round(median(trains.map((t) => t.gapMs))) : null, relDb: trains.length ? round(median(trains.map((t) => t.relDb)), 1) : null },
};
fs.writeFileSync(outPath, JSON.stringify({ video, from, to, summary, trains, events }, null, 1));
console.log(JSON.stringify(summary, null, 1));
