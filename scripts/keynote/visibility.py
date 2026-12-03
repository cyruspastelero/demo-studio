"""Is everything the cut points at actually on screen? (quality bar V1, V2)

The engine knows where every frame puts the window, so this measures with the same numbers the render
uses (window.run_frames, map_rect, Shot.crop_at):

- V1: each highlight's UI element (its source rect, unpadded) lies inside the visible part of the
  window (the window clipped to the frame) on every frame the box shows. A rect outside the scene's
  crop, or one a zoom pushes past the frame edge, shows only in part or not at all.
- V2: each zoom's target point stays inside the visible window for the whole hold at full zoom.

build-keynote.py warns on any miss and writes the entries to plan.json `visibility`; check-cut.py
fails them. Pure: no I/O."""
from __future__ import annotations

from . import spec
from .model import Plan, Run
from .spec import Rect
from .window import WindowFrame, map_rect, run_frames

SHOWN_MIN = 0.98  # V1: share of the element that must be on screen (2% slack for rounding at an edge)


def visible_area(frame: WindowFrame) -> Rect:
    """The part of the window inside the 1920x1080 frame."""
    x0, y0 = max(frame.x, 0), max(frame.y, 0)
    x1, y1 = min(frame.x + frame.w, spec.FRAME_W), min(frame.y + frame.h, spec.FRAME_H)
    return Rect(x0, y0, max(0, x1 - x0), max(0, y1 - y0))


def shown_share(rect: Rect, view: Rect) -> float:
    """Share of rect's area inside view (1.0 for a degenerate rect that sits inside)."""
    w = max(0.0, min(rect.right, view.right) - max(rect.x, view.x))
    h = max(0.0, min(rect.bottom, view.bottom) - max(rect.y, view.y))
    area = rect.w * rect.h
    if area <= 0:
        return 1.0 if view.x <= rect.x <= view.right and view.y <= rect.y <= view.bottom else 0.0
    return w * h / area


def _frames(plan: Plan) -> dict[int, WindowFrame]:
    return {run.start + i: f for run in plan.runs for i, f in enumerate(run_frames(run))}


def _shot_at(plan: Plan, run: Run, cut_frame: int):
    for n in run.shots:
        shot = plan.shots[n]
        if shot.start <= cut_frame < shot.start + shot.frames:
            return shot
    return plan.shots[run.shots[-1]]


def report(plan: Plan) -> list[dict]:
    """One entry per highlight (V1) and per zoom that moves (V2): what, where, the smallest share on
    screen, and the cut time of that worst frame."""
    frames = _frames(plan)
    out = []
    for h in plan.highlights:
        shot = plan.shots[h.shot]
        first = round(h.start * spec.FPS)
        last = min(round((h.end + spec.HIGHLIGHT_OUT) * spec.FPS), shot.start + shot.frames) - 1
        worst, at = 1.0, h.start
        for n in range(first, last + 1):
            frame = frames.get(n)
            if frame is None:
                continue
            crop = shot.crop_at(n / spec.FPS - shot.start / spec.FPS)
            share = shown_share(map_rect(h.rect, crop, frame), visible_area(frame))
            if share < worst:
                worst, at = share, n / spec.FPS
        out.append({"kind": "highlight", "where": h.where, "scene": shot.key, "shown": round(worst, 3),
                    "at": round(at, 3)})
    for run in plan.runs:
        base = run.start / spec.FPS
        for z in run.zooms:
            if z.scale <= 1:
                continue  # skipped (Z9): the window holds still
            shot = _shot_at(plan, run, run.start + round(z.at * spec.FPS))
            worst, at = 1.0, base + z.landed
            for n in range(run.start + round(z.landed * spec.FPS), run.start + round(z.out_start * spec.FPS)):
                frame = frames.get(n)
                if frame is None:
                    continue
                k = frame.w / spec.WINDOW_REST.w  # z.focus is frame px with the window at rest
                point = Rect(frame.x + (z.focus[0] - spec.WINDOW_REST.x) * k,
                             frame.y + (z.focus[1] - spec.WINDOW_REST.y) * k, 0, 0)
                share = shown_share(point, visible_area(frame))
                if share < worst:
                    worst, at = share, n / spec.FPS
            out.append({"kind": "zoom", "where": f"sequence[{shot.index}] zoom at {base + z.at:.2f}s",
                        "scene": shot.key, "shown": round(worst, 3), "at": round(at, 3)})
    return out


def misses(entries: list[dict]) -> list[dict]:
    return [e for e in entries if e["shown"] < SHOWN_MIN]


def message(entry: dict) -> str:
    scene = entry.get("scene", "?")
    if entry["kind"] == "highlight":
        return (f"{entry['where']} (scene {scene}): only {entry['shown']:.0%} of the element it marks is on "
                f"screen at {entry['at']:.2f}s; it sits outside the crop or a zoom pushes it off the frame. Widen "
                "`crop` to include it, or move the zoom `focus` onto it (V1)")
    return (f"{entry['where']} (scene {scene}): the zoom target is off screen at {entry['at']:.2f}s. Point "
            "`focus` at UI inside the scene's crop (V2)")
