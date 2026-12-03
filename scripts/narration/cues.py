"""Sound cues under the narration: a soft swish on every page change, plus the cues a demo asks for.

Clicks (K4) come from the takes' .clicks.json and stay in mix.click_chain. This module adds the rest,
all from the bundled kit in motion/sfx-kit (Kenney CC0 recordings):

- page change: a scene that opens a new page (not `"wide": false`, which continues the page before)
  gets a swish just before it lands. On by default, quiet (-24 dB); `voice.sfx.page_change: false`
  turns it off, `voice.sfx.page_change_gain` sets the level.
- item cues: a sequence item's `"cues": [{"at": 1.2, "name": "pop", "gain": -20}]`, `at` in seconds
  into that item (after trim and speed), for moments the viewer should feel: a result appearing
  (pop), a task finished (success), a notification (notify).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .core import SAMPLE_RATE, ItemTiming, NarrateError

KIT = Path(__file__).resolve().parents[2] / "motion" / "sfx-kit"
PAGE_SOUND = "swish"
PAGE_GAIN_DB = -24.0
PAGE_LEAD = 0.15        # the swish starts just before the new page lands
CUE_GAIN_DB = -20.0
GAIN_RANGE = (-40.0, 0.0)


@dataclass(frozen=True)
class Cue:
    at: float       # cut seconds
    name: str       # a sound in motion/sfx-kit, without .wav
    gain_db: float


def kit_sounds() -> set[str]:
    return {p.stem for p in KIT.glob("*.wav")}


def _gain(value, where: str) -> float:
    gain = float(value)
    if not GAIN_RANGE[0] <= gain <= GAIN_RANGE[1]:
        raise NarrateError(f"{where}: gain {gain:g} dB is outside {GAIN_RANGE[0]:g} to {GAIN_RANGE[1]:g} dB",
                           ("Use a negative dB value; -20 is a subtle cue under the voice",))
    return gain


def page_changes(sequence: list[dict], timings: list[ItemTiming]) -> list[float]:
    """Cut seconds where a scene opens a new page: not the first item, not `"wide": false`."""
    return [timings[i].start for i, item in enumerate(sequence)
            if i > 0 and "scene" in item and item.get("wide", True) is not False]


def plan_cues(sequence: list[dict], timings: list[ItemTiming], total: float, sfx: dict | None = None) -> list[Cue]:
    """Every cue of the cut, sorted. Raises NarrateError on an unknown sound or a cue outside its item."""
    sfx = sfx or {}
    sounds = kit_sounds()
    cues = []
    if sfx.get("page_change", True):
        gain = _gain(sfx.get("page_change_gain", PAGE_GAIN_DB), "voice.sfx.page_change_gain")
        cues += [Cue(max(0.0, at - PAGE_LEAD), PAGE_SOUND, gain) for at in page_changes(sequence, timings)]
    for i, item in enumerate(sequence):
        for n, raw in enumerate(item.get("cues", [])):
            where = f"sequence[{i}].cues[{n}]"
            name = str(raw.get("name", ""))
            if name not in sounds:
                raise NarrateError(f"{where}: no sound '{name}' in motion/sfx-kit",
                                   (f"Pick one of: {', '.join(sorted(sounds))}",))
            at = float(raw.get("at", 0))
            if not 0 <= at <= timings[i].duration:
                raise NarrateError(f"{where}: at {at:g}s is outside the item (0 to {timings[i].duration:.2f}s)",
                                   ("`at` counts from the item's own start, after trim and speed",))
            cues.append(Cue(timings[i].start + at, name, _gain(raw.get("gain", CUE_GAIN_DB), where)))
    return sorted((c for c in cues if c.at < total), key=lambda c: c.at)


def cue_inputs(cues: list[Cue]) -> list[str]:
    """The kit files to pass to ffmpeg, one -i each, in the order cue_chain numbers them."""
    return sorted({c.name for c in cues})


def cue_chain(first_input: int, cues: list[Cue]) -> str:
    """[cues]: every cue at its cut second and gain. Sound k of cue_inputs() is input first_input + k."""
    names = cue_inputs(cues)
    graph, labels = "", []
    for k, name in enumerate(names):
        mine = [c for c in cues if c.name == name]
        graph += (f"[{first_input + k}:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
                  f"asplit={len(mine)}" + "".join(f"[s{k}_{j}]" for j in range(len(mine))) + ";")
        for j, cue in enumerate(mine):
            ms = int(round(cue.at * 1000))
            graph += f"[s{k}_{j}]volume={cue.gain_db:.1f}dB,adelay={ms}|{ms}[q{k}_{j}];"
            labels.append(f"[q{k}_{j}]")
    # No apad (it never ends after an asplit); the amix that adds [cues] takes the mix's length.
    return graph + "".join(labels) + f"amix=inputs={len(labels)}:normalize=0[cues];"
