"""Where the app's content sits in a take frame, against a plain page background (check-cut.py W12).

A page around a small app is one flat colour. The background is the most common grey level inside the
crop; a column or row holds content when a few of its sampled pixels differ from it. The union over
a scene's sample frames is the box the crop should hug. Stdlib only."""
from __future__ import annotations

from collections import Counter

from .crop_edges import Gray
from .spec import Rect

TOLERANCE = 10   # grey levels from the background that count as content
STEP = 3         # sample every STEP px along a row or column
MIN_HITS = 3     # sampled pixels that must differ for a row or column to hold content


def content_box(frame: Gray, crop: Rect) -> Rect | None:
    """The bounding box of everything that is not page background inside the crop, in take px."""
    x0, y0 = max(0, round(crop.x)), max(0, round(crop.y))
    x1, y1 = min(frame.w, round(crop.right)), min(frame.h, round(crop.bottom))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    counts = Counter(frame.data[y * frame.w + x] for y in range(y0, y1, 7) for x in range(x0, x1, 7))
    bg = counts.most_common(1)[0][0]
    off = lambda values: sum(1 for v in values[::STEP] if abs(v - bg) > TOLERANCE) >= MIN_HITS  # noqa: E731
    cols = [x for x in range(x0, x1, 2) if off(frame.column(x, y0, y1))]
    rows = [y for y in range(y0, y1, 2) if off(frame.row(y, x0, x1))]
    if not cols or not rows:
        return None
    return Rect(cols[0], rows[0], cols[-1] + 2 - cols[0], rows[-1] + 2 - rows[0])


def union(boxes: list[Rect]) -> Rect | None:
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    x, y = min(b.x for b in boxes), min(b.y for b in boxes)
    return Rect(x, y, max(b.right for b in boxes) - x, max(b.bottom for b in boxes) - y)


def blank_share(content: Rect, crop: Rect) -> float:
    """Share of the crop that is empty page."""
    w = max(0.0, min(content.right, crop.right) - max(content.x, crop.x))
    h = max(0.0, min(content.bottom, crop.bottom) - max(content.y, crop.y))
    return 1 - w * h / (crop.w * crop.h)


def hug(content: Rect, size: tuple[int, int], aspect: float, min_w: float, margin: float = 0.04) -> Rect:
    """The crop that hugs the content with `margin` on each side, in the window's shape, at least
    min_w wide (so the UI stays under the W11 cap), centred on the content and inside the take."""
    w = max(content.w * (1 + 2 * margin), content.h * (1 + 2 * margin) * aspect, min_w)
    w = min(w, size[0], size[1] * aspect)
    h = w / aspect
    cx, cy = content.center
    return Rect(min(max(cx - w / 2, 0), size[0] - w), min(max(cy - h / 2, 0), size[1] - h), w, h)
