#!/usr/bin/env python3
"""Writes a take's click times as seconds from its first frame (encode-take.sh runs it).

Usage: take-clicks.py <frames-dir> <out.clicks.json>
Reads <frames-dir>/ts.txt (frame capture times, epoch s) and clicks.jsonl ({"t": epoch s} per line,
written by the frame receiver's /click). build-keynote.py maps these onto the cut and narrate.py plays
a click sound at each one."""
import json
import math
import sys
from pathlib import Path


def main() -> None:
    frames_dir, out = Path(sys.argv[1]), Path(sys.argv[2])
    stamps = [float(line) for line in (frames_dir / "ts.txt").read_text().split() if line.strip()]
    if not stamps:
        sys.exit("take-clicks: ts.txt has no frame times")
    first, last = min(stamps), max(stamps)
    clicks = []
    for n, line in enumerate((frames_dir / "clicks.jsonl").read_text().splitlines()):
        if not line.strip():
            continue
        try:
            t = float(json.loads(line)["t"])
        except (ValueError, KeyError, TypeError) as error:
            sys.exit(f"take-clicks: clicks.jsonl line {n + 1} is not {{\"t\": seconds}}: {error}")
        if math.isfinite(t) and first <= t <= last + 1:
            clicks.append(round(t - first, 3))
    out.write_text(json.dumps(sorted(clicks)) + "\n")
    print(f"{out} ({len(clicks)} clicks)")


if __name__ == "__main__":
    main()
