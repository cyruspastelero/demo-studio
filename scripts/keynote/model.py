"""demo.json -> a frozen Plan: items on a frame-exact timeline, window runs, shots with their crop,
zooms, highlights and callouts. Pure apart from the probe callback; build-keynote.py does the I/O.

Old demo.json files still work: `zoom: [factor, cx, cy, start, seconds]` becomes one zoom target,
`caption` becomes a statement callout, and a scene without `crop` shows the full width.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Union

from . import spec
from .easing import cubic_bezier, progress
from .spec import Rect


class PlanError(ValueError):
    """A demo.json problem: names the field and says what to do."""


@dataclass(frozen=True)
class Zoom:
    """On a Run: `at` in run seconds, `focus` in frame px at rest. On a Shot (Shot.zooms, the inside
    style): `at` in shot seconds, `focus` in px of that shot's take."""
    at: float                      # seconds when the zoom-in starts
    scale: float
    focus: tuple[float, float]
    hold: float
    keep: Rect | None = None       # inside style: take px the zoomed view must still show (its boxes)

    @property
    def landed(self) -> float:
        return self.at + spec.ZOOM_MOVE_SECONDS

    @property
    def out_start(self) -> float:
        return self.landed + self.hold

    @property
    def end(self) -> float:
        return self.out_start + spec.ZOOM_MOVE_SECONDS


def zoom_ease(x: float) -> float:
    """Z4: ease-out quint by default; a look template may give its own cubic-bezier."""
    return cubic_bezier(*spec.ZOOM_EASE)(x)


def zoom_progress(zoom: Zoom, t: float) -> float:
    """0 at rest, 1 at full zoom; eases in, holds, eases out (Z4, Z5)."""
    if t < zoom.at or t >= zoom.end:
        return 0.0
    if t < zoom.landed:
        return zoom_ease(progress(t, zoom.at, spec.ZOOM_MOVE_SECONDS))
    if t < zoom.out_start:
        return 1.0
    return 1.0 - zoom_ease(progress(t, zoom.out_start, spec.ZOOM_MOVE_SECONDS))


def blend(a: Rect, b: Rect, p: float) -> Rect:
    """The rect p of the way from a to b."""
    return Rect(*(u + (v - u) * p for u, v in zip(a, b)))


@dataclass(frozen=True)
class Highlight:
    start: float                   # cut seconds
    end: float                     # cut seconds when the fade-out starts
    rect: Rect                     # source px
    shot: int                      # index into Plan.shots (whose crop maps the rect)
    where: str = ""                # demo.json path, e.g. sequence[3].highlights[0], for messages


@dataclass(frozen=True)
class Callout:
    start: float                   # cut seconds
    end: float                     # cut seconds when the exit starts
    kind: str                      # person | statement
    text: str
    role: str = ""
    avatar: str = ""               # image id in the render job, "" for none
    pos: tuple[float, float] | None = None  # pill centre as frame fractions, None for the bar's spot
    font: str | None = None        # a font id (scripts/fonts.mjs) chosen in the editor, None for brand.font


@dataclass(frozen=True)
class Shot:
    index: int                     # position in demo.json sequence
    key: str
    source: Path
    trim_in: float
    trim_out: float
    speed: float
    start: int                     # first frame in the cut
    frames: int
    crop: Rect                     # source px, aspect 1.95
    source_size: tuple[int, int]
    wide: Rect | None = None       # W9: the whole page it opens on, None when it opens on its crop
    push_at: float = 0.0           # W9: shot seconds when the push from `wide` into `crop` starts
    continues: bool = False        # W9: `"wide": false` right after another scene in the same window
    zooms: tuple[Zoom, ...] = ()   # Z1 inside: the run's zooms that play over this shot, on its clock

    @property
    def plan_scale(self) -> float:
        """Take px per demo.json px (those are px of a 1920-wide take, spec.PLAN_WIDTH)."""
        return self.source_size[0] / spec.PLAN_WIDTH

    def from_plan(self, values) -> tuple[float, ...]:
        """demo.json px (a point or a rect) -> px of this shot's take."""
        return tuple(float(v) * self.plan_scale for v in values)

    @property
    def scale(self) -> float:
        """Window px per source px at rest, once the shot is on its crop."""
        return spec.WINDOW_REST.w / self.crop.w

    @property
    def settled(self) -> float:
        """Shot seconds from which the window shows `crop`."""
        return self.push_at + spec.WIDE_MOVE_SECONDS if self.wide else 0.0

    @property
    def inside_zooms(self) -> tuple[Zoom, ...]:
        """The zooms that move the content inside the window: none in the camera and window styles
        (there the window itself moves), and never one the build skipped (Z9)."""
        if spec.ZOOM_STYLE != "inside":
            return ()
        return tuple(z for z in self.zooms if z.scale > 1)

    @property
    def animated(self) -> bool:
        """The source rect changes during the shot, so compose.py draws it frame by frame."""
        return self.wide is not None or bool(self.inside_zooms)

    def zoom_rect(self, zoom: Zoom) -> Rect:
        """Inside style (Z2, Z3): the source rect the window shows at full zoom. The crop's size over
        the scale, centred on the focus, moved to stay inside the crop. With `keep` (the boxes drawn
        during the zoom) the view widens and shifts as far as needed to show all of it, so a zoom
        never cuts through the thing it points at."""
        w, h = self.crop.w / zoom.scale, self.crop.h / zoom.scale
        keep = zoom.keep
        if keep is not None:
            grow = min(max(1.0, keep.w / w, keep.h / h), zoom.scale)
            w, h = w * grow, h * grow
        x, y = zoom.focus[0] - w / 2, zoom.focus[1] - h / 2
        if keep is not None:
            x = min(max(x, keep.right - w), keep.x)
            y = min(max(y, keep.bottom - h), keep.y)
        x = min(max(x, self.crop.x), self.crop.right - w)
        y = min(max(y, self.crop.y), self.crop.bottom - h)
        return Rect(x, y, w, h)

    def crop_at(self, t: float) -> Rect:
        """The source rect the window shows t seconds into the shot: the whole page eased into the
        crop over WIDE_MOVE_SECONDS (W9), then, in the inside style, eased toward each zoom's
        zoom_rect and back (Z1). compose.py and the highlight boxes both use this."""
        rect = self.crop
        if self.wide is not None:
            rect = blend(self.wide, self.crop, zoom_ease(progress(t, self.push_at, spec.WIDE_MOVE_SECONDS)))
        for zoom in self.inside_zooms:
            p = zoom_progress(zoom, t)
            if p > 0:
                return blend(rect, self.zoom_rect(zoom), p)
        return rect


@dataclass(frozen=True)
class Card:
    index: int
    key: str
    kind: str                      # hero | section | end
    title: str
    subtitle: str
    accent: str
    subtitle_accent: str
    logo: bool
    start: int
    frames: int                    # on screen, without the outro
    outro_frames: int              # end card only
    voiceover: str


@dataclass(frozen=True)
class Run:
    """Consecutive scenes: one window that rises in once and stays put while clips cut inside it."""
    shots: tuple[int, ...]         # indexes into Plan.shots
    start: int
    frames: int
    zooms: tuple[Zoom, ...]        # times relative to the run start
    fade_out: bool                 # a card follows (W8)

    @property
    def end(self) -> int:
        return self.start + self.frames


@dataclass(frozen=True)
class Plan:
    items: tuple[Union[Shot, Card], ...]
    shots: tuple[Shot, ...]
    cards: tuple[Card, ...]
    runs: tuple[Run, ...]
    callouts: tuple[Callout, ...]
    highlights: tuple[Highlight, ...]
    total_frames: int
    outro_frames: int
    warnings: tuple[str, ...] = field(default=())
    word_cues: tuple[dict, ...] = field(default=())  # resolved `at` words, for plan.json

    @property
    def seconds(self) -> float:
        return self.total_frames / spec.FPS


def frames_for(seconds: float) -> int:
    return max(1, round(seconds * spec.FPS))


def item_key(item: dict) -> str:
    return f"card-{item['card']}" if "card" in item else item["scene"]


def fit_crop(crop: Rect, size: tuple[int, int]) -> Rect:
    """Grows the crop to the window's aspect (spec.WINDOW_ASPECT) around its centre and keeps it inside the source."""
    sw, sh = size
    w, h = crop.w, crop.h
    if w / h > spec.WINDOW_ASPECT:
        h = w / spec.WINDOW_ASPECT
    else:
        w = h * spec.WINDOW_ASPECT
    if w > sw:
        w, h = sw, sw / spec.WINDOW_ASPECT
    if h > sh:
        w, h = sh * spec.WINDOW_ASPECT, sh
    cx, cy = crop.center
    x = min(max(cx - w / 2, 0), sw - w)
    y = min(max(cy - h / 2, 0), sh - h)
    return Rect(round(x, 2), round(y, 2), round(w, 2), round(h, 2))


def wide_rect(size: tuple[int, int]) -> Rect:
    """The whole page as recorded, in the window's shape: full width, top aligned (W9)."""
    whole = fit_crop(Rect(0, 0, size[0], size[1]), size)
    return Rect(whole.x, 0.0, whole.w, whole.h)


def is_tight(crop: Rect, size: tuple[int, int]) -> bool:
    """A crop that leaves out enough of the page that a viewer needs to see the page first (W9)."""
    return crop.w < spec.WIDE_TIGHT * wide_rect(size).w


def rest_ui_scale(shot: Shot) -> float:
    """How big the UI is in the window at rest, as a multiple of its CSS size (Z9). A tight crop
    already shows the UI large, so a zoom on top of it adds little and only looks odd."""
    return shot.scale * shot.source_size[0] / spec.CSS_WIDTH


def source_to_rest(point: tuple[float, float], shot: Shot) -> tuple[float, float]:
    """A source px point -> frame px with the window at rest."""
    k = shot.scale
    return (spec.WINDOW_REST.x + (point[0] - shot.crop.x) * k, spec.WINDOW_REST.y + (point[1] - shot.crop.y) * k)


def rest_to_source(point: tuple[float, float], shot: Shot) -> tuple[float, float]:
    """A frame px point with the window at rest -> px of the shot's take (source_to_rest backwards)."""
    k = shot.scale
    return (shot.crop.x + (point[0] - spec.WINDOW_REST.x) / k, shot.crop.y + (point[1] - spec.WINDOW_REST.y) / k)


def card_kind(item: dict, is_last: bool) -> str:
    """kind wins; else the last item of a sequence is the end card, a card with a subtitle is a hero."""
    if item.get("kind"):
        return item["kind"]
    if is_last:
        return "end"
    return "hero" if item.get("subtitle") else "section"


def confine_take(source: Path, raw_dir: Path, where: str) -> Path:
    """A raw take must be a regular file that resolves (symlinks and a symlinked recordings/ or raw/
    included) inside the demo folder, <demo>/recordings/raw/../.. . A shared demo folder must not
    pull a file from elsewhere on disk into the cut."""
    demo = Path(raw_dir).parent.parent.resolve()
    real = Path(source).resolve()
    if not real.is_relative_to(demo) or not real.is_file():
        raise PlanError(f"{where}: raw take {source} resolves to {real}, outside the demo folder {demo} "
                        "(or is not a regular file); copy the take into recordings/raw/ instead of linking it")
    return real


def _shot_from(item: dict, index: int, start: int, raw_dir: Path,
               probe: Callable[[Path], tuple[float, tuple[int, int]]], warn: list[str]) -> Shot:
    where = f"sequence[{index}] (scene {item['scene']})"
    source = raw_dir / f"{item['stem']}-t{item.get('take', 1)}.mp4"
    if not source.exists():
        raise PlanError(f"{where}: raw take {source} is missing. Record or encode it first "
                        f"(skill demo-record), or fix `stem`/`take`.")
    confine_take(source, raw_dir, where)
    length, size = probe(source)
    trim_in, trim_out = (item.get("trim") or [None, None])
    trim_in = float(trim_in or 0)
    trim_out = float(length if trim_out is None else trim_out)
    if not 0 <= trim_in < trim_out <= length + 0.05:
        raise PlanError(f"{where}.trim: [{trim_in}, {trim_out}] is outside the take (0 to {length:.2f}s)")
    speed = float(item.get("speed", 1))
    frames = frames_for((trim_out - trim_in) / speed)
    if "crop" in item:
        k = size[0] / spec.PLAN_WIDTH  # demo.json px -> take px (a 2880 wide take: 1.5)
        x, y, w, h = (float(v) * k for v in item["crop"])
        if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > size[0] + 0.5 or y + h > size[1] + 0.5:
            raise PlanError(f"{where}.crop: {item['crop']} must sit inside the take ([x, y, w, h] in px of a "
                            f"{spec.PLAN_WIDTH:g}x{size[1] / k:g} take, as scoutRects measures; this take is "
                            f"{size[0]}x{size[1]} and is mapped onto those units)")
        crop = fit_crop(Rect(x, y, w, h), size)
        if abs(crop.w - w) / w > 0.02 or abs(crop.h - h) / h > 0.02:
            warn.append(f"{where}.crop: widened to {[round(v / k, 1) for v in crop]} to match the window's {spec.WINDOW_ASPECT:.2f}:1 shape")
    else:
        crop = fit_crop(Rect(0, 0, size[0], size[0] / spec.WINDOW_ASPECT), size)
        warn.append(f"{where}: no `crop`, so the window shows the full width; app text may read under "
                    f"{spec.MIN_CAP_HEIGHT} px. Add crop: [x, y, w, h] around the UI that matters (W2)")
    ui = spec.WINDOW_REST.w / crop.w * size[0] / spec.CSS_WIDTH
    if ui > spec.READ_UI_MAX + 0.005:
        shown = crop.w * spec.CSS_WIDTH / size[0]
        need = spec.WINDOW_REST.w * spec.PLAN_WIDTH / spec.CSS_WIDTH / spec.READ_UI_MAX
        warn.append(f"{where}.crop: too zoomed in: the window shows only {shown:.0f} of the page's "
                    f"{spec.CSS_WIDTH} CSS px, so the UI sits at {ui:.2f}x its size at rest (bar: at most "
                    f"{spec.READ_UI_MAX:g}x). Widen the crop to at least {need:.0f} px wide (W11)")
    seconds = frames / spec.FPS
    if seconds > spec.SHOT_MAX and not item.get("zooms") and not item.get("zoom"):
        warn.append(f"{where}: {seconds:.1f}s in one uninterrupted shot (bar P2: {spec.SHOT_MAX:g} s at most); split it "
                    "or add a zoom")
    return Shot(index, item["scene"], source, trim_in, trim_out, speed, start, frames, crop, size)


def _card_from(item: dict, index: int, start: int, is_last: bool, warn: list[str],
               supplied_outro: bool = False) -> Card:
    """supplied_outro: the demo brings its own outro clip (demo.json `outro_clip`), so the engine adds
    no sweep, no lockup and no logo of its own: the logo is seen only as its owner made it."""
    kind = card_kind(item, is_last)
    seconds = float(item.get("duration", spec.CARD_SECONDS[kind]))
    outro = float(item.get("outro", spec.OUTRO_SECONDS)) if kind == "end" and not supplied_outro else 0.0
    where = f"sequence[{index}] (card {item['card']})"
    if supplied_outro and (item.get("outro") or item.get("logo")):
        warn.append(f"{where}: `outro` and `logo` are ignored because the demo has its own `outro_clip`; "
                    "the clip is the only ending and the only place its logo shows")
    for name, text, accent in (("accent", item["title"], item.get("accent", "")),
                               ("subtitle_accent", item.get("subtitle", ""), item.get("subtitle_accent", ""))):
        if accent and accent_index(text, accent) < 0:
            raise PlanError(f"{where}.{name}: {accent!r} is not a word of {text!r}; use one word of it exactly")
    if not item.get("accent") and spec.ACCENT_WORD:
        warn.append(f"{where}: no `accent` word; the bar wants exactly one key word in the accent colour (T9)")
    return Card(index, item_key(item), kind, item["title"], item.get("subtitle", ""), item.get("accent", ""),
                item.get("subtitle_accent", ""), bool(item.get("logo", kind == "end")) and not supplied_outro, start,
                frames_for(seconds), frames_for(outro) if outro > 0 else 0, item.get("voiceover", ""))


def accent_index(text: str, accent: str) -> int:
    """Index of the accent word among text.split(), ignoring case and edge punctuation; -1 if absent."""
    wanted = accent.strip().strip(".,!?;:").lower()
    for i, word in enumerate(text.split()):
        if word.strip(".,!?;:\"'").lower() == wanted:
            return i
    return -1
