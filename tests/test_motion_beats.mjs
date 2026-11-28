// Launch-ad engine (motion/): run with node tests/test_motion_beats.mjs (node:test, no browser).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { analyse, refineTempo } from '../motion/lib/beats.mjs';

const SR = 22050;
function clickTrack(bpm, seconds, offset = 0) {
  const s = new Float32Array(SR * seconds);
  const beat = 60 / bpm;
  for (let t = offset; t < seconds; t += beat) {
    const i0 = Math.round(t * SR);
    for (let i = 0; i < 400 && i0 + i < s.length; i++) s[i0 + i] = Math.sin(i * 0.9) * Math.exp(-i / 60);
  }
  return s;
}

test('finds the tempo of a 120 bpm click track', () => {
  const r = analyse(clickTrack(120, 12), SR);
  assert.ok(Math.abs(r.bpm - 120) < 0.5, String(r.bpm));
});

test('finds the tempo of a 96 bpm click track with an offset and its phase', () => {
  const r = analyse(clickTrack(96, 15, 0.2), SR);
  assert.ok(Math.abs(r.bpm - 96) < 0.5, String(r.bpm));
  const beat = 60 / r.bpm;
  const phaseErr = Math.min(Math.abs(r.offset - 0.2), Math.abs(r.offset - 0.2 - beat), Math.abs(r.offset + beat - 0.2));
  assert.ok(phaseErr < 0.03, `offset ${r.offset}`);
});

test('refineTempo corrects a slightly wrong coarse tempo from onsets', () => {
  const onsets = Array.from({ length: 60 }, (_, k) => 0.1 + k * 0.5);
  const r = refineTempo(onsets, 120.25, 0.1);
  assert.ok(Math.abs(r.bpm - 120) < 0.01, String(r.bpm));
});

import { buildMixGraph } from '../motion/lib/mix.mjs';

test('a mix without music starts with a silent bed as long as the ad', () => {
  const g = buildMixGraph({ duration: 29.2, cues: [{ t: 1, name: 'pop' }, { t: 2, name: 'pop' }], sfx: { pop: 'pop.wav' } });
  assert.equal(g.inputs.slice(0, 6).join(' '), '-f lavfi -t 29.200 -i anullsrc=r=48000:cl=stereo');
  assert.match(g.filter, /^\[0:a\]anull\[m\]/);
  assert.match(g.filter, /\[1:a\].*adelay=1000\|1000/);
  assert.match(g.filter, /amix=inputs=3:normalize=0:duration=first,atrim=duration=29\.200/);
});

test('with music, SFX inputs are numbered after it and cues outside the window are dropped', () => {
  const g = buildMixGraph({ music: 'm.mp3', duration: 10, window: [2, 6], cues: [{ t: 1, name: 'tick' }, { t: 3, name: 'tick' }, { t: 4, name: 'nope' }], sfx: { tick: 't.wav' } });
  assert.deepEqual(g.inputs, ['-i', 'm.mp3', '-i', 't.wav']);
  assert.match(g.filter, /\[1:a\].*adelay=1000\|1000/);
  assert.deepEqual(g.missing, ['nope']);
});

test('with music, the bed is padded to the whole window so a short track cannot cut the video short', () => {
  const g = buildMixGraph({ music: 'm.mp3', musicStart: 3, duration: 10, window: [2, 6] });
  assert.match(g.filter, /^\[0:a\]atrim=start=5\.000:duration=4\.000,asetpts=PTS-STARTPTS,apad=whole_dur=4\.000,/);
});

test('a cue with a length loops its sound and stops it at that length with a short fade', () => {
  const g = buildMixGraph({ duration: 10, cues: [{ t: 2, name: 'typing', len: 3.5 }, { t: 5, name: 'pop' }], sfx: { typing: 't.wav', pop: 'p.wav' } });
  const typing = g.filter.split(';').find((part) => part.includes('[s0]'));
  assert.match(typing, /aloop=loop=-1/);
  assert.match(typing, /atrim=duration=3\.500/);
  assert.match(typing, /afade=t=out:st=3\.440:d=0\.060/);
  const pop = g.filter.split(';').find((part) => part.includes('[s1]'));
  assert.doesNotMatch(pop, /aloop|atrim/);
});

import { expandSoundLists } from '../motion/lib/mix.mjs';

test('a cue given a list of sounds plays them in turn and wraps around', () => {
  const cues = [{ t: 1, name: 'whoosh' }, { t: 2, name: 'pop' }, { t: 3, name: 'whoosh' }, { t: 4, name: 'whoosh' }];
  const { cues: out, sfx } = expandSoundLists(cues, { whoosh: ['d4.wav', 'e4.wav'], pop: 'p.wav' });
  assert.deepEqual(out.map((c) => c.name), ['whoosh#0', 'pop', 'whoosh#1', 'whoosh#0']);
  assert.equal(sfx['whoosh#0'], 'd4.wav');
  assert.equal(sfx['whoosh#1'], 'e4.wav');
  assert.equal(sfx.pop, 'p.wav');
});

test('a looping bed is read with stream_loop so a short loop covers the whole ad', () => {
  const g = buildMixGraph({ music: 'bed.mp3', musicLoop: true, duration: 60, cues: [], sfx: {} });
  assert.deepEqual(g.inputs.slice(0, 4), ['-stream_loop', '-1', '-i', 'bed.mp3']);
  const plain = buildMixGraph({ music: 'm.mp3', duration: 60, cues: [], sfx: {} });
  assert.deepEqual(plain.inputs.slice(0, 2), ['-i', 'm.mp3']);
});
