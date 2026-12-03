#!/usr/bin/env python3
"""The final check: every finished video in a demo, checked and laid out for a look before anything is
called done. Prints one block per video and a summary; exit 0 only when no video FAILs.

Usage: final-check.py DEMO_DIR [--video FILE.mp4 ...] [--json OUT.json]
  DEMO_DIR   the demo folder (the one holding demo.json)
  --video    also check this file (inside the demo folder); repeatable

Which videos: every .mp4 under recordings/exports/ (not the build's hidden work folders or the
checklist folder), final/ (links followed, but only to files inside the demo folder), the social
versions in recordings/editor-handoff/**/social/, and launch ads in motion/out/.

Per video:
- a keynote cut (<slug>-keynote-cut.mp4 or -narrated.mp4 with its plan.json): check-cut.py, the
  whole quality bar (W11 not zoomed in, W12 no padding, V1/V2 every highlighted element and zoom
  target on screen, ...), frames saved to recordings/exports/checklist/<video>/.
- any other video: video-gate.py (blank picture, frozen stretches, duration, audio).
- every video, V3: frame edges that slice through text, sampled about every 2 s. A social crop
  or a full-bleed take that cuts UI text off at the edge of the picture gets a WARN with the time,
  and the frame is saved.
- every video: a contact sheet, recordings/exports/checklist/<video>-sheet.png (about 30 tiles
  over the whole video). Read every sheet: the checkers measure, the sheet shows what a viewer sees.

Heavy: decodes every video once or twice. Run it on its own, never next to a build or render.
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import demolib as lib  # noqa: E402
from keynote import crop_edges  # noqa: E402
from keynote.spec import Rect  # noqa: E402

TOOL = "final-check"
SKIP_DIRS = {"checklist"}           # our own output; hidden folders (.keynote) are skipped too
EDGE_EVERY = 2.0                    # V3: seconds between sampled frames
EDGE_MAX_SAMPLES = 60
SHEET_TILES = 30


def deliverables(demo: Path) -> list[Path]:
    """Every finished video of the demo, resolved, inside the demo folder, each once."""
    found: list[Path] = []
    exports = demo / "recordings" / "exports"
    if exports.is_dir():
        for path in sorted(exports.rglob("*.mp4")):
            parts = path.relative_to(exports).parts[:-1]
            if any(p.startswith(".") or p in SKIP_DIRS for p in parts):
                continue
            found.append(path)
    for pattern in ("final/*.mp4", "recordings/editor-handoff/**/social/*.mp4", "motion/out/*.mp4"):
        found.extend(sorted(demo.glob(pattern)))
    out, seen = [], set()
    for path in found:
        real = path.resolve()
        if real in seen or not real.is_file():
            continue
        try:
            lib.ensure_inside(demo, real, str(path))
        except lib.UnsafePath as error:
            print(f"SKIP  {path}: {error}", flush=True)
            continue
        seen.add(real)
        out.append(real)
    return out


def plan_for(video: Path) -> Path | None:
    """The build's plan.json for a keynote cut (silent or narrated), else None."""
    stem = video.stem.removesuffix("-narrated")
    if not stem.endswith("-keynote-cut"):
        return None
    plan = video.with_name(stem + ".plan.json")
    return plan if plan.is_file() else None


def run_checker(cmd: list[str], json_out: Path) -> tuple[int, list[dict], str]:
    json_out.unlink(missing_ok=True)  # never read an earlier run's results
    result = subprocess.run(cmd, capture_output=True, text=True)
    try:
        rows = json.loads(json_out.read_text())
    except (OSError, ValueError):
        rows = []
    return result.returncode, rows, (result.stdout + result.stderr).strip()


def probe(video: Path) -> tuple[float, int, int]:
    out = subprocess.run(lib.ffmpeg_cmd(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                         "stream=width,height:format=duration", "-of", "json", video]),
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    stream = data["streams"][0]
    return float(data["format"]["duration"]), int(stream["width"]), int(stream["height"])


def edge_rows(video: Path, seconds: float, size: tuple[int, int], frames_dir: Path, grab=crop_edges.grab_gray) -> list[dict]:
    """V3: text cut off at an edge of the picture. The scan reads a strip 3 px inside each edge."""
    w, h = size
    inside = Rect(2, 2, w - 4, h - 4)
    n = max(2, min(EDGE_MAX_SAMPLES, math.ceil(seconds / EDGE_EVERY)))
    times = [min(seconds - 0.05, (i + 0.5) * seconds / n) for i in range(n)]
    hits: dict[str, tuple[float, int]] = {}
    for t in times:
        try:
            frame = grab(video, t, size)
        except (OSError, ValueError, subprocess.CalledProcessError):
            continue
        for edge, count in crop_edges.cut_edges(frame, inside).items():
            if edge not in hits:
                hits[edge] = (t, count)
    rows = []
    for edge, (t, count) in sorted(hits.items(), key=lambda kv: kv[1][0]):
        still = frames_dir / f"edge-{edge}-{t:06.2f}s.png"
        subprocess.run(lib.ffmpeg_cmd(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", video, "-frames:v", "1",
                                       still]), check=False)
        rows.append({"status": "WARN", "item": "V3",
                     "text": f"text runs off the {edge} edge of the picture at {t:.2f}s ({count} ink changes along "
                             f"it); open {still.name}. If UI is cut off, re-frame that part (crop, focus or "
                             "social fit) so it shows whole"})
    if not rows:
        rows.append({"status": "PASS", "item": "V3", "text": f"no text cut off at the picture's edges in {len(times)} "
                                                             "sampled frames"})
    return rows


def contact_sheet(video: Path, seconds: float, out: Path) -> bool:
    every = max(0.5, seconds / SHEET_TILES)
    result = subprocess.run(["bash", str(HERE / "sheet.sh"), str(video), str(out), f"{every:.2f}", "6"],
                            capture_output=True, text=True)
    return result.returncode == 0 and out.is_file()


def check_video(video: Path, demo: Path, checklist: Path) -> dict:
    name = video.stem
    frames_dir = checklist / name
    frames_dir.mkdir(parents=True, exist_ok=True)
    json_out = checklist / f"{name}.checks.json"
    plan = plan_for(video)
    if plan:
        cmd = [sys.executable, "-I", str(HERE / "check-cut.py"), str(video), "--plan", str(plan),
               "--frames", str(frames_dir), "--json", str(json_out)]
        checker = "check-cut.py"
    else:
        cmd = [sys.executable, "-I", str(HERE / "video-gate.py"), str(video), "--json", str(json_out)]
        checker = "video-gate.py"
    code, rows, log = run_checker(cmd, json_out)
    if not rows:
        rows = [{"status": "FAIL", "item": checker, "text": f"{checker} did not finish (exit {code}): {log[-400:]}"}]
    try:
        seconds, w, h = probe(video)
        if not plan:  # a keynote cut's window never touches the edge at rest; check-cut covers it
            rows += edge_rows(video, seconds, (w, h), frames_dir)
        sheet = checklist / f"{name}-sheet.png"
        if contact_sheet(video, seconds, sheet):
            rows.append({"status": "LOOK", "item": "sheet", "text": f"read {sheet.relative_to(demo)}: every part of "
                                                                    "the UI the story needs is visible and readable"})
        else:
            rows.append({"status": "FAIL", "item": "sheet", "text": "could not make the contact sheet"})
    except (subprocess.CalledProcessError, ValueError, KeyError, IndexError) as error:
        rows.append({"status": "FAIL", "item": "probe", "text": f"could not read the video: {error}"})
    return {"video": str(video.relative_to(demo)), "checker": checker, "frames": str(frames_dir.relative_to(demo)),
            "rows": rows}


def main() -> int:
    parser = argparse.ArgumentParser(prog="final-check.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("demo")
    parser.add_argument("--video", action="append", default=[], help="also check this file (inside the demo)")
    parser.add_argument("--json", help="write the results as JSON here")
    args = parser.parse_args()
    demo = Path(args.demo).resolve()
    if not (demo / "demo.json").is_file() and not (demo / "recordings").is_dir():
        sys.exit(f"{TOOL}: {demo} is not a demo folder (no demo.json or recordings/)")
    videos = deliverables(demo)
    for extra in args.video:
        try:
            real = lib.ensure_inside(demo, Path(extra), "--video")
        except lib.UnsafePath as error:
            sys.exit(f"{TOOL}: {error}")
        if real not in videos:
            videos.append(real)
    if not videos:
        print(f"FAIL  {TOOL}: no finished video found in {demo} (recordings/exports, final, editor-handoff social, "
              "motion/out). Render the cuts first.")
        return 1
    checklist = demo / "recordings" / "exports" / "checklist"
    lib.ensure_inside(demo, checklist, "checklist")
    checklist.mkdir(parents=True, exist_ok=True)
    results = []
    for video in videos:
        print(f"\n== {video.relative_to(demo)}", flush=True)
        result = check_video(video, demo, checklist)
        for row in result["rows"]:
            print(f"{row['status']:<5} {row['item']:<6} {row['text']}", flush=True)
        results.append(result)
    print("\nSummary")
    failed = 0
    for result in results:
        counts = {s: sum(1 for r in result["rows"] if r["status"] == s) for s in ("PASS", "FAIL", "WARN", "LOOK")}
        failed += counts["FAIL"]
        print(f"  {'FAIL' if counts['FAIL'] else 'ok  '}  {result['video']}: {counts['PASS']} pass, {counts['FAIL']} fail, "
              f"{counts['WARN']} warning(s), {counts['LOOK']} to look at ({result['checker']})")
    summary = checklist / "final-check.json"
    summary.write_text(json.dumps(results, indent=2) + "\n")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2) + "\n")
    print(f"\n{len(results)} video(s), {failed} fail. Results: {summary.relative_to(demo)}. Not done until 0 fail and "
          "every sheet and LOOK frame has been read.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
