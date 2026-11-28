// Audio: music bed + SFX cues -> one track, then two-pass EBU R128 loudnorm.
import { spawnSync } from 'node:child_process';
import { copyFileSync } from 'node:fs';

/**
 * Builds the filter graph. cues: [{t, name, gain, len?}]; sfx: {name: path}. Returns {inputs, filter}.
 * Cues without a matching SFX file are skipped (listed in `missing`).
 */
export function buildMixGraph({ music, musicLoop = false, musicStart = 0, musicGainDb = 0, duration, fadeOut = 1.5, cues = [], sfx = {}, sfxGainDb = -10, window = [0, duration] }) {
  const inputs = [];
  const parts = [];
  const labels = [];
  const missing = new Set();
  const [from, to] = window;
  const len = to - from;
  if (music) {
    // A style's bed is a short seamless loop: read it endlessly, the atrim below cuts it to length.
    inputs.push(...(musicLoop ? ['-stream_loop', '-1'] : []), '-i', music);
    const fadeStart = Math.max(0, Math.min(len, duration - from) - fadeOut);
    // apad: a track shorter than musicStart + the window would otherwise end the mix (and, through
    // -shortest, the video) early.
    parts.push(`[0:a]atrim=start=${(musicStart + from).toFixed(3)}:duration=${len.toFixed(3)},asetpts=PTS-STARTPTS,apad=whole_dur=${len.toFixed(3)},aformat=sample_rates=48000:channel_layouts=stereo,volume=${musicGainDb}dB,afade=t=out:st=${fadeStart.toFixed(3)}:d=${fadeOut}[m]`);
    labels.push('[m]');
  } else {
    // No music: a silent bed of the full length comes first, so amix (duration=first) and
    // -shortest keep the whole video instead of stopping at the first SFX.
    inputs.push('-f', 'lavfi', '-t', len.toFixed(3), '-i', 'anullsrc=r=48000:cl=stereo');
    parts.push('[0:a]anull[m]');
    labels.push('[m]');
  }
  const used = cues.filter((c) => c.t >= from - 0.05 && c.t < to);
  const fileIndex = new Map();
  for (const c of used) {
    if (!sfx[c.name]) { missing.add(c.name); continue; }
    if (!fileIndex.has(c.name)) { fileIndex.set(c.name, inputs.filter((x) => x === '-i').length); inputs.push('-i', sfx[c.name]); }
  }
  used.filter((c) => sfx[c.name]).forEach((c, i) => {
    const delay = Math.max(0, Math.round((c.t - from) * 1000));
    // A cue with a length (typing under a typed line) loops its sound and stops with a 60 ms fade.
    const len = c.len > 0 ? `,aloop=loop=-1:size=${48000 * 30},atrim=duration=${c.len.toFixed(3)},afade=t=out:st=${Math.max(0, c.len - 0.06).toFixed(3)}:d=0.060` : '';
    parts.push(`[${fileIndex.get(c.name)}:a]aformat=sample_rates=48000:channel_layouts=stereo${len},volume=${sfxGainDb + (c.gain || 0)}dB,adelay=${delay}|${delay}[s${i}]`);
    labels.push(`[s${i}]`);
  });
  parts.push(`${labels.join('')}amix=inputs=${labels.length}:normalize=0:duration=first,atrim=duration=${len.toFixed(3)}[mix]`);
  return { inputs, filter: parts.join(';'), missing: [...missing] };
}

function ff(args, what) {
  const r = spawnSync('ffmpeg', ['-hide_banner', '-nostats', ...args], { encoding: 'utf8', maxBuffer: 1 << 26 });
  if (r.status !== 0) throw new Error(`${what} failed: ${(r.stderr || '').slice(-600)}`);
  return r.stderr || '';
}

function lastJson(text) {
  const m = text.match(/\{[^{}]*"input_i"[^{}]*\}/g);
  if (!m) throw new Error('loudnorm: no measurement in ffmpeg output');
  return JSON.parse(m[m.length - 1]);
}

/** Render the mix to wav, then loudnorm in two passes to `outFile` (wav). Returns skipped cue names. */
export function renderMix(opts, rawFile, outFile, { loudness = -14, truePeak = -1.5 } = {}) {
  const { inputs, filter, missing } = buildMixGraph(opts);
  ff(['-y', ...inputs, '-filter_complex', filter, '-map', '[mix]', '-ac', '2', '-ar', '48000', '-c:a', 'pcm_s24le', rawFile], 'audio mix');
  const target = `I=${loudness}:TP=${truePeak}:LRA=11`;
  const m = lastJson(ff(['-i', rawFile, '-af', `loudnorm=${target}:print_format=json`, '-f', 'null', '-'], 'loudnorm pass 1'));
  // A silent mix measures -inf LUFS and pass 2 would fail: there is nothing to normalise, keep it as is.
  if (!Number.isFinite(Number(m.input_i))) { copyFileSync(rawFile, outFile); return { missing, firstPass: m }; }
  ff(['-y', '-i', rawFile, '-af', `loudnorm=${target}:measured_I=${m.input_i}:measured_TP=${m.input_tp}:measured_LRA=${m.input_lra}:measured_thresh=${m.input_thresh}:offset=${m.target_offset}:linear=true,alimiter=limit=${(10 ** ((truePeak - 1.0) / 20)).toFixed(4)}:level=false:asc=true`, '-ar', '48000', '-c:a', 'pcm_s24le', outFile], 'loudnorm pass 2');
  return { missing, firstPass: m };
}

/** Integrated loudness (LUFS) and true peak (dBTP) of a finished file. */
export function loudnessReport(file) {
  const text = ff(['-i', file, '-af', 'ebur128=peak=true', '-f', 'null', '-'], 'loudness report');
  const summary = text.slice(text.lastIndexOf('Summary:'));
  const i = summary.match(/I:\s+(-?[\d.]+) LUFS/);
  const tp = summary.match(/Peak:\s+(-?[\d.]+) dBFS/);
  return { integrated: i ? Number(i[1]) : null, truePeak: tp ? Number(tp[1]) : null };
}

/**
 * A cue may have a list of sounds (a melody, varied ticks): its nth occurrence plays item n mod length.
 * Returns cues renamed to `<name>#<i>` where a list applies, and a flat {name: path} map.
 */
export function expandSoundLists(cues, sfx) {
  const flat = {}, seen = {};
  for (const [name, v] of Object.entries(sfx)) {
    if (Array.isArray(v)) v.forEach((p, i) => { flat[`${name}#${i}`] = p; });
    else flat[name] = v;
  }
  const out = cues.map((c) => {
    const list = sfx[c.name];
    if (!Array.isArray(list)) return c;
    const n = seen[c.name] = (seen[c.name] ?? -1) + 1;
    return { ...c, name: `${c.name}#${n % list.length}` };
  });
  return { cues: out, sfx: flat };
}
