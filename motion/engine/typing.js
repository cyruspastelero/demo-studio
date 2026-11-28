// Typing pace, shared by the engine (kit.js) and tests. No DOM.

/**
 * When each character of a typed line appears, in seconds from its start (plus the total). With
 * style.text.burst the pace is human: bursts of `min`-`max` characters at `cps`, a `pauseMs` gap between
 * bursts and `punctuationMs` more after , . ; : (deterministic, so every render matches). Otherwise an
 * even `charMs`. Either way it is squeezed to fit 85% of `within`.
 */
export function typeSchedule(st, text, within = Infinity) {
  const n = text.length;
  const times = new Array(n);
  const b = st.burst;
  let t = 0;
  if (b) {
    const rnd = (i, k) => (((i + 1) * 2654435761 + k * 40503) >>> 0) % 1000 / 1000;
    let left = 0, burst = 0;
    for (let i = 0; i < n; i++) {
      if (left === 0) { if (i > 0) t += (b.pauseMs[0] + rnd(burst, 1) * (b.pauseMs[1] - b.pauseMs[0])) / 1000; left = b.min + Math.floor(rnd(burst, 2) * (b.max - b.min + 1)); burst++; }
      times[i] = t; t += 1 / b.cps; left--;
      if (/[,.;:]/.test(text[i]) && i < n - 1) { t += (b.punctuationMs ?? 0) / 1000; left = 0; }
    }
  } else {
    const per = (st.charMs ?? 50) / 1000;
    for (let i = 0; i < n; i++) { times[i] = t; t += per; }
  }
  const fit = Math.min(1, ((within ?? Infinity) * 0.85) / (t || 1));
  return { times: times.map((x) => x * fit), total: t * fit };
}
