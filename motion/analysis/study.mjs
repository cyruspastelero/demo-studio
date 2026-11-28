// One pass over a reference video: every measurement a new motion template needs, in one folder.
// Usage: node study.mjs <video> <outDir> [--max-transitions=24]
// Runs, one heavy job at a time: probe; cuts.mjs (hard cuts + per-frame track); events.mjs (soft
// transitions); refine.mjs (snap them to the frame of peak change); t10.mjs (10 fps frames around each,
// for frame-by-frame reading); sheet.mjs (an overview at 0.5 fps); colors.mjs (stage, text, panel colours
// at 8 spread-out times); tempo.mjs (music tempo and cut-to-beat offsets); sounds.mjs (every sound event,
// its kind, pitch, decay, level; the bed; the key). Writes study.json (all numbers) and STUDY.md (what
// each file is, the headline numbers, and the checks left to do by eye, font-match.mjs included).
// The folder holds frames of the reference: keep it out of the repo and delete it when the style is done.
import fs from 'node:fs';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';
import { probe, round } from './lib.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const [video, outArg] = process.argv.slice(2).filter((a) => !a.startsWith('--'));
if (!video || !outArg) { console.error('usage: node study.mjs <video> <outDir> [--max-transitions=24]'); process.exit(2); }
const opt = Object.fromEntries(process.argv.slice(2).filter((a) => a.startsWith('--')).map((a) => a.slice(2).split('=')));
const out = resolve(outArg);
fs.mkdirSync(out, { recursive: true });

function step(name, script, args) {
  process.stderr.write(`study: ${name}...\n`);
  const r = spawnSync(process.execPath, [join(here, script), ...args], { encoding: 'utf8', maxBuffer: 1 << 28, env: process.env });
  if (r.status !== 0) throw new Error(`study: ${name} (${script}) failed: ${(r.stderr || r.stdout).slice(-800)}`);
  return r.stdout;
}

const info = probe(video);
const duration = info.duration;
const cuts = JSON.parse(step('hard cuts and frame track', 'cuts.mjs', [video, join(out, 'frames.json')]).trim().split('\n').pop());
const eventLines = step('soft transitions', 'events.mjs', [join(out, 'frames.json')]).trim().split('\n').filter(Boolean);
const rough = [...new Set([...cuts.cuts.map((c) => c.t ?? c), ...eventLines.map((l) => Number(l.split('-')[0]))])].filter(Number.isFinite).sort((a, b) => a - b);
const refined = rough.length ? step('snap transitions', 'refine.mjs', [join(out, 'frames.json'), ...rough.map(String)]) : '';
// refine.mjs prints a JSON detail line, then the snapped times comma-separated on the last line.
const transitions = (refined.trim().split('\n').pop() || '').split(',').map(Number).filter((t) => Number.isFinite(t) && t > 0 && t < duration);
const picked = [...new Set(transitions.map((t) => round(t, 2)))].slice(0, Number(opt['max-transitions'] ?? 24));
if (picked.length) step('10 fps frames around transitions', 't10.mjs', [video, join(out, 't10'), ...picked.map(String)]);
step('overview sheet', 'sheet.mjs', [video, '0', String(Math.floor(duration)), '0.5', '6', join(out, 'overview.jpg'), '320']);
const times = Array.from({ length: 8 }, (_, i) => round(((i + 0.5) * duration) / 8, 2));
const colours = step('colours', 'colors.mjs', [video, times.join(',')]).trim().split('\n').map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
let tempo = null;
{
  try {
    step('tempo', 'tempo.mjs', [video, join(out, 'tempo.json'), ...(picked.length ? [`--cuts=${picked.join(',')}`] : [])]);
    tempo = JSON.parse(fs.readFileSync(join(out, 'tempo.json'), 'utf8'));
  } catch (e) { process.stderr.write(`${e.message}\n(no tempo: carrying on)\n`); }
}
let sound = null;
try {
  step('sound events', 'sounds.mjs', [video, join(out, 'sounds.json')]);
  sound = JSON.parse(fs.readFileSync(join(out, 'sounds.json'), 'utf8')).summary;
} catch (e) { process.stderr.write(`${e.message}\n(no sound analysis: carrying on)\n`); }

const stage = colours.map((c) => c.corners?.tl).filter(Boolean);
const study = { video: video.split('/').pop(), duration: round(duration, 2), size: [info.width, info.height], fps: info.fps, hardCuts: cuts.cuts.length, softTransitions: transitions.length, transitions: picked, stageColours: stage, tempo: tempo && { bpm: tempo.bpm, confidence: tempo.confidence ?? null }, sound };
fs.writeFileSync(join(out, 'study.json'), JSON.stringify(study, null, 1));

const k = sound?.kinds || {};
const md = `# Study of ${study.video}

${study.size.join('x')} at ${study.fps} fps, ${study.duration} s. Numbers: \`study.json\`. This folder holds frames of the
reference: never commit it; delete it when the style is done.

## Files

- \`overview.jpg\`: the whole video at 0.5 fps, 6 a row (left to right, top to bottom).
- \`t10/sheet-N.jpg\`: one row per transition, 10 frames at 10 fps from 0.5 s before it. \`t10/<t>/\` has the frames.
- \`frames.json\`: per-frame scene score, frame difference and edge energy (blur shows as a dip).
- \`sounds.json\`: every sound event with its kind, pitch, decay and level. \`tempo.json\`: tempo and beat grid.

## Headline numbers

- Cuts: ${study.hardCuts} hard, ${study.softTransitions} soft transitions (${round(study.duration / Math.max(1, study.hardCuts + study.softTransitions), 2)} s per shot on average).
- Stage colour at 8 times: ${stage.join(' ')}.
- Tempo: ${tempo ? `${tempo.bpm} BPM` : 'none found'}.
- Sound: ${sound ? `${sound.bed.verdict} (floor ${sound.floorDb} dBFS); key ${sound.key?.name} (r ${sound.key?.r}); ${sound.eventsPerMinute} events a minute` : 'not analysed'}.
${sound ? Object.entries(k).map(([n, v]) => `  - ${n}: ${v.count}, ${v.durS} s, ${v.decayDbPerS} dB/s, ${v.relDb} dB under the loudest, ${v.centroidHz} Hz${v.notes ? `, notes ${v.notes.slice(0, 6).join(', ')}` : ''}`).join('\n') : ''}
${sound ? `  - typing trains: ${sound.trains.count}, ${sound.trains.gapMs} ms apart, ${sound.trains.relDb} dB` : ''}

## Left to do by eye (tick each)

- [ ] Read \`overview.jpg\`, then every \`t10/sheet-N.jpg\`: name each transition (crossfade, blur-zoom, whip,
      morph, hard cut, camera glide) and count its frames.
- [ ] For each animated element type (headline reveal, panel entry, camera push, exit, counter, cursor),
      track it at native fps with \`track.mjs\` and record the fitted cubic-bezier and duration.
- [ ] Typing speed: frames 0.1 s apart in a typed line; characters added per frame x fps = characters a second.
- [ ] Type: \`type.mjs\` on one caption line (cap height, stem, ink colour, accent word colour), then
      \`font-match.mjs\` with the exact text of that line (add \`--system\`); pick the best free font that
      ships, or add one with a licence that allows redistribution.
- [ ] Panels: \`flat.mjs\` for corners, border and shadow; \`panel.mjs\` for tilt.
- [ ] Sound: rebuild each kind from \`sounds.json\` (pitches, partials, decays, levels, tick gaps, the bed);
      never cut the reference's audio. Render, run \`sounds.mjs\` on our render and \`sound-compare.mjs\`
      until no row is OFF (or the row's difference is explained in ANALYSIS.md).
- [ ] Music: the bed verdict, tempo and key say what to use: a library track of that tempo and mood, a
      generated one, or a synthesised bed in the key. Never the reference's own recording.
`;
fs.writeFileSync(join(out, 'STUDY.md'), md);
console.log(JSON.stringify({ ok: true, out, transitions: picked.length, sound: Boolean(sound), tempo: Boolean(tempo) }));
