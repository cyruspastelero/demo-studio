// Compare the sound design of our render with the reference's, from two sounds.mjs outputs.
// Usage: node sound-compare.mjs <reference.sounds.json> <ours.sounds.json>
// Rates are per minute, so a 3-minute reference compares with a 1-minute ad. A row is OFF when ours is
// outside the tolerance: rates and lengths +-50%, decay +-50%, brightness (centroid) +-25%, levels +-4 dB,
// train gaps +-25%. Fix OFF rows in the style's sounds (or the scene cues) and render again.
import fs from 'node:fs';

const [refPath, oursPath] = process.argv.slice(2);
if (!refPath || !oursPath) { console.error('usage: node sound-compare.mjs <reference.sounds.json> <ours.sounds.json>'); process.exit(2); }
const load = (p) => { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (e) { console.error(`sound-compare: cannot read ${p}: ${e.message}`); process.exit(1); } };
const ref = load(refPath).summary, ours = load(oursPath).summary;
const perMin = (s, n) => (n ?? 0) / (s.durationS / 60);
const rows = [];
let off = 0;
function row(what, a, b, tol) {
  const fmt = (v) => (v == null ? '-' : typeof v === 'number' ? String(Math.abs(v) >= 100 ? Math.round(v) : Math.round(v * 100) / 100) : String(v));
  let bad = false;
  if (typeof a === 'number' && typeof b === 'number' && tol) bad = tol.kind === 'abs' ? Math.abs(a - b) > tol.v : Math.abs(b - a) > Math.abs(a) * tol.v;
  else if (tol && (a == null) !== (b == null)) bad = true;
  else if (tol?.kind === 'eq') bad = a !== b;
  if (bad) off++;
  rows.push(`${bad ? 'OFF' : ' ok'}  ${what.padEnd(28)} ${fmt(a).padStart(18)} ${fmt(b).padStart(18)}`);
}
const rel = (v) => ({ v }), abs = (v) => ({ kind: 'abs', v }), eq = { kind: 'eq' };

row('bed', ref.bed.verdict, ours.bed.verdict, eq);
row('key', ref.key?.name, ours.key?.name, ref.key?.r > 0.6 ? eq : null);
row('events per minute', ref.eventsPerMinute, ours.eventsPerMinute, rel(0.5));
for (const k of ['note', 'swish', 'tick', 'click']) {
  const a = ref.kinds[k], b = ours.kinds[k];
  if (!a && !b) continue;
  row(`${k}: per minute`, perMin(ref, a?.count), perMin(ours, b?.count), rel(0.5));
  if (!a || !b) continue;
  row(`${k}: length s`, a.durS, b.durS, rel(0.5));
  row(`${k}: decay dB/s`, a.decayDbPerS, b.decayDbPerS, k === 'note' ? rel(0.5) : null);
  row(`${k}: level vs loudest dB`, a.relDb, b.relDb, abs(4));
  row(`${k}: brightness Hz`, a.centroidHz, b.centroidHz, rel(0.25));
  if (k === 'note') row('note: pitches', (a.notes || []).slice(0, 5).map((n) => n.split(' ')[0]).join(' '), (b.notes || []).slice(0, 5).map((n) => n.split(' ')[0]).join(' '));
}
row('trains (typing): per minute', perMin(ref, ref.trains.count), perMin(ours, ours.trains.count), rel(0.5));
row('trains: gap ms', ref.trains.gapMs, ours.trains.gapMs, rel(0.25));
row('trains: level vs loudest dB', ref.trains.relDb, ours.trains.relDb, abs(4));

console.log(`     ${'what'.padEnd(28)} ${'reference'.padStart(18)} ${'ours'.padStart(18)}`);
console.log(rows.join('\n'));
console.log(off ? `${off} row(s) OFF` : 'sound design matches within tolerance');
process.exitCode = off ? 1 : 0;
