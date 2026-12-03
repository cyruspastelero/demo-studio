"""Motion blur while the window moves (Z8): camera and window zoom moves and the wide-first push into
a crop. An inside zoom leaves the window at rest, so it adds none.

For every frame of the cut we measure how far the window's corners (or the content under them during
a push) travel per frame, and turn that into a gaussian sigma. compose.py applies it as a few gblur
stages, each switched on only for the frames in its strength band, so still frames stay sharp."""
from __future__ import annotations

from . import spec
from .model import Plan
from .spec import Rect
from .window import WindowFrame

TIERS = (1.0, 2.0, 3.5, 5.0, 6.5, 8.0)  # sigmas actually drawn; each frame snaps to the nearest one
MIN_SIGMA = 0.6                          # below this a frame stays sharp


def _corners(f: WindowFrame) -> tuple[tuple[float, float], tuple[float, float]]:
    return (f.x, f.y), (f.x + f.w, f.y + f.h)


def _travel(a: tuple[float, float], b: tuple[float, float]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def window_speed(frames: list[WindowFrame], i: int) -> float:
    """Px per frame the window's corners move around frame i (central difference)."""
    lo, hi = frames[max(0, i - 1)], frames[min(len(frames) - 1, i + 1)]
    steps = min(len(frames) - 1, i + 1) - max(0, i - 1)
    if steps <= 0:
        return 0.0
    return max(_travel(p, q) for p, q in zip(_corners(lo), _corners(hi))) / steps


def push_speed(before: Rect, after: Rect, steps: int) -> float:
    """Px per frame (in rest-window px) the content under the window corners moves during a push."""
    def at(rect: Rect, point: tuple[float, float]) -> tuple[float, float]:
        k = spec.WINDOW_REST.w / rect.w
        return ((point[0] - rect.x) * k, (point[1] - rect.y) * k)

    corners = ((before.x, before.y), (before.right, before.bottom))
    return max(_travel(at(before, c), at(after, c)) for c in corners) / steps


def sigmas(plan: Plan, windows: dict[int, list[WindowFrame]]) -> list[float]:
    """Gaussian sigma per cut frame, 0 where nothing moves."""
    speed = [0.0] * plan.total_frames
    for n, run in enumerate(plan.runs):
        frames = windows[n]
        rise = round(spec.ENTRY_SECONDS * spec.FPS) + 1  # the rise-in (W6) stays crisp: only zooms blur
        for i in range(rise, len(frames)):
            if run.start + i < len(speed):
                speed[run.start + i] = window_speed(frames, i)
        for shot_index in run.shots:
            shot = plan.shots[shot_index]
            if shot.wide is None:
                continue
            for i in range(min(shot.frames, round(shot.settled * spec.FPS) + 2)):  # the push only
                f = shot.start + i
                if not 0 <= f < len(speed) or not 0 <= f - run.start < len(frames):
                    continue
                before, after = shot.crop_at((i - 1) / spec.FPS), shot.crop_at((i + 1) / spec.FPS)
                k = frames[f - run.start].w / spec.WINDOW_REST.w
                speed[f] = max(speed[f], push_speed(before, after, 2) * k)
    return [min(spec.ZOOM_BLUR_MAX, s * spec.ZOOM_BLUR_PER_PX) for s in speed]


def _spans(frames: list[int]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for f in frames:
        if out and f == out[-1][1] + 1:
            out[-1] = (out[-1][0], f)
        else:
            out.append((f, f))
    return out


def stages(values: list[float]) -> str:
    """ffmpeg gblur stages (",gblur=...") for these per-frame sigmas; empty when nothing blurs."""
    if not spec.ZOOM_BLUR:
        return ""
    bands: dict[float, list[int]] = {}
    for f, s in enumerate(values):
        if s >= MIN_SIGMA:
            tier = min(TIERS, key=lambda t: abs(t - s))
            bands.setdefault(tier, []).append(f)
    out = ""
    for tier in sorted(bands):
        enable = "+".join(f"between(n,{a},{b})" for a, b in _spans(bands[tier]))
        out += f",gblur=sigma={tier:g}:steps=2:enable='{enable}'"
    return out
