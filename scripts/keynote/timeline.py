"""Builds the Plan from demo.json: frame-exact item starts, window runs, and every zoom, callout and
highlight placed on the cut's clock. Problems that make a render impossible raise PlanError; ones
that only miss the quality bar become warnings (build-keynote.py --strict turns them into errors)."""
from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Callable

from . import spec
from .voice_sync import Measure, WordCues
from .model import (Callout, Card, Highlight, Plan, PlanError, Run, Shot, Zoom, _card_from, _shot_from,
                    is_tight, rest_to_source, rest_ui_scale, source_to_rest, wide_rect)

Probe = Callable[[Path], tuple[float, tuple[int, int]]]


def build_plan(cfg: dict, raw_dir: Path, probe: Probe, measure: Measure | None = None) -> Plan:
    """`measure(text, line_number)` gives a voiceover line's (seconds, source) for word cues; without it
    a cue measures the line by its word count."""
    warn: list[str] = []
    cues = WordCues(cfg, warn, measure)
    sequence = cfg["sequence"]
    supplied_outro = bool(cfg.get("outro_clip"))
    items, clock = [], 0
    for index, item in enumerate(sequence):
        if "card" in item:
            card = _card_from(item, index, clock, index == len(sequence) - 1 and index > 0, warn,
                              supplied_outro)
            items.append(card)
            clock += card.frames + card.outro_frames
        else:
            shot = _shot_from(item, index, clock, raw_dir, probe, warn)
            items.append(shot)
            clock += shot.frames
    shots = tuple(i for i in items if isinstance(i, Shot))
    cards = tuple(i for i in items if isinstance(i, Card))
    if any(c.kind == "end" for c in cards[:-1]) or (cards and cards[-1].kind == "end" and items[-1] is not cards[-1]):
        raise PlanError("an end card (kind \"end\") must be the last item of the sequence")
    runs = _runs(items, shots, sequence, warn, cues)
    shots = _open_wide(_shot_zooms(shots, runs), runs, sequence, warn)
    by_index = {s.index: s for s in shots}
    items = [by_index.get(i.index, i) if isinstance(i, Shot) else i for i in items]
    zoom_spans = [(r.start / spec.FPS + z.at, r.start / spec.FPS + z.end) for r in runs for z in r.zooms]
    callouts = _callouts(sequence, shots, runs, zoom_spans, warn, cues)
    highlights = _highlights(sequence, shots, runs, warn, cues)
    shots = _keep_boxes_in_view(shots, highlights, warn)
    by_index = {s.index: s for s in shots}
    items = [by_index.get(i.index, i) if isinstance(i, Shot) else i for i in items]
    if items and isinstance(items[0], Shot) and spec.ENTRY_SECONDS > 0:  # window_in 0: already there
        warn.append("sequence[0]: the cut opens on footage, so frame 0 is an empty background; "
                    "start with a title card (bar O1)")
    first_ui = next((s.start / spec.FPS for s in shots), None)
    if first_ui is not None and first_ui > 6.0:
        warn.append(f"first product UI appears at {first_ui:.1f}s; the bar wants it by 6.0s (O4)")
    outro = cards[-1].outro_frames if cards and cards[-1].kind == "end" else 0
    return Plan(tuple(items), shots, cards, runs, callouts, highlights, clock, outro, tuple(warn), tuple(cues.records))


def _runs(items: list, shots: tuple[Shot, ...], sequence: list[dict], warn: list[str],
          cues: WordCues) -> tuple[Run, ...]:
    runs, current = [], []
    position = {shot.index: n for n, shot in enumerate(shots)}
    for item in [*items, None]:
        if isinstance(item, Shot):
            current.append(item)
            continue
        if current:
            start = current[0].start
            frames = sum(s.frames for s in current)
            zooms = tuple(z for s in current for z in _zooms(sequence[s.index], s, start, warn, cues))
            _check_zooms(zooms, frames / spec.FPS, current[0].index, warn)
            _check_zoom_pacing(zooms, frames / spec.FPS, current[0].index, warn)
            runs.append(Run(tuple(position[s.index] for s in current), start, frames, zooms,
                            fade_out=item is not None))
            current = []
    return tuple(runs)


def _shot_zooms(shots: tuple[Shot, ...], runs: tuple[Run, ...]) -> tuple[Shot, ...]:
    """Each shot gets the run's zooms that play over it, on its own clock and with the focus in px of
    its take: what Shot.crop_at needs to zoom the content inside the window (Z1 inside). A zoom still
    on when the next scene cuts in carries over (a negative `at`): the same part of the window stays
    magnified on both sides of the cut, as it did when the whole window zoomed."""
    out = list(shots)
    for run in runs:
        for n in run.shots:
            shot = shots[n]
            offset = (shot.start - run.start) / spec.FPS
            end = offset + shot.frames / spec.FPS
            own = tuple(Zoom(z.at - offset, z.scale, rest_to_source(z.focus, shot), z.hold)
                        for z in run.zooms if z.at < end and z.end > offset)
            if own:
                out[n] = dataclasses.replace(shot, zooms=own)
    return tuple(out)


GLIDE_TOLERANCE = 0.03  # W13: crop edges that move less than this share of the take width just cut


def _glide_from(before: Shot, shot: Shot) -> Shot:
    """W13: a part that continues the part before it (`"wide": false`) on the same take but with
    another crop glides there from the previous framing over WIDE_MOVE_SECONDS, eased like a zoom,
    instead of snapping to it in one frame. Another take (a different page or size) still cuts."""
    if before.source != shot.source or before.source_size != shot.source_size:
        return shot
    moved = max(abs(a - b) for a, b in zip(before.crop, shot.crop))
    if moved <= GLIDE_TOLERANCE * shot.source_size[0]:
        return shot
    return dataclasses.replace(shot, wide=before.crop, push_at=0.0)


def _open_wide(shots: tuple[Shot, ...], runs: tuple[Run, ...], sequence: list[dict],
               warn: list[str]) -> tuple[Shot, ...]:
    """W9: a scene with a tight crop opens on the whole page, holds it WIDE_HOLD s once the window is
    at rest, then eases into its crop. The push must land before the scene's first zoom (or a box
    with a fixed `at`) and leave WIDE_AFTER s on the crop; when it cannot, the scene opens on its
    crop with a warning. `"wide": false` opts a part out (it continues a part already shown wide);
    `"wide": <seconds>` sets the hold."""
    out = list(shots)
    for run in runs:
        for k, n in enumerate(run.shots):
            shot = shots[n]
            item = sequence[shot.index]
            choice = item.get("wide", True)
            if choice is False and k > 0:
                out[n] = _glide_from(out[run.shots[k - 1]], dataclasses.replace(shot, continues=True))
            if choice is False or "crop" not in item or not is_tight(shot.crop, shot.source_size):
                continue
            seconds = shot.frames / spec.FPS
            offset = (shot.start - run.start) / spec.FPS
            lead = spec.ENTRY_SECONDS if k == 0 else 0.0
            hold = spec.WIDE_HOLD if choice is True else float(choice)
            starts = [z.at - offset for z in run.zooms if offset <= z.at < offset + seconds]
            starts += [float(h["at"]) for h in item.get("highlights", [])
                       if isinstance(h.get("at"), (int, float)) and not isinstance(h.get("at"), bool)]
            if any(z.at < 0 for z in shot.inside_zooms):
                starts.append(0.0)  # zoomed in from the scene before: no room to show the whole page
            limit = min([seconds - spec.WIDE_AFTER, *starts])
            hold = min(hold, limit - spec.WIDE_MOVE_SECONDS - lead)
            if hold < spec.WIDE_MIN_HOLD:
                need = lead + spec.WIDE_MIN_HOLD + spec.WIDE_MOVE_SECONDS
                reason = (f"its first zoom or box starts at {min(starts):.1f}s" if starts and min(starts) < seconds - spec.WIDE_AFTER
                          else f"the scene is only {seconds:.1f}s")
                warn.append(f"sequence[{shot.index}] (scene {shot.key}): opens straight on its tight crop, since {reason}. "
                            f"Show the whole page first (W9): start the first zoom at {need:.1f}s or later, give the "
                            f"scene at least {need + spec.WIDE_AFTER:.1f}s, or set \"wide\": false when the part "
                            "before it already showed this page")
                continue
            out[n] = dataclasses.replace(shot, wide=wide_rect(shot.source_size), push_at=round(lead + hold, 3))
    return tuple(out)


def _needed_scale(shot: Shot, where: str, warn: list[str]) -> float:
    """Z9: the house zoom, cut down so the UI never ends up more than ZOOM_MAX_UI times its CSS size.
    1.0 (the window holds still) when the scene's crop already shows the UI that big: zooming in on
    something already large and clear looks odd. A zoom with an explicit `scale` is left alone."""
    rest = rest_ui_scale(shot)
    scale = min(spec.ZOOM_MAX, spec.ZOOM_MAX_UI / rest)
    if scale < spec.ZOOM_MIN_GAIN:
        warn.append(f"{where}: skipped, the crop already shows the UI at {rest:.1f}x its size, so a zoom would "
                    f"not make it easier to read (Z9). Remove the zoom, or give it a `scale` to force one")
        return 1.0
    if scale < spec.ZOOM_MAX - 0.01:
        warn.append(f"{where}: zooms to {scale:.2f}x, not {spec.ZOOM_MAX:g}x, because the crop already shows the UI "
                    f"at {rest:.1f}x its size (Z9)")
    return round(scale, 3)


def _zooms(item: dict, shot: Shot, run_start: int, warn: list[str], cues: WordCues) -> list[Zoom]:
    offset = (shot.start - run_start) / spec.FPS
    seconds = shot.frames / spec.FPS
    where = f"sequence[{shot.index}]"
    zooms = []
    for n, z in enumerate(item.get("zooms", [])):
        hold = float(z.get("dur", spec.ZOOM_HOLD_DEFAULT))
        focus = source_to_rest(shot.from_plan(z["focus"]), shot)
        at = cues.at(z["at"], shot.index, seconds, f"{where}.zooms[{n}].at")
        scale = float(z["scale"]) if "scale" in z else _needed_scale(shot, f"{where}.zooms[{n}]", warn)
        zooms.append(Zoom(offset + at, scale, focus, hold))
        lo, hi = spec.ZOOM_HOLD_RANGE
        if not lo <= hold <= hi:
            warn.append(f"{where}.zooms[{n}].dur: holds {hold:.1f}s; the bar wants {lo} to {hi}s (Z5)")
    legacy = item.get("zoom")
    if legacy and not item.get("zooms"):
        factor, cx, cy, at = legacy[:4]
        hold = min(4.3, seconds - at - 2 * spec.ZOOM_MOVE_SECONDS)
        if hold < 0.6:
            warn.append(f"{where}.zoom: the scene is too short to zoom in and back out; zoom skipped. "
                        "Use `zooms` with an earlier `at`, or widen `trim`")
        else:
            zooms.append(Zoom(offset + at, min(float(factor), spec.ZOOM_MAX),
                              source_to_rest(shot.from_plan((cx, cy)), shot), hold))
            warn.append(f"{where}.zoom: old [factor, x, y, start, seconds] form; converted to a {min(float(factor), spec.ZOOM_MAX)}x "
                        "zoom. Switch to `zooms: [{at, scale, focus, dur}]`")
    return zooms


def _check_zooms(zooms: tuple[Zoom, ...], run_seconds: float, first_index: int, warn: list[str]) -> None:
    ordered = sorted(zooms, key=lambda z: z.at)
    for a, b in zip(ordered, ordered[1:]):
        if b.at < a.end:
            raise PlanError(f"zooms overlap in the run starting at sequence[{first_index}]: one starts at "
                            f"{b.at:.2f}s before the previous one has eased back at {a.end:.2f}s (run time)")
    for z in ordered:
        if z.at < spec.ENTRY_SECONDS:
            warn.append(f"a zoom at run time {z.at:.2f}s starts while the window is still rising in; start it "
                        f"after {spec.ENTRY_SECONDS}s")
        if z.end > run_seconds:
            warn.append(f"a zoom at run time {z.at:.2f}s eases back at {z.end:.2f}s, after its run ends at "
                        f"{run_seconds:.2f}s; shorten `dur` or start earlier")


def _check_zoom_pacing(zooms: tuple[Zoom, ...], run_seconds: float, first_index: int, warn: list[str]) -> None:
    """A look template's pacing.zoom_every: no stretch of a window run longer than that without a zoom."""
    every = spec.ZOOM_EVERY
    if not every:
        return
    marks = sorted([0.0, run_seconds, *(z.at for z in zooms), *(z.end for z in zooms)])
    longest = max(b - a for a, b in zip(marks, marks[1:]))
    if longest > every:
        warn.append(f"the run starting at sequence[{first_index}] goes {longest:.1f}s without a zoom; the look "
                    f"paces one every {every:g}s or less (template pacing.zoom_every)")


def _callouts(sequence: list[dict], shots: tuple[Shot, ...], runs: tuple[Run, ...],
              zoom_spans: list[tuple[float, float]], warn: list[str], cues: WordCues) -> tuple[Callout, ...]:
    out: list[tuple[Callout, str]] = []
    run_starts = {r.start for r in runs}
    for shot in shots:
        item, base = sequence[shot.index], shot.start / spec.FPS
        seconds = shot.frames / spec.FPS
        where = f"sequence[{shot.index}]"
        entries = item.get("callouts")
        if entries is None and item.get("caption"):
            at = spec.ENTRY_SECONDS + 0.06 if shot.start in run_starts else 0.1
            dur = min(spec.PILL_SECONDS_DEFAULT, seconds - at - spec.PILL_EXIT)
            entries = [{"at": at, "dur": dur, "kind": "statement", "text": item["caption"],
                        **({"pos": item["caption_pos"]} if "caption_pos" in item else {}),
                        **({"font": item["caption_font"]} if "caption_font" in item else {})}] if dur >= 1.5 else []
        for n, c in enumerate(entries or []):
            dur = float(c.get("dur", spec.PILL_SECONDS_DEFAULT))
            kind = c.get("kind", "statement")
            at = cues.at(c["at"], shot.index, seconds, f"{where}.callouts[{n}].at")
            callout = Callout(base + at, base + at + dur, kind, c["text"].strip(),
                              c.get("role", "").strip(), c.get("avatar", ""),
                              (float(c["pos"][0]), float(c["pos"][1])) if "pos" in c else None, c.get("font"))
            out.append((callout, f"{where}.callouts[{n}]" if "callouts" in item else f"{where}.caption"))
            lo, hi = spec.PILL_SECONDS_RANGE
            if kind != "keys" and not lo <= dur <= hi:  # a keycap shows for the press, about 1 s
                warn.append(f"{out[-1][1]}: on screen {dur:.1f}s; the bar wants {lo} to {hi}s (C8)")
            if kind == "statement" and len(callout.text.split()) > spec.PILL_STATEMENT_MAX_WORDS:
                warn.append(f"{out[-1][1]}: {len(callout.text.split())} words; a statement pill holds at most "
                            f"{spec.PILL_STATEMENT_MAX_WORDS} (C4)")
            if kind not in spec.PILL_KINDS:
                warn.append(f"{out[-1][1]}: a {kind} pill, but the look uses only {', '.join(spec.PILL_KINDS)} pills")
            if kind == "person" and not callout.role:
                warn.append(f"{out[-1][1]}: a person pill needs `role` (\"Name, role\", C3)")
            for start, end in zoom_spans:
                if callout.start < end and callout.end + spec.PILL_EXIT > start:
                    warn.append(f"{out[-1][1]}: overlaps a zoom ({start:.2f}s to {end:.2f}s); a pill ends before a "
                                "zoom and returns after it eases back (Z7)")
    ordered = sorted(out, key=lambda pair: pair[0].start)
    for (a, _), (b, where) in zip(ordered, ordered[1:]):
        if b.start < a.end + spec.PILL_EXIT:
            raise PlanError(f"{where}: starts at {b.start:.2f}s while the previous pill is still on screen until "
                            f"{a.end + spec.PILL_EXIT:.2f}s; one pill at a time (C8)")
    return tuple(c for c, _ in ordered)


def _highlights(sequence: list[dict], shots: tuple[Shot, ...], runs: tuple[Run, ...],
                warn: list[str], cues: WordCues) -> tuple[Highlight, ...]:
    out = []
    for run in runs:
        run_base = run.start / spec.FPS
        landings = [(run_base + z.landed, run_base + z.end) for z in run.zooms]
        for shot_number in run.shots:
            shot = shots[shot_number]
            base = shot.start / spec.FPS
            own = _shot_landings(run, shot)
            automatic = 0
            for n, h in enumerate(sequence[shot.index].get("highlights", [])):
                where = f"sequence[{shot.index}].highlights[{n}]"
                x, y, w, hh = shot.from_plan(h["rect"])
                if x < 0 or y < 0 or x + w > shot.source_size[0] + 0.5 or y + hh > shot.source_size[1] + 0.5:
                    raise PlanError(f"{where}.rect: {h['rect']} is outside the take (px of a {spec.PLAN_WIDTH:g} "
                                    f"wide take, as scoutRects measures; this take is {shot.source_size[0]}x"
                                    f"{shot.source_size[1]})")
                at = cues.at(h["at"], shot.index, shot.frames / spec.FPS, f"{where}.at") if "at" in h else None
                start, zoom = _highlight_start(at, base, landings, own, where, automatic)
                automatic += "at" not in h
                end = start + float(h["dur"]) if "dur" in h else (zoom[1] if zoom else start + 2.5)
                if zoom and not 0.1 <= start - zoom[0] <= 0.3:
                    warn.append(f"{where}.at: shows {start - zoom[0]:+.2f}s after the zoom lands; the bar wants "
                                f"{spec.HIGHLIGHT_DELAY}s (H5). Leave `at` out to place it automatically")
                if not zoom:
                    warn.append(f"{where}: no zoom lands just before it; the bar pairs each box with a zoom (H5)")
                out.append(Highlight(start, end, spec.Rect(x, y, w, hh), shot_number, where))
    for h in out:
        live = sum(1 for o in out if o.start < h.end and o.end > h.start)
        if live > spec.HIGHLIGHT_MAX_ON_SCREEN:
            warn.append(f"{live} highlight boxes on screen at {h.start:.2f}s; the bar allows "
                        f"{spec.HIGHLIGHT_MAX_ON_SCREEN} (H7)")
            break
    return tuple(out)


BOX_MARGIN = 28  # frame px kept clear around a box inside a zoomed view (its padding, stroke and halo)


def _keep_boxes_in_view(shots: tuple[Shot, ...], highlights: tuple[Highlight, ...],
                        warn: list[str]) -> tuple[Shot, ...]:
    """Inside style (Z3): each zoom's view is made to hold every box drawn while it is zoomed in, by
    shifting it and, when the boxes are wider than the view, zooming in less. Without this a zoom
    aimed a little off cuts through the very thing it highlights. Warns only when a box still does
    not fit (it is larger than the scene's crop)."""
    out = list(shots)
    for n, shot in enumerate(shots):
        if not shot.inside_zooms:
            continue
        base, margin = shot.start / spec.FPS, BOX_MARGIN / shot.scale
        zooms = []
        for zoom in shot.zooms:
            boxes = [h.rect for h in highlights if h.shot == n and h.start < base + zoom.out_start
                     and h.end > base + zoom.landed]
            if not boxes:
                zooms.append(zoom)
                continue
            x0, y0 = max(shot.crop.x, min(b.x for b in boxes) - margin), max(shot.crop.y, min(b.y for b in boxes) - margin)
            x1 = min(shot.crop.right, max(b.right for b in boxes) + margin)
            y1 = min(shot.crop.bottom, max(b.bottom for b in boxes) + margin)
            zooms.append(dataclasses.replace(zoom, keep=spec.Rect(x0, y0, x1 - x0, y1 - y0)))
        out[n] = dataclasses.replace(shot, zooms=tuple(zooms))
    for h in highlights:
        if _zoomed_out_of_view(h, out[h.shot]):
            warn.append(f"{h.where}: the box is larger than what the window can show while zoomed in; "
                        "widen the scene's `crop` or shrink the `rect` (Z3)")
    return tuple(out)


def _zoomed_out_of_view(h: Highlight, shot: Shot) -> bool:
    """Inside style: the box sits in the scene's crop, but the zoom it shows over leaves part of it out."""
    def holds(view: spec.Rect) -> bool:
        return (view.x <= h.rect.x + 0.5 and view.y <= h.rect.y + 0.5 and h.rect.right <= view.right + 0.5
                and h.rect.bottom <= view.bottom + 0.5)

    shown = shot.crop_at(h.start + spec.HIGHLIGHT_IN - shot.start / spec.FPS)
    return holds(shot.crop) and not holds(shown)


def _shot_landings(run: Run, shot: Shot) -> list[tuple[float, float]]:
    """(landed, eased back) in cut seconds for the zooms that start inside this shot."""
    run_base = run.start / spec.FPS
    first, last = shot.start / spec.FPS, (shot.start + shot.frames) / spec.FPS
    return [(run_base + z.landed, run_base + z.end) for z in run.zooms if first <= run_base + z.at < last]


def _highlight_start(at: float | None, base: float, landings: list[tuple[float, float]],
                     own: list[tuple[float, float]], where: str,
                     automatic: int) -> tuple[float, tuple[float, float] | None]:
    """With `at`: that time. Without: 0.17 s after the zoom it pairs with, counted inside its own
    scene only (the first box without `at` follows the scene's first zoom, the second its second
    zoom, and so on). A zoom in another scene of the same window run never counts."""
    if at is not None:
        start = base + at
        before = [z for z in landings if z[0] <= start + 0.05 and start < z[1]]
        return start, (before[-1] if before else None)
    if len(own) <= automatic:
        have = f"its scene has {len(own)} zoom(s)" if own else "its scene has no zoom"
        raise PlanError(f"{where}: no `at`, so it follows zoom {automatic + 1} of its own scene, but {have} "
                        "(zooms in other scenes do not count). Give `at` (seconds into the scene), or add a "
                        "zoom to this scene's `zooms`")
    return own[automatic][0] + spec.HIGHLIGHT_DELAY, own[automatic]
