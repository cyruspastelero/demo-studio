#!/usr/bin/env node
// Builds the papertrail sound set from the numbers in ANALYSIS.md section 7 (measured with
// motion/analysis/sounds.mjs). Nothing is cut from the reference: tones are synthesised to its measured
// pitches, partials and decays; typing is a generated recording filtered to its measured brightness.
// Usage: node motion-templates/papertrail/make-sfx.mjs [--typing=<recording>]
//   --typing: a typing recording to process into sfx/typing.wav (otherwise the committed one is kept).
import { spawnSync } from 'node:child_process';
import { mkdirSync, renameSync, existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const out = join(dirname(fileURLToPath(import.meta.url)), 'sfx');
mkdirSync(out, { recursive: true });
const opt = Object.fromEntries(process.argv.slice(2).filter((a) => a.startsWith('--')).map((a) => a.slice(2).split('=')));

const P = '2*PI';
const HZ = { D1: 36.71, G3: 196.0, B3: 246.94, D4: 293.66, E4: 329.63, 'F#4': 369.99, A4: 440.0 };
const amp = (db) => 10 ** (db / 20);
const rate = (dbPerS) => (-dbPerS / 8.686).toFixed(3); // dB/s -> exponential amplitude rate

/** A voice: partials [ratio, dB], decay in dB/s, attack seconds, starting at `at`, slightly detuned per channel. */
function voice(f, partials, decayDbPerS, { attack = 0.004, at = 0, gain = 1, detuneCents = 0 } = {}) {
  const fd = (f * 2 ** (detuneCents / 1200)).toFixed(3);
  const env = `${gain.toFixed(3)}*gt(t,${at})*(1-exp(-(t-${at})/${attack}))*exp(-(t-${at})*${rate(decayDbPerS)})`;
  const sum = partials.map(([r, db]) => `${amp(db).toFixed(4)}*sin(${P}*${fd}*${r}*t)`).join('+');
  return `${env}*(${sum})`;
}
// Bell: the long notes (D4, F#4, B3): 2nd partial -15 dB, 3rd -17 dB, about -6 dB/s.
const BELL = [[1, 0], [2, -13], [3, -16], [4.02, -24], [5.01, -28]];
// Pluck: the short notes (E4, G3): 2nd partial -7 dB, 3rd -11 dB, about -28 dB/s.
const PLUCK = [[1, 0], [2, -7], [3, -11], [4, -16]];
// Sub: the closing D1 boom: 2nd partial -3 dB, 3rd -11 dB, sustains (about -3 dB/s).
const SUB = [[1, 0], [2, -3], [3, -11]];
// Stereo: the same voice in both channels (a detune between them makes held notes beat, which reads as
// a stream of new onsets); width comes from the short echo in each note's chain instead.
const stereo = (fn) => `aevalsrc='${fn(0)}|${fn(0)}':s=48000:c=stereo`;
// A soft felt "hammer" under each bell attack: 12 ms of filtered noise.
const hammer = 'anoisesrc=color=pink:seed=7:amplitude=0.3:d=0.02,lowpass=f=4000,afade=t=out:d=0.012';

// No echo: discrete repeats read as new onsets (sounds.mjs counts them as extra notes).
const bell = (note, d = 2.6) => ({ d, src: stereo((c) => voice(HZ[note], BELL, -6, { detuneCents: c })), mixNoise: hammer, fx: 'lowpass=f=5200' });
const KIT = {
  // Windows land on a bell, stepping through the reference's D major notes in its order.
  'note-d4': bell('D4'), 'note-fs4': bell('F#4'), 'note-b3': bell('B3', 2.2), 'note-d4b': bell('D4', 2.0),
  // Small items: a two-note pluck (E4 then G3, 0.27 s apart), as the reference pairs them.
  'pluck-e4-g3': { d: 1.0, src: stereo((c) => `${voice(HZ.E4, PLUCK, -28, { detuneCents: c })}+${voice(HZ.G3, PLUCK, -30, { at: 0.27, gain: 0.85, detuneCents: c })}`), fx: 'lowpass=f=4200' },
  'pluck-e4': { d: 0.7, src: stereo((c) => voice(HZ.E4, PLUCK, -28, { detuneCents: c })), fx: 'lowpass=f=4200' },
  // Lock-up: the D1 sub under a soft D major bell chord.
  hit: { d: 3.6, src: stereo((c) => `${voice(HZ.D1, SUB, -3, { attack: 0.02, detuneCents: 0 })}+${voice(HZ.D4, BELL, -6, { gain: 0.35, detuneCents: c })}+${voice(HZ['F#4'], BELL, -7, { gain: 0.22, at: 0.01, detuneCents: c })}+${voice(HZ.A4, BELL, -7, { gain: 0.2, at: 0.02, detuneCents: c })}`), fx: 'lowpass=f=5000,afade=t=out:st=3.1:d=0.5' },
  // Done: bell D4 then F#4.
  success: { d: 2.2, src: stereo((c) => `${voice(HZ.D4, BELL, -7, { detuneCents: c })}+${voice(HZ['F#4'], BELL, -7, { at: 0.16, detuneCents: c })}`), mixNoise: hammer, fx: 'lowpass=f=5200' },
  // One bright tick: 52 ms of noise centred near 5.3 kHz.
  tick: { d: 0.052, src: 'anoisesrc=color=white:seed=19:amplitude=0.9', fx: 'bandpass=f=4600:width_type=o:w=1.2,afade=t=in:d=0.002,afade=t=out:st=0.006:d=0.046:curve=exp' },
  // Click: 46 ms woody tock near 1.1 kHz.
  click: { d: 0.046, src: `aevalsrc='exp(-t*95)*(sin(${P}*1120*t)+0.25*sin(${P}*2310*t))+0.15*exp(-t*400)*sin(${P}*3900*t)':s=48000`, fx: '' },
};
// Transition: 0.19 s of noise, bright at the start and darker as it fades (the measured falling centroid):
// a bright short layer over a longer low layer.
KIT.swish = { d: 0.32, src: 'anoisesrc=color=white:seed=11:amplitude=0.8', fx: 'asplit[h][l];[h]highpass=f=3500,afade=t=out:d=0.08[h2];[l]bandpass=f=1200:width_type=o:w=1.5,afade=t=in:d=0.03,afade=t=out:st=0.08:d=0.24:curve=exp[l2];[h2][l2]amix=inputs=2:normalize=0' };

function ffmpeg(args, what) {
  const r = spawnSync('ffmpeg', ['-hide_banner', '-v', 'error', '-y', ...args], { encoding: 'utf8' });
  if (r.status !== 0) { console.error(`papertrail sfx: ${what} failed: ${r.stderr}`); process.exit(1); }
  return r;
}
// Peak-normalise in place, like motion/sfx-kit (the mix sets the final level).
function peakNormalise(file, targetDb) {
  const probe = spawnSync('ffmpeg', ['-hide_banner', '-i', file, '-af', 'volumedetect', '-f', 'null', '-'], { encoding: 'utf8' });
  const peak = Number(/max_volume: (-?[\d.]+) dB/.exec(probe.stderr)?.[1]);
  if (!Number.isFinite(peak)) { console.error(`papertrail sfx: could not read the peak of ${file}`); process.exit(1); }
  const tmp = `${file}.tmp.wav`;
  ffmpeg(['-i', file, '-af', `volume=${(targetDb - peak).toFixed(2)}dB`, '-c:a', 'pcm_s16le', tmp], `normalising ${file}`);
  renameSync(tmp, file);
}
// Peak levels, set so that in the mix every kind sits within a few dB of the others, as measured
// (notes -8.8, swish -7, ticks -9, clicks -10.8, typing -9 dB under the loudest event).
const LEVEL = { 'note-d4': -11, 'note-fs4': -11, 'note-b3': -11, 'note-d4b': -11, 'pluck-e4-g3': -9, 'pluck-e4': -9, success: -9, swish: -1, tick: -2, click: -3, typing: -1 };

for (const [name, k] of Object.entries(KIT)) {
  const file = join(out, `${name}.wav`);
  const chain = ['aformat=sample_rates=48000:channel_layouts=stereo', k.pre, k.fx].filter(Boolean).join(',');
  if (k.mixNoise) {
    ffmpeg(['-f', 'lavfi', '-t', String(k.d), '-i', k.src, '-f', 'lavfi', '-i', k.mixNoise,
      '-filter_complex', `[0:a]${chain}[a];[1:a]aformat=sample_rates=48000:channel_layouts=stereo[n];[a][n]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.8`, '-c:a', 'pcm_s16le', file], name);
  } else {
    ffmpeg(['-f', 'lavfi', '-t', String(k.d), '-i', k.src, '-af', `${chain},alimiter=limit=0.8`, '-c:a', 'pcm_s16le', file], name);
  }
  peakNormalise(file, LEVEL[name] ?? -3);
  console.log(file);
}

// Bed: the reference's quiet drone in D (section 7): bands at D4, A4 and D5 with low D2/A2 body, nothing
// much above 700 Hz, each band wavering slowly. 20 s long; every frequency and waver rate completes whole
// cycles in 20 s (multiples of 0.05 Hz), so the loop has no seam. Encoded as mp3 to keep the repo small.
{
  const bands = [[73.4, -6, 0.25], [110.0, -9, 0.35], [146.85, -8, 0.45], [293.65, -6, 0.3], [440.0, -10, 0.4], [587.3, -4, 0.2]];
  const expr = bands.map(([f, db, w], i) => `${amp(db).toFixed(4)}*(0.75+0.25*sin(${P}*${w}*t+${i}))*sin(${P}*${f}*t)`).join('+');
  const bed = join(out, 'bed.mp3'), wav = join(out, 'bed.tmp.wav');
  ffmpeg(['-f', 'lavfi', '-t', '20', '-i', `aevalsrc='${expr}|${expr.replace(/\+\$\{i\}/g, '')}':s=48000:c=stereo`, '-af', 'lowpass=f=750,alimiter=limit=0.8', '-c:a', 'pcm_s16le', wav], 'bed');
  peakNormalise(wav, -3);
  ffmpeg(['-i', wav, '-c:a', 'libmp3lame', '-b:a', '128k', bed], 'bed encode');
  spawnSync('/bin/rm', ['-f', wav]);
  console.log(bed);
}

// Typing: a recording, trimmed of silence, darkened to the reference's ~5.3 kHz centroid, 2.4 s long.
const typing = join(out, 'typing.wav');
if (opt.typing) {
  ffmpeg(['-i', opt.typing, '-af', 'silenceremove=start_periods=1:start_threshold=-45dB,aformat=sample_rates=48000:channel_layouts=stereo,lowpass=f=5200,highpass=f=900,atrim=duration=2.4,afade=t=out:st=2.3:d=0.1', '-c:a', 'pcm_s16le', typing], 'typing');
  peakNormalise(typing, LEVEL.typing);
  console.log(typing);
} else if (!existsSync(typing)) {
  console.error('papertrail sfx: sfx/typing.wav is missing; pass --typing=<a typing recording>');
  process.exit(1);
}
