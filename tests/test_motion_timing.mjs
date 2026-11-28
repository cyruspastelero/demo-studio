// Launch-ad engine (motion/): run with node tests/test_motion_timing.mjs (node:test, no browser).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { resolveScenes, snapToBeat, beatSteps, totalDuration } from '../motion/lib/timing.mjs';
import { cubicBezier, ease } from '../motion/lib/easing.mjs';

test('scenes in beats start on the beat grid at 120 bpm', () => {
  const t = resolveScenes([{ beats: 8 }, { beats: 4 }, { beats: 3 }], { bpm: 120, offset: 0 }, 30);
  assert.deepEqual(t.map((s) => [s.start, s.end]), [[0, 4], [4, 6], [6, 7.5]]);
  assert.equal(totalDuration(t, 0.5), 8);
});

test('the first scene starts on the first beat offset unless start is given', () => {
  const a = resolveScenes([{ beats: 2 }], { bpm: 100, offset: 0.25 }, 30);
  assert.ok(Math.abs(a[0].start - 0.25) <= 1 / 60, String(a[0].start));
  const b = resolveScenes([{ beats: 2 }], { bpm: 100, offset: 0.25, start: 0 }, 30);
  assert.equal(b[0].start, 0);
});

test('scene times land on whole frames and never drift from the beat grid by more than half a frame', () => {
  const scenes = Array.from({ length: 40 }, () => ({ beats: 1 }));
  const t = resolveScenes(scenes, { bpm: 119.999, offset: 0, start: 0 }, 30);
  for (const s of t) {
    assert.ok(Math.abs(s.start * 30 - Math.round(s.start * 30)) < 1e-6);
  }
  const beat = 60 / 119.999;
  assert.ok(Math.abs(t[39].end - 40 * beat) <= 1 / 60 + 1e-9);
});

test('seconds and beats can be mixed; beats without bpm is an error', () => {
  const t = resolveScenes([{ duration: 1.5 }, { beats: 2 }], { bpm: 60 }, 30);
  assert.deepEqual(t.map((s) => s.end), [1.5, 3.5]);
  assert.throws(() => resolveScenes([{ beats: 2 }], {}, 30), /needs timing.bpm/);
  assert.throws(() => resolveScenes([{}], { bpm: 120 }, 30), /needs "beats" or "duration"/);
});

test('snapToBeat finds the nearest beat or subdivision', () => {
  assert.equal(snapToBeat(1.26, { bpm: 120 }), 1.5);
  assert.equal(snapToBeat(1.2, { bpm: 120 }), 1.0);
  assert.equal(snapToBeat(1.2, { bpm: 120, division: 4 }), 1.25);
  assert.equal(snapToBeat(0.1, { bpm: 120, offset: 0.3 }), 0.3);
});

test('beatSteps spreads items one per beat', () => {
  assert.deepEqual(beatSteps(3, { bpm: 120, every: 2, startBeat: 1 }), [0.5, 1.5, 2.5]);
});

test('cubic-bezier matches its endpoints and CSS ease-out shape', () => {
  const f = cubicBezier(0.22, 1, 0.36, 1);
  assert.equal(f(0), 0);
  assert.equal(f(1), 1);
  assert.ok(f(0.25) > 0.6, 'ease-out is past halfway early');
  const lin = ease('linear');
  assert.ok(Math.abs(lin(0.37) - 0.37) < 1e-4);
  assert.throws(() => ease('wobble'), /unknown easing/);
});

test('at 25 fps scene starts equal the time of their first frame exactly', () => {
  const t = resolveScenes(Array.from({ length: 60 }, () => ({ duration: 0.37 })), { start: 0 }, 25);
  for (const s of t) {
    const f = Math.round(s.start * 25);
    assert.ok(f / 25 - s.start >= 0, `scene ${s.index} starts at ${s.start}, its first frame is at ${f / 25}`);
  }
});

import { mkdtempSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { loadProject, render } from '../motion/render-motion.mjs';

function tempBoard(extra = {}) {
  const dir = mkdtempSync(join(tmpdir(), 'motion-timing-'));
  writeFileSync(join(dir, 'm.wav'), 'x');
  writeFileSync(join(dir, 'beats.json'), JSON.stringify({ bpm: 120, offset: 0.1 }));
  const board = { version: 1, brand: { name: 'Acme', accent: '#2255ff' }, scenes: [{ type: 'kineticText', beats: 2, phrases: ['Hello'] }], ...extra };
  const path = join(dir, 'board.json');
  writeFileSync(path, JSON.stringify(board));
  return path;
}

test('the beat grid from beatsFrom is shifted by musicStart so scenes land on the beat', () => {
  const p = loadProject(tempBoard({ timing: { beatsFrom: 'beats.json' }, audio: { music: 'm.wav', musicStart: 1.3 } }));
  assert.ok(Math.abs(p.timing.offset - 0.3) < 1e-9, String(p.timing.offset));
  assert.ok(Math.abs(p.timeline[0].start - 0.3) <= 1 / 60, String(p.timeline[0].start));
});

test('an --out that does not end in .mp4 is refused before any work', async () => {
  const path = tempBoard({ timing: { bpm: 120 } });
  // An invalid --size too, so a missing check fails on the size instead of starting a render.
  for (const out of ['ad.mov', 'ad.MP4']) {
    await assert.rejects(render(path, { out, size: 'none' }), /--out must end in \.mp4/);
  }
});

import { typeSchedule } from '../motion/engine/typing.js';

test('typing comes in bursts at the burst speed, pauses longer after a comma, and is the same every render', () => {
  // papertrail's values: the reference types 21-26 characters a second overall, in fast bursts.
  const st = { burst: { cps: 33, min: 4, max: 9, pauseMs: [50, 130], punctuationMs: 200 } };
  const text = 'Every version is saved, with its prompts.';
  const a = typeSchedule(st, text), b = typeSchedule(st, text);
  assert.deepEqual(a, b);
  const gaps = a.times.slice(1).map((t, i) => t - a.times[i]);
  assert.ok(gaps.filter((g) => Math.abs(g - 1 / 33) < 1e-9).length > text.length / 2, 'most gaps are the burst speed');
  assert.ok(gaps.some((g) => g > 1 / 33 + 0.05), 'there are pauses between bursts');
  const comma = text.indexOf(',');
  assert.ok(gaps[comma] >= 0.2 + 1 / 33 - 1e-9, 'the comma adds its pause');
  const cps = text.length / a.total;
  assert.ok(cps >= 19 && cps <= 27, `net ${cps.toFixed(1)} cps, the reference's 21-26 give or take`);
});

test('a typed line squeezes to fit 85% of the time it has', () => {
  const st = { burst: { cps: 30, min: 3, max: 8, pauseMs: [100, 270], punctuationMs: 220 } };
  const r = typeSchedule(st, 'A fairly long caption that cannot type out in one second.', 1);
  assert.ok(Math.abs(r.total - 0.85) < 1e-9);
  const even = typeSchedule({ charMs: 50 }, 'abcd');
  assert.deepEqual(even.times.map((t) => Math.round(t * 1000)), [0, 50, 100, 150]);
});
