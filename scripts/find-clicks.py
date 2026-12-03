#!/usr/bin/env python3
"""Click times for a take demo-studio did not record (a screen recording the user handed over).

Recorded takes log their clicks (take-clicks.py). A supplied take has none, so narrate.py plays no
click sound. This finds the moments the screen changes sharply (a page opens, a menu drops, a
checkbox ticks): the likely clicks. The agent checks each on the frames, then writes the ones that
are real clicks, in take seconds, to <take>.clicks.json. build-keynote.py maps them onto the cut and
narrate.py plays a soft click at each.

Usage:
  find-clicks.py <take.mp4> [--from S] [--to S] [--region x,y,w,h] [--min-change 0.01]
      prints candidates: take second, share of the picture that changed
  find-clicks.py <take.mp4> --write 3.6,5.7,8.45
      writes <take>.clicks.json (sorted, inside the take); replaces an existing one

A UI change lands a frame or two after the press, so the candidate time is the change minus 0.05 s.
--region (take px) limits the search to part of the picture, for small changes such as a checkbox.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

FPS = 20
SIZE = (320, 192)
PIXEL_STEP = 30         # a grey level change above this counts as a changed pixel
MERGE = 0.3             # changes closer than this are one event
PRESS_LEAD = 0.05       # the press comes this long before the change shows


def probe_seconds(take: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(take)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        sys.exit(f"find-clicks: cannot read the length of {take} (ffprobe: {out.stderr.strip()[:200]})")


def frames(take: Path, start: float, end: float, region: str | None) -> list[bytes]:
    crop = ""
    if region:
        x, y, w, h = (int(float(v)) for v in region.split(","))
        crop = f"crop={w}:{h}:{x}:{y},"
    w, h = SIZE
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(take),
                          "-vf", f"{crop}fps={FPS},scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                         capture_output=True)
    if out.returncode:
        sys.exit(f"find-clicks: ffmpeg could not read {take}: {out.stderr.decode(errors='replace')[-300:]}")
    n = w * h
    return [out.stdout[i:i + n] for i in range(0, len(out.stdout) - n + 1, n)]


def changes(images: list[bytes], start: float) -> list[tuple[float, float]]:
    """(take second, share of pixels changed) between each frame and the one before."""
    total = SIZE[0] * SIZE[1]
    return [(start + i / FPS, sum(1 for a, b in zip(images[i - 1], images[i]) if abs(a - b) > PIXEL_STEP) / total)
            for i in range(1, len(images))]


def candidates(diffs: list[tuple[float, float]], min_change: float) -> list[tuple[float, float]]:
    """One (press second, peak share) per burst of change at or above min_change."""
    events: list[tuple[float, float, float]] = []  # first second, last second, peak share
    for t, share in diffs:
        if share < min_change:
            continue
        if events and t - events[-1][1] <= MERGE:
            first, _, peak = events[-1]
            events[-1] = (first, t, max(peak, share))
        else:
            events.append((t, t, share))
    return [(round(max(0.0, first - PRESS_LEAD), 2), peak) for first, _, peak in events]


def write(take: Path, values: str) -> Path:
    length = probe_seconds(take)
    try:
        clicks = sorted(round(float(v), 3) for v in values.split(",") if v.strip())
    except ValueError:
        sys.exit(f"find-clicks: --write wants seconds separated by commas, got '{values}'")
    outside = [t for t in clicks if not 0 <= t <= length]
    if outside:
        sys.exit(f"find-clicks: {outside} fall outside the take (0 to {length:.2f}s)")
    target = take.with_suffix(".clicks.json")
    target.write_text(json.dumps(clicks) + "\n")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("take", type=Path)
    parser.add_argument("--from", dest="start", type=float, default=0.0)
    parser.add_argument("--to", dest="end", type=float)
    parser.add_argument("--region", help="x,y,w,h in take px")
    parser.add_argument("--min-change", type=float, default=0.01, help="share of the picture, default 0.01")
    parser.add_argument("--write", help="confirmed click seconds, comma separated")
    args = parser.parse_args(argv)
    if not args.take.is_file():
        sys.exit(f"find-clicks: no take at {args.take}")
    if args.write is not None:
        print(f"OUTPUT {write(args.take, args.write)}")
        return 0
    end = args.end if args.end is not None else probe_seconds(args.take)
    found = candidates(changes(frames(args.take, args.start, end, args.region), args.start), args.min_change)
    for t, share in found:
        print(f"{t:8.2f}s  {share * 100:5.1f}% changed")
    print(f"find-clicks: {len(found)} candidate(s). Check each on the frames (a click, not a scroll, typing "
          f"or a page loading by itself), then: find-clicks.py {args.take} --write <s>,<s>,...")
    return 0


if __name__ == "__main__":
    sys.exit(main())
