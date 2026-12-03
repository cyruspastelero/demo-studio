#!/usr/bin/env python3
"""Runs the docs/quality-bar.md review checklist on a finished cut and prints one line per item:
PASS, FAIL (with the measured value and the bar), or LOOK (needs your eyes: open the frame named).

Usage: check-cut.py CUT.mp4 [--plan PLAN.json] [--frames DIR] [--json OUT.json]
  CUT.mp4    the narrated cut (…-keynote-cut-narrated.mp4) or the silent one
  --plan     build-keynote.py's sidecar; found next to the cut by default (<slug>-keynote-cut.plan.json)
  --frames   also save the checklist's sample frames there as PNGs, to Read one by one
The bar's numbers come from the look the cut was built with (plan.json `look`): the house look, or
a look template's measured values, so a copied look passes its own checklist. Window, pill, shadow,
entrance, title-ink and zoom checks read that look's rect, pill band, shadow, entry time, ink and
field colours and zoom margin, so they hold on light and dark looks alike. W10 reads each scene's raw
take and warns when a crop edge slices through text.
Exit code 0 when nothing FAILs. Needs ffmpeg and ffprobe. Heavy-ish: decodes ~60 frames and the audio.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import demolib as lib  # noqa: E402
from keynote import measure as m  # noqa: E402
from keynote import look as looks  # noqa: E402
from keynote import content_box as cb, crop_edges, motion, spec  # noqa: E402
from keynote.model import PlanError, confine_take  # noqa: E402
from keynote.spec import Rect  # noqa: E402
from keynote.easing import cubic_bezier  # noqa: E402

BG_SAMPLES = {point: "#ECEDEF" for point in ((40, 40), (960, 40), (1880, 40), (40, 1040), (1880, 1040),
                                             (320, 240))}  # B3: the house background is one flat colour


class Report:
    def __init__(self) -> None:
        self.rows: list[dict] = []

    def add(self, status: str, item: str, text: str) -> None:
        self.rows.append({"status": status, "item": item, "text": text})
        print(f"{status:<5} {item:<6} {text}", flush=True)

    def check(self, ok: bool, item: str, text: str) -> None:
        self.add("PASS" if ok else "FAIL", item, text)

    @property
    def failed(self) -> int:
        return sum(1 for r in self.rows if r["status"] == "FAIL")


def find_plan(cut: Path, given: str | None) -> tuple[Path, dict]:
    """The plan sidecar, validated: it may come from someone else's demo folder, and its numbers
    drive frame grabs, ffmpeg crops and loops here."""
    path = Path(given) if given else cut.with_name(re.sub(r"-narrated$", "", cut.stem) + ".plan.json")
    if not path.exists():
        sys.exit(f"check-cut: no plan file {path}. Build the cut with build-keynote.py first, or pass --plan.")
    try:
        plan = lib.load_sidecar(path, "plan")
    except lib.SidecarError as error:
        sys.exit(f"check-cut: {error}")
    problems = plan_problems(plan)
    if problems:
        sys.exit(f"check-cut: {path.name} is not a plan this build could have written; rebuild the cut:\n  "
                 + "\n  ".join(problems))
    return path.resolve(), plan


def plan_problems(plan: dict) -> list[str]:
    """Bounds the schema cannot express: every time inside the cut, every span the right way round."""
    total = plan["total"]
    out = []

    def within(value: float, where: str) -> None:
        if value > total + 0.05:
            out.append(f"{where} {value:g}s is after the end of the cut ({total:g}s)")

    for n, run in enumerate(plan["runs"]):
        if run["start"] > run["end"]:
            out.append(f"runs[{n}] starts after it ends")
        within(run["end"], f"runs[{n}].end")
        for k, z in enumerate(run["zooms"]):
            if not z["start"] <= z["landed"] <= z["out"] <= z["end"]:
                out.append(f"runs[{n}].zooms[{k}]: start, landed, out, end must be in order")
            within(z["end"], f"runs[{n}].zooms[{k}].end")
        for k, cut_t in enumerate(run["cuts"]):
            within(cut_t, f"runs[{n}].cuts[{k}]")
    for name in ("cards", "callouts", "highlights"):
        for n, item in enumerate(plan[name]):
            if item["start"] > item["end"]:
                out.append(f"{name}[{n}] starts after it ends")
            within(item["end"], f"{name}[{n}].end")
    return out


def demo_folder(plan_path: Path) -> Path:
    """The demo folder a plan belongs to: <demo>/recordings/exports/x.plan.json -> <demo>; a plan
    anywhere else only reaches files in its own folder."""
    folder = plan_path.parent
    if folder.name == "exports" and folder.parent.name == "recordings":
        return folder.parent.parent
    return folder


def find_voice(cut: Path) -> dict | None:
    path = cut.with_suffix(".voice.json")
    if not path.exists():
        return None
    try:
        return lib.load_sidecar(path, "voice")
    except lib.SidecarError as error:
        sys.exit(f"check-cut: {error}")


TAKE_FIELDS = ("where", "scene", "take_size", "shot_start", "shot_end", "trim_in", "speed")
OLD_HIGHLIGHT = "#E2483C"  # what plans built before the brand-coloured boxes drew


def brand_colours(plan: dict) -> tuple[str, tuple[str, str]]:
    """(accent, (sweep from, sweep to)) the cut was built with; quality-bar defaults for old plans."""
    brand = plan.get("brand") or {}
    sweep = brand.get("sweep") or [spec.SWEEP_FROM, spec.SWEEP_TO]
    return brand.get("accent", spec.ACCENT), (sweep[0], sweep[1])


def overlay_colours(plan: dict) -> tuple[str, str | None]:
    """(highlight stroke, statement-pill text) the cut was drawn with: the product's accent (or
    neutral ink) from plan.json. Old plans: the old red stroke and no pill colour to check."""
    brand = plan.get("brand") or {}
    return brand.get("highlight", OLD_HIGHLIGHT), brand.get("pill")


def plan_look(plan: dict) -> dict:
    """The look the cut was built with; plans from before look templates get the house look."""
    return looks.effective(plan.get("look"))


def check_streams(r: Report, cut: Path) -> dict:
    info = m.probe(cut)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    if not v:
        r.check(False, "E1", "no video stream")
        return info
    tags = (v.get("color_primaries"), v.get("color_transfer"), v.get("color_space"), v.get("color_range"))
    level = v.get("level", 0)
    r.check(v["codec_name"] == "h264" and v.get("profile") == "High" and level in (40, 41), "E1",
            f"{v['codec_name']} {v.get('profile')} level {level / 10:.1f} (bar: H.264 High 4.0/4.1)")
    r.check((v["width"], v["height"], v["r_frame_rate"]) == (1920, 1080, "30/1"), "E2",
            f"{v['width']}x{v['height']} at {v['r_frame_rate']} (bar: 1920x1080, 30/1)")
    r.check(v["pix_fmt"] == "yuv420p" and tags == ("bt709", "bt709", "bt709", "tv"), "E3",
            f"{v['pix_fmt']}, primaries/transfer/matrix/range {'/'.join(map(str, tags))} (bar: yuv420p, bt709 x3, tv)")
    rate = m.video_bitrate(cut, info) / 1e6
    r.check(rate >= 1.5, "E4", f"video {rate:.2f} Mbps (bar: >= 1.5)")
    keys = m.keyframe_times(cut)
    gaps = [b - a for a, b in zip(keys, keys[1:])]
    r.check(bool(gaps) and all(abs(g - 2.0) < 0.04 for g in gaps[:-1]), "E5",
            f"{len(keys)} keyframes, gaps {min(gaps, default=0):.2f} to {max(gaps, default=0):.2f}s (bar: every 2.0 s)")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    if a:
        kbps = float(a.get("bit_rate", 0)) / 1000
        r.check(a["codec_name"] == "aac" and a["sample_rate"] == "48000" and a["channels"] == 2 and kbps >= 160,
                "E6", f"{a['codec_name']} {a['sample_rate']} Hz, {a['channels']} ch, {kbps:.0f} kbps (bar: AAC 48 kHz stereo >= 160)")
    else:
        r.check(False, "E6", "no audio stream: run narrate.py on the cut (bar: AAC 48 kHz stereo)")
    atoms = m.atom_order(cut)
    ok = "moov" in atoms and "mdat" in atoms and atoms.index("moov") < atoms.index("mdat")
    r.check(ok, "E7", f"atoms {' '.join(atoms[:4])} (bar: moov before mdat)")
    return info


def check_audio(r: Report, cut: Path, plan: dict, voice: dict | None, has_audio: bool) -> None:
    if not has_audio:
        return
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from narration.mix import ebur128
    levels = ebur128(cut)
    audio = plan_look(plan)["audio"]
    r.check(abs(levels["I"] - audio["lufs"]) <= 1, "A2", f"integrated {levels['I']:.1f} LUFS (bar: {audio['lufs']:g} +-1)")
    r.check(levels["TP"] <= audio["true_peak"], "A3",
            f"true peak {levels['TP']:.1f} dBTP (bar: <= {audio['true_peak']:g})")
    r.check(levels["LRA"] <= 15, "A4", f"loudness range {levels['LRA']:.1f} LU (bar: <= 15)")
    series = m.momentary(cut)
    total = plan["total"]
    if voice:
        spoken = sum(l["end"] - l["start"] for l in voice["lines"])
        r.check(spoken / total >= 0.5, "A1", f"narration {spoken:.1f}s of {total:.1f}s = {spoken / total:.0%} (bar: >= 50%)")
        gaps = []
        for a, b in zip(voice["lines"], voice["lines"][1:]):
            if b["start"] - a["end"] >= 1.2:
                gaps.append((a["end"] + 0.5, b["start"] - 0.1))
        dips = [(d["at"] - 0.5, d["at"] + d["dur"] + 0.8) for d in voice.get("dips", [])]  # deliberate drops
        series = [(t, v) for t, v in series if not any(a <= t <= b for a, b in dips)]
        values = [v for t, v in series for g in gaps if g[0] <= t <= g[1]]
        if values:
            low, high = min(values), max(values)
            r.check(-32 <= low and high <= -24, "A6", f"bed between lines {low:.1f} to {high:.1f} LUFS momentary "
                    "(bar: -24 to -32, audible, not competing)")
        else:
            r.add("LOOK", "A6", "no narration-free gap of 1.2 s or more to measure the bed in; listen to it")
    else:
        r.add("LOOK", "A1", "no .voice.json next to the cut (narrate.py writes it); narration share not measured")
    silence = audio["outro_silence"]
    tail = [-120.0 if math.isnan(v) else v for t, v in series if t >= total - max(0.0, silence - 0.4)]
    if plan.get("cards") and plan["cards"][-1].get("outro") and silence > 0:
        r.check(bool(tail) and max(tail) <= -50, "X3", f"last {silence:g} s peak momentary "
                f"{max(tail, default=-120):.1f} LUFS (bar: music faded out, silent)")


INTER_CAP = 96 / 132  # Inter's cap height as a share of the font size (T2 reference)
INK_FULL, INK_FAINT, INK_WORD = 0.383, 0.06, 0.532  # share of the way from field to ink (house: 150, 215, 120)


def hex_luma(value: str) -> float:
    r, g, b = m.hex_rgb(value[:7])
    return 0.299 * r + 0.587 * g + 0.114 * b


def ink_levels(look: dict) -> tuple[float, float]:
    """(field luma, ink luma) of the look's title cards: dark ink on a light field, or light on dark."""
    return hex_luma(look["brand"]["background"]["base"]), hex_luma(look["brand"]["ink"])


def ink_threshold(look: dict, share: float) -> tuple[float, bool]:
    """(luma threshold, light ink?) a `share` of the way from the look's field to its ink."""
    field, ink = ink_levels(look)
    return field + (ink - field) * share, ink > field


def ink_present(frame: m.Frame, band: tuple[int, int], look: dict | None = None, share: float = INK_FULL) -> int:
    """Title-ink pixels in a band, in the look's ink direction. Each 96x30 px block is measured against
    its own field (a low or high percentile of the block), so a glow in a dark look's background
    is not taken for ink."""
    field, ink = ink_levels(look or looks.defaults())
    light, step = ink > field, share * abs(ink - field)
    count = 0
    for y0 in range(band[0], band[1], 30):
        for x0 in range(100, 1820, 96):
            values = [frame.luma(x, y) for y in range(y0, min(band[1], y0 + 30), 3) for x in range(x0, min(1820, x0 + 96), 3)]
            ordered = sorted(values)
            local = ordered[int(len(ordered) * (0.2 if light else 0.8))]
            count += sum(1 for v in values if (v > local + step if light else v < local - step))
    return count


def reveal_grows(counts: list[int]) -> bool:
    """T10: ink grows word by word. A word settling out of its blur may shed a few pixels (up to 3% of
    the most seen), but the title must end with clearly more ink than it started with."""
    peak = max(counts, default=0)
    steady = all(b >= a - 0.03 * peak for a, b in zip(counts, counts[1:]))
    return steady and counts[-1] > counts[0] + 0.1 * peak


def title_cap(plan: dict) -> float | None:
    """The title font's cap height as a share of its size: measured by the build (plan title_cap), or
    Inter's when the titles are in Inter. None when neither is known (an older plan, another font)."""
    if plan.get("title_cap"):
        return plan["title_cap"]
    look, brand = plan_look(plan), plan.get("brand") or {}
    font = look["title"].get("font") or brand.get("title_font") or brand.get("font") or look["brand"]["font"]
    return INTER_CAP if font == "inter" else None


def check_opening(r: Report, cut: Path, plan: dict, save) -> None:
    look = plan_look(plan)
    f0 = m.grab(cut, 0.0)
    save("00-frame0", 0.0)
    r.check(ink_present(f0, (380, 700), look, INK_FAINT) > 40, "O1", "frame 0 shows title glyphs already blurring in (not blank)")
    f05 = m.grab(cut, 0.5)
    r.check(ink_present(f05, (380, 700), look) > 200, "O1", "title glyphs visible by 0.5 s")
    title_look = look["title"]
    if title_look["reveal"] == "none":
        r.add("PASS", "T10", "the look shows titles whole (title.reveal none); no word-by-word reveal to measure")
    else:
        counts = [ink_present(m.grab(cut, t / 10), (380, 700), look) for t in range(0, 10, 2)]
        r.check(reveal_grows(counts), "T10",
                f"title ink grows word by word over 0 to 0.8 s ({title_look['reveal']}): {counts}")
    first = plan["cards"][0] if plan["cards"] and plan["cards"][0]["start"] == 0 else None
    if first:
        hold = m.grab(cut, 0.95)
        save("01-title-full", 0.95)
        threshold, light = ink_threshold(look, INK_WORD)
        word = m.first_word_box(hold, (400, 680), threshold, light)
        ratio = title_cap(plan)
        if first["kind"] != "hero":
            r.add("PASS", "T2", f"first card is a {first['kind']} card; the bar's cap height is for the hero title")
        elif ratio is None:
            r.add("LOOK", "T2", "the plan has no measured cap height for the title font (built by an older "
                  "build-keynote.py); rebuild, or check the first title word's cap height by eye")
        elif word:
            cap = title_look["size"] * ratio
            r.check(abs(word[3] - cap) <= 3, "T2",
                    f"first title word ink height {word[3]} px (bar: {title_look['size']:g} px hero x cap {ratio:.3f} "
                    f"-> {cap:.0f} px +-3; a word with descenders reads taller)")
        colour = brand_colours(plan)[0]
        if not title_look["accent_word"]:
            r.add("PASS", "T9", "the look has no accent word (title.accent_word false)")
        else:
            accent = m.count_colour(m.grab(cut, first["end"] - 0.3), m.hex_rgb(colour), 40, (100, 300, 1720, 500))
            r.check(bool(first["accent"]) and accent > 30, "T9",
                    f"accent word {first['accent']!r}, {accent} {colour} pixels on the card (bar: exactly one accent word)")
    runs = plan["runs"]
    if runs:
        r.check(runs[0]["start"] <= 6.0, "O4", f"first product UI at {runs[0]['start']:.2f}s (bar: <= 6.0)")


SHADOW_COLOUR = re.compile(r"rgba?\(([^)]*)\)|#([0-9A-Fa-f]{3,8})")


def shadow_layers(css: str) -> list[tuple[float, float, float, float, float]]:
    """(y offset, blur, spread, colour luma, alpha) per outer layer of a CSS box-shadow (the schema's
    window.shadow: px lengths, rgb/rgba or #hex colours, `none`); inset layers are left out."""
    layers = []
    for layer in re.split(r",(?![^(]*\))", css):
        if "inset" in layer or layer.strip() in ("", "none"):
            continue
        found = SHADOW_COLOUR.search(layer)
        if found and found[1]:
            parts = [float(v) for v in found[1].split(",")]
            r, g, b, a = (parts + [1.0])[:4]
        elif found:
            digits = found[2] if len(found[2]) > 4 else "".join(c * 2 for c in found[2])
            r, g, b = (int(digits[i:i + 2], 16) for i in (0, 2, 4))
            a = int(digits[6:8], 16) / 255 if len(digits) == 8 else 1.0
        else:
            r = g = b = 0.0
            a = 1.0
        lengths = [float(v) for v in re.findall(r"-?[\d.]+(?=px|\s|$)", SHADOW_COLOUR.sub(" ", layer))]
        dy, blur, spread = (lengths + [0.0, 0.0, 0.0, 0.0])[1:4]
        layers.append((dy, blur, spread, 0.299 * r + 0.587 * g + 0.114 * b, a))
    return layers


def shadow_darkening(css: str, field: float, below: float) -> float:
    """Levels a look's window.shadow takes off a field of luma `field`, `below` px under the window's
    bottom edge. Each layer is the window's bottom edge moved down by its y offset and spread,
    softened by a Gaussian of half its blur."""
    total = 0.0
    for dy, blur, spread, colour, alpha in shadow_layers(css):
        reach = dy + spread - below
        cover = (1.0 if reach > 0 else 0.0) if blur <= 0 else 0.5 * (1 + math.erf(reach / (blur / 2) / math.sqrt(2)))
        total += alpha * cover * (field - colour)
    return total


def check_shadow(r: Report, frame: m.Frame, box: tuple[int, int, int, int], look: dict) -> None:
    """W5: the shadow darkens the field just under the bottom edge by at least 60% of what the look's
    own shadow does there (house: about 30 levels, so 20 is the bar), measured against 120 px lower."""
    x, _, w, _ = box
    bottom = box[1] + box[3]
    far = min(120, frame.h - 2 - bottom)
    if far < 40:
        r.add("LOOK", "W5", f"window bottom at {bottom}: too near the frame edge to measure its shadow; check by eye")
        return
    xs = [round(x + w * k) + d for k in (0.141, 0.859) for d in (-16, 0, 16)]
    near_l = sum(frame.luma(v, bottom + 6) for v in xs) / len(xs)
    far_l = sum(frame.luma(v, bottom + far) for v in xs) / len(xs)
    css = look["window"]["shadow"]
    expected = shadow_darkening(css, far_l, 6) - shadow_darkening(css, far_l, far)
    shade = near_l - far_l
    if expected < 3:
        r.add("LOOK", "W5", f"the look's shadow ({css}) changes this field by {expected:.1f} levels, too little to "
              "measure; check the window edge by eye")
        return
    bar = 0.6 * expected
    r.check(-shade >= bar, "W5", f"shadow darkens the background {-shade:.0f} levels under the bottom edge "
            f"(bar: >= {bar:.0f}, 60% of the {expected:.0f} the look's shadow gives on this field)")


def check_windows(r: Report, cut: Path, plan: dict, save) -> None:
    look = plan_look(plan)
    rest_box = tuple(look["window"]["rect"])
    radius_bar = look["window"]["radius"]
    entry = look["transitions"]["window_in"]
    zoom_look = look["zoom"]
    ease = cubic_bezier(*zoom_look["ease"])
    shot_max = look["pacing"]["shot_max"]
    rest_w, rest_y = rest_box[2], rest_box[1]
    for n, run in enumerate(plan["runs"]):
        rest_t = run["start"] + entry + 0.3
        zooms = [(z["start"], z["end"]) for z in run["zooms"]]
        while any(a - 0.05 <= rest_t <= b + 0.05 for a, b in zooms) and rest_t < run["end"]:
            rest_t += 0.5
        frame = m.grab(cut, rest_t)
        save(f"10-run{n}-rest", rest_t)
        edge_step = m.edge_threshold(frame, rest_box)
        box = m.window_box(frame, edge_step, rest_box)
        ok = box is not None and all(abs(a - b) <= 4 for a, b in zip(box, rest_box))
        r.check(ok, "W1", f"run {n} rest window {box} at {rest_t:.2f}s (bar: {rest_box} +-4)")
        if box:
            radius = min(m.corner_radius(frame, box), m.corner_radius(frame, box, bottom=True))
            r.check(radius_bar - 4 <= radius <= radius_bar + 4, "W3",
                    f"corner radius about {radius} px, top and bottom corners (bar: {radius_bar:g} +-4)")
            check_shadow(r, frame, box, look)
        steps = round(entry / 0.1)
        tops = []
        for i in range(0, steps + 2):
            edge = m.rising_top(m.grab(cut, run["start"] + i * 0.1), rest_box, edge_step)
            tops.append(1080 if edge is None else edge)
        landed = abs(tops[steps] - rest_y) <= 6
        if steps:
            low = rest_y + (spec.ENTRY_FROM_TOP - rest_y) * 760 / 900  # house: 760 of its 900 px rise
            early = tops[round(steps * 3 / 7)] - rest_y <= 0.3 * (tops[0] - rest_y) if tops[0] > rest_y else False
            r.check(tops[0] >= low and landed and early, "W6",
                    f"run {n} top edge every 0.1 s: {tops} (bar: >= {low:.0f} -> {rest_y:g} in {entry:g} s, "
                    "mostly early)")
        else:
            r.check(landed, "W6", f"run {n} top edge {tops[0]} on the first frame (bar: the look has no rise, "
                    f"window in place at {rest_y:g})")
        for cut_t in run["cuts"]:
            sides = [m.grab(cut, cut_t + d) for d in (-1 / 30, 0, 1 / 30)]
            boxes = [m.window_box(f, m.edge_threshold(f, rest_box), rest_box) for f in sides]
            r.check(all(boxes), "W7", f"window present on both sides of the cut at {cut_t:.2f}s")
        marks = sorted([run["start"], run["end"], *run["cuts"], *[z["start"] for z in run["zooms"]],
                        *[z["end"] for z in run["zooms"]]])
        longest = max(b - a for a, b in zip(marks, marks[1:])) if len(marks) > 1 else 0
        r.check(longest <= shot_max, "P2",
                f"run {n} longest uninterrupted window shot {longest:.1f}s (bar: <= {shot_max:g})")
        for k, z in enumerate(run["zooms"]):
            peak_t = (z["landed"] + z["out"]) / 2
            if zoom_look["style"] == "inside":
                check_inside_zoom(r, (n, k), z, plan, lambda t: m.grab(cut, t), save, edge_step)
                continue
            if zoom_look["style"] == "camera":
                check_camera_zoom(r, n, k, z, zoom_look, save)
                continue
            peak = m.window_box(m.grab(cut, peak_t), edge_step, rest_box)
            save(f"20-run{n}-zoom{k}-peak", peak_t)
            clear = zoom_look.get("edge", spec.ZOOM_EDGE)  # the look's own margin (house 40)
            edge = clear - 2  # 2 px measuring tolerance
            peak_w = rest_w * z["scale"]
            ok = peak is not None and abs(peak[2] - peak_w) <= 10 and peak[0] >= edge and peak[1] >= edge \
                and peak[0] + peak[2] <= 1920 - edge and peak[1] + peak[3] <= 1080 - edge
            r.check(ok, "Z2-Z3", f"zoom {k} peak window {peak} (bar: width {peak_w:.0f} +-10, >= {clear:g} px clear)")
            dur = zoom_look["dur"]
            mid = m.window_box(m.grab(cut, z["start"] + dur / 2), edge_step, rest_box)
            mid_w = rest_w + (peak_w - rest_w) * ease(0.5)
            move = z["landed"] - z["start"]
            r.check(mid is not None and abs(mid[2] - mid_w) <= 10 and abs(move - dur) <= 0.1, "Z4",
                    f"zoom {k} move {move:.2f}s, midpoint width {mid[2] if mid else None} (bar: {dur:g} +-0.1 s, "
                    f"{mid_w:.0f} +-10)")
            hold = z["out"] - z["landed"]
            r.check(2.4 <= hold <= 4.5, "Z5", f"zoom {k} holds {hold:.1f}s (bar: 2.4 to 4.5)")


def check_inside_zoom(r: Report, where: tuple[int, int], z: dict, plan: dict, grab, save,
                      edge_step: float | None = None) -> None:
    """Z1 to Z5 for an inside zoom. Z1 is measured on the cut: while the content zooms, the window must
    stay at its rest rect (it never moves or grows). How far and where the content zooms comes from
    the plan (`shows`, the take rect in the window at the peak). `grab(t)` gives the cut's frame."""
    n, k = where
    look = plan_look(plan)
    rest_box, dur = tuple(look["window"]["rect"]), look["zoom"]["dur"]
    if z["scale"] <= 1:
        r.add("PASS", "Z9", f"zoom {k} skipped: the crop already shows the UI large, so the content holds still")
        return
    peak_t = (z["landed"] + z["out"]) / 2
    save(f"20-run{n}-zoom{k}-peak", peak_t)
    moved = []
    for name, t in (("zooming in", z["start"] + dur / 6), ("at the peak", peak_t), ("zooming out", z["out"] + dur / 6)):
        frame = grab(t)
        box = m.window_box(frame, edge_step or m.edge_threshold(frame, rest_box), rest_box)
        if box is None or any(abs(a - b) > 4 for a, b in zip(box, rest_box)):
            moved.append(f"{box} {name} ({t:.2f}s)")
    r.check(not moved, "Z1", f"zoom {k}: the window stays at rest while the content zooms inside it"
            + (f"; found {', '.join(moved)}" if moved else "") + f" (bar: {rest_box} +-4 through the zoom)")
    shot = next((s for s in plan.get("shots", []) if s["scene"] == z.get("scene") and "crop" in s), None)
    if shot and z.get("shows"):
        x, y, w, h = z["shows"]
        cx, cy, cw, ch = shot["crop"]
        inside = x >= cx - 1 and y >= cy - 1 and x + w <= cx + cw + 1 and y + h <= cy + ch + 1
        r.check(inside and cw / z["scale"] - 2 <= w <= cw + 2, "Z2-Z3",
                f"zoom {k} shows {z['shows']} of the take at its peak (bar: the scene's crop {shot['crop']} over "
                f"{z['scale']:g}, {cw / z['scale']:.0f} px wide or wider to keep its box in view, inside that crop)")
    r.add("LOOK", "Z2-Z3", f"zoom {k} to {z['scale']:g}x inside the window: open 20-run{n}-zoom{k}-peak and check "
          "the target is in view and sharp, and the window sits at rest with its full padding")
    move = z["landed"] - z["start"]
    r.check(abs(move - dur) <= 0.1, "Z4", f"zoom {k} move {move:.2f}s (bar: {dur:g} +-0.1 s)")
    hold = round(z["out"] - z["landed"], 2)  # plan times are rounded to the ms: 2.4 must not read as 2.3999
    r.check(2.4 <= hold <= 4.5, "Z5", f"zoom {k} holds {hold:.1f}s (bar: 2.4 to 4.5)")


def check_camera_zoom(r: Report, n: int, k: int, z: dict, zoom_look: dict, save) -> None:
    """Z2 to Z5 for a camera zoom: the window runs past the frame at full zoom, so there is no edge to
    measure. The move length and hold come from the plan; the framing is checked by eye."""
    if z["scale"] <= 1:
        r.add("PASS", "Z9", f"zoom {k} skipped: the crop already shows the UI large, so the window holds still")
        return
    peak_t = (z["landed"] + z["out"]) / 2
    save(f"20-run{n}-zoom{k}-peak", peak_t)
    save(f"21-run{n}-zoom{k}-moving", z["start"] + zoom_look["dur"] / 6)
    r.add("LOOK", "Z2-Z3", f"zoom {k} camera push to {z['scale']:g}x: open 20-run{n}-zoom{k}-peak and check the "
          "target is in view, sharp, and at most a sliver of background shows past the window edge")
    move = z["landed"] - z["start"]
    r.check(abs(move - zoom_look["dur"]) <= 0.1, "Z4", f"zoom {k} move {move:.2f}s (bar: {zoom_look['dur']:g} +-0.1 s)")
    hold = z["out"] - z["landed"]
    r.check(2.4 <= hold <= 4.5, "Z5", f"zoom {k} holds {hold:.1f}s (bar: 2.4 to 4.5)")
    if zoom_look.get("blur", True):
        r.add("LOOK", "Z8", f"open 21-run{n}-zoom{k}-moving: the frame is softly motion-blurred, the peak is sharp")


def check_opening_shots(r: Report, plan: dict) -> None:
    """W9: a scene with a tight crop opens on the whole page first, unless it says it continues the
    scene before it in the same window (`"wide": false`), which already showed that page."""
    if "shots" not in plan:
        r.add("LOOK", "W9", "plan.json has no `shots` (built by an older engine); rebuild to check how scenes open")
        return
    bad = [s for s in plan["shots"] if s["tight"] and s["opens"] == "crop" and not s["continues"]]
    for shot in bad:
        r.add("FAIL", "W9", f"scene {shot['scene']} at {shot['start']:.2f}s opens straight on a tight crop; show the "
              "whole page first (leave `wide` out, start its first zoom later, or lengthen `trim`)")
    if not bad:
        wide = sum(1 for s in plan["shots"] if s["opens"] == "wide")
        r.add("PASS", "W9", f"every scene opens on the whole page or continues the one before it ({wide} push in from wide)")


def check_overlays(r: Report, cut: Path, plan: dict, save) -> None:
    landings = [z["landed"] for run in plan["runs"] for z in run["zooms"]]
    zooms = [(z["start"], z["end"]) for run in plan["runs"] for z in run["zooms"]]
    stroke, pill_text = overlay_colours(plan)
    look = plan_look(plan)
    delay = look["highlight"]["delay"]
    pill_y, pill_h = look["pill"]["center_y"], look["pill"]["height"]
    for k, h in enumerate(plan["highlights"]):
        t = h["start"] + 0.6
        frame = m.grab(cut, t)
        save(f"30-highlight{k}", t)
        # The box takes the product's colour, which the UI itself also uses: count what the box adds
        # over the frame just before it appears.
        before = m.count_colour(m.grab(cut, max(0.0, h["start"] - 0.05)), m.hex_rgb(stroke), 8)
        added = m.count_colour(frame, m.hex_rgb(stroke), 8) - before
        after = min((h["start"] - l for l in landings if l <= h["start"] + 0.01), default=None)
        low, high = max(0.0, delay - 0.07), delay + 0.13
        r.check(added > 150 and after is not None and low <= after <= high, "H1-H5",
                f"highlight {k}: {added} more {stroke} pixels with the box, shows "
                f"{after if after is None else round(after, 2)}s after its zoom lands "
                f"(bar: box in the product colour {stroke} +-8, {low:.2f} to {high:.2f} s)")
    for k, c in enumerate(plan["callouts"]):
        t = (c["start"] + c["end"]) / 2
        frame = m.grab(cut, t)
        save(f"40-pill{k}", t)
        if c.get("pos"):  # moved in the editor: it no longer sits in the band the bar measures
            r.add("LOOK", "C1-C2", f"pill {k} {c['text']!r} was moved to {c['pos']}; the bar puts pills "
                  f"centred near the window's bottom edge, so its place is not measured")
        else:
            if spec.PILL_STYLE == "ink":
                box = m.pill_box(frame, pill_y, m.INK_PILL_MAX, pill_h, dark=True)
            else:
                box = m.pill_box(frame, pill_y, m.pill_bright(frame, pill_y), pill_h)
            centre = box[1] + box[3] / 2 if box else None
            r.check(box is not None and abs(centre - pill_y) <= 3 and abs(box[3] - pill_h) <= 2, "C1-C2",
                    f"pill {k} {c['text']!r} box {box} (bar: centred at y {pill_y:g} +-3, {pill_h:g} +-2 tall)")
        seconds = c["end"] - c["start"]
        clash = [z for z in zooms if c["start"] < z[1] and c["end"] + spec.PILL_EXIT > z[0]]
        r.check(3.0 <= seconds <= 5.0 and not clash, "C8/Z7",
                f"pill {k} on screen {seconds:.1f}s, overlaps zoom: {bool(clash)} (bar: 3 to 5 s, never over a zoom)")
        if c["kind"] == "statement":
            words = len(c["text"].split())
            r.check(words <= 6, "C4", f"statement pill {k}: {words} words (bar: <= 6)")
            if pill_text and box and spec.PILL_STYLE != "ink":  # an ink pill's text is white
                ink = m.count_colour(frame, m.hex_rgb(pill_text), 40, box, step=1)
                r.check(ink > 40, "C4", f"statement pill {k} text in the product colour {pill_text}: {ink} pixels "
                        "(bar: brand-derived, readable on white)")


def highlight_take(h: dict, plan_dir: Path, demo_dir: Path) -> Path:
    """The raw take a highlight was drawn over: relative to the plan, never absolute, and it must
    resolve (symlinks included) inside the demo folder. Raises lib.UnsafePath otherwise."""
    value = h["take"]
    if value.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", value) or Path(value).is_absolute():
        raise lib.UnsafePath(f"highlights[].take: absolute paths are not allowed ({value!r})")
    return lib.ensure_inside(demo_dir, plan_dir / value, "highlights[].take")


def plan_px(values, take_w: float) -> list[float]:
    """Take px -> demo.json px (px of a 1920 wide take), for messages the user acts on in demo.json."""
    return [round(v * spec.PLAN_WIDTH / take_w) for v in values]


def highlight_motion(h: dict, plan_dir: Path, demo_dir: Path | None = None) -> tuple[bool, str]:
    """H8: the take under one box, sampled at the start, middle and end of its time on screen (cut
    time mapped onto the take through the build plan): still, not blank, and inside its scene."""
    where = f"{h['where']} (scene {h['scene']})"
    rect = motion.Rect(*h["rect"])
    asked = plan_px(h["rect"], h["take_size"][0])  # as written in demo.json
    take = highlight_take(h, plan_dir, plan_dir if demo_dir is None else demo_dir)
    last = h["shot_end"] - 1 / 30
    if h["end"] + spec.HIGHLIGHT_OUT > h["shot_end"] + 0.01:
        return False, (f"{where}: box on screen until {h['end'] + spec.HIGHLIGHT_OUT:.2f}s, after its scene ends at "
                       f"{h['shot_end']:.2f}s, so it sits over the next clip. Fix: shorten `dur`")
    times = [min(t, last) for t in (h["start"], (h["start"] + h["end"]) / 2, h["end"])]
    patches = [motion.patch_at(take, rect, tuple(h["take_size"]), h["trim_in"] + (t - h["shot_start"]) * h["speed"])
               for t in times]
    pairs = [(0, 1), (1, 2), (0, 2)]
    changes = {(a, b): motion.changed_fraction(patches[a], patches[b]) for a, b in pairs}
    (a, b), worst = max(changes.items(), key=lambda kv: kv[1])
    fix = f"Fix: {motion.FIX}"
    if worst >= motion.MOVING_FRACTION:
        return False, (f"{where} rect {asked}: the UI under the box moves between {times[a]:.2f}s and "
                       f"{times[b]:.2f}s ({worst:.0%} of the area changes; bar: still, under "
                       f"{motion.MOVING_FRACTION:.0%}). {fix}")
    blank = [(t, s) for t, p in zip(times, patches) if (s := motion.spread(p)) < motion.EMPTY_SPREAD]
    if blank:
        return False, (f"{where} rect {asked}: the box frames an empty area at {blank[0][0]:.2f}s "
                       f"(grey spread {blank[0][1]:.1f}; bar: >= {motion.EMPTY_SPREAD}). {fix}")
    return True, f"{where}: the UI under the box holds still ({worst:.0%} change) at {', '.join(f'{t:.2f}s' for t in times)}"


def check_highlight_motion(r: Report, plan: dict, plan_dir: Path, demo_dir: Path | None = None) -> None:
    for k, h in enumerate(plan["highlights"]):
        if "take" in h and any(f not in h for f in TAKE_FIELDS):
            r.add("LOOK", "H8", f"highlight {k}: plan has a take but not its timing; rebuild the cut")
            continue
        if "take" not in h:
            r.add("LOOK", "H8", f"highlight {k}: plan has no take mapping (built by an older build-keynote.py); "
                  "rebuild to check the box sits on still UI")
            continue
        try:
            ok, text = highlight_motion(h, plan_dir, demo_dir)
        except lib.UnsafePath as error:
            r.check(False, "H8", f"highlight {k}: {error}")
            continue
        except (motion.MotionError, OSError) as error:
            r.add("LOOK", "H8", f"highlight {k}: could not read its take ({error}); watch the box by eye")
            continue
        r.check(ok, "H8", f"highlight {k} at {h['start']:.2f}s: {text}")


CROP_FIELDS = ("take", "take_size", "crop", "trim_in", "speed")


def crop_sources(plan: dict, plan_dir: Path, demo_dir: Path) -> tuple[list[dict], str]:
    """Per scene: its take, the take's size, the crop the window shows and how cut time maps onto the
    take. From plan.json when the build wrote them; for an older plan, from the demo's demo.json, with
    the crop widened by the engine's own fit_crop to the look's window shape. Raises lib.UnsafePath
    or PlanError for a take outside the demo folder."""
    shots = plan.get("shots") or []
    if shots and all(all(f in s for f in CROP_FIELDS) for s in shots):
        out = []
        for s in shots:
            take = highlight_take({"take": s["take"]}, plan_dir, demo_dir)
            out.append({**s, "take": take, "crop": Rect(*s["crop"])})
        return out, "plan.json"
    config = demo_dir / "demo.json"
    if not shots or not config.is_file():
        return [], ""
    items = {i["scene"]: i for i in lib.load_config(config, "demo", "check-cut")["sequence"] if "scene" in i}
    x, y, w, h = plan_look(plan)["window"]["rect"]
    out = []
    for s in shots:
        item = items.get(s["scene"])
        if not item:
            continue
        raw = demo_dir / "recordings" / "raw"
        take = confine_take(raw / f"{item['stem']}-t{item.get('take', 1)}.mp4", raw, f"scene {s['scene']}")
        size = lib.probe_size(take)
        k = size[0] / spec.PLAN_WIDTH  # demo.json px are px of a 1920 wide take
        crop = Rect(*(v * k for v in item["crop"])) if "crop" in item else Rect(0, 0, size[0], size[0] * h / w)
        out.append({**s, "take": take, "take_size": size, "crop": crop_edges.window_crop(crop, size, w / h),
                    "trim_in": float((item.get("trim") or [0])[0] or 0), "speed": float(item.get("speed", 1))})
    return out, "demo.json (the plan predates crops in plan.json)"


def sample_times(shot: dict) -> list[float]:
    """Cut times to read: from when the window shows the scene's crop (after a push in from the whole
    page) to its last frame, about every 0.5 s, 3 to 12 of them."""
    a, b = shot.get("settled", shot["start"]), shot["end"] - 1 / 30
    if b <= a:
        return [a]
    n = min(12, max(3, math.ceil((b - a) / 0.5) + 1))
    return [a + (b - a) * i / (n - 1) for i in range(n)]


def check_crop_edges(r: Report, plan: dict, plan_dir: Path, demo_dir: Path, grab=crop_edges.grab_gray) -> None:
    """W10: no crop edge slices through text, at any sampled moment of each scene."""
    try:
        shots, source = crop_sources(plan, plan_dir, demo_dir)
    except (lib.UnsafePath, PlanError) as error:
        r.check(False, "W10", f"crop edges not scanned: {error}")
        return
    if not shots:
        r.add("LOOK", "W10", "plan.json has no crops and no demo.json sits beside it; rebuild to scan crop edges")
        return
    clean = 0
    for shot in shots:
        try:
            frames = [(t, grab(shot["take"], shot["trim_in"] + (t - shot["start"]) * shot["speed"],
                               tuple(shot["take_size"]))) for t in sample_times(shot)]
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            r.add("LOOK", "W10", f"scene {shot['scene']}: could not read its take ({error}); check its crop edges by eye")
            continue
        cuts = crop_edges.scan(frames, shot["crop"])
        crop = plan_px(shot["crop"], shot["take_size"][0])  # as written in demo.json, widened
        for edge, (t, count) in cuts.items():
            limit = crop_edges.ACROSS_MIN if edge in ("top", "bottom") else crop_edges.SIDE_MIN
            r.add("WARN", "W10", f"scene {shot['scene']} at {t:.2f}s: the {edge} edge of crop {crop} cuts through "
                  f"text ({count} ink changes along it; bar: under {limit}). Move that edge into a gap between "
                  "lines or columns")
        clean += not cuts
    if clean == len(shots):
        r.add("PASS", "W10", f"no crop edge cuts through text in {clean} scene(s) (crops from {source})")


def check_ending(r: Report, cut: Path, plan: dict, save) -> None:
    end = plan["cards"][-1] if plan["cards"] and plan["cards"][-1]["kind"] == "end" else None
    kind = plan_look(plan)["end"]["kind"]
    supplied = plan.get("outro_clip")
    if supplied:  # the demo's own outro: the engine draws no sweep, lockup or logo next to it
        if end:
            save("50-end-card", end["end"] - 0.5)
        save("52-last-frame", plan["total"] - 0.05)
        r.add("PASS", "X2-X3", f"ends on the demo's own outro clip ({supplied['file']}, {supplied['duration']:g} s), "
              "played as given; check 52-last-frame against the clip's own last frame")
        return
    if not end:
        r.check(kind == "none", "X1-X3", "no end card" + (", as the look says (end.kind none)" if kind == "none" else
                " (the last item should be a card; it becomes the end card)"))
        return
    save("50-end-card", end["end"] - 0.5)
    if end["outro"] <= 0:
        r.check(kind != "sweep-logo", "X2-X3", "end card has outro 0: no brand sweep or logo lockup"
                + (f", as the look says (end.kind {kind})" if kind != "sweep-logo" else ""))
        return
    sweep_t = end["end"] + spec.SWEEP_SECONDS * 0.5
    save("51-sweep", sweep_t)
    sweep = m.grab(cut, sweep_t)
    ends = brand_colours(plan)[1]
    brand = sum(m.count_colour(sweep, m.hex_rgb(c), 30) for c in ends)
    r.check(brand > 2000, "X2", f"brand sweep: {brand} {ends[0]}/{ends[1]} gradient pixels mid-sweep")
    last = plan["total"] - 0.05
    hold_a, hold_b = m.grab(cut, plan["total"] - 3.0), m.grab(cut, last)
    save("52-last-frame", last)
    still = m.mean_abs_diff(hold_a, hold_b)
    lit = sum(1 for y in range(300, 780, 3) for x in range(200, 1720, 3) if hold_b.luma(x, y) > 150)
    r.check(still < 1.0 and lit > 300, "X3", f"lockup holds the last 3 s (diff {still:.2f}) and is visible "
            f"({lit} light pixels; bar: logo, not black)")


def background_targets(plan: dict) -> tuple[dict, str]:
    """(sample point -> colour, what they are). The house background is checked against the reference
    cut's measured samples; a template's background against what the build drew (plan look_samples)."""
    house = looks.defaults()["brand"]["background"]
    drawn = (plan.get("look_samples") or {}).get("background")
    background = ((plan.get("look") or {}).get("brand") or {}).get("background", house)
    if background == house or not drawn:
        return BG_SAMPLES, "the reference"
    targets = {tuple(int(v) for v in key.split(",")): value for key, value in drawn.items()}
    return targets, f"template {plan['template']}" if plan.get("template") else "what the build drew"


def check_background(r: Report, cut: Path, plan: dict) -> None:
    t = 1.6 if plan["cards"] and plan["cards"][0]["start"] == 0 else 0.0
    frame = m.grab(cut, t)
    worst = 0
    targets, against = background_targets(plan)
    for (x, y), want in targets.items():
        got = frame.px(x, y)
        worst = max(worst, max(abs(a - b) for a, b in zip(got, m.hex_rgb(want))))
    r.check(worst <= 8, "B3", f"background samples within {worst} levels of {against} (bar: +-4; +-8 allowed "
            "for encode)")


def check_padding(r: Report, plan: dict, plan_dir: Path, demo_dir: Path, grab=crop_edges.grab_gray) -> None:
    """W12: the crop hugs the app. At most READ_BLANK_MAX of the window is empty page, unless hugging
    tighter would push the UI past the W11 cap (a small app: then the window keeps some page)."""
    try:
        shots, _ = crop_sources(plan, plan_dir, demo_dir)
    except (lib.UnsafePath, PlanError) as error:
        r.check(False, "W12", f"padding not checked: {error}")
        return
    x, y, w, h = plan_look(plan)["window"]["rect"]
    limit = spec.READ_BLANK_MAX
    for shot in shots:
        name, crop, size = f"scene {shot['scene']}", shot["crop"], tuple(shot["take_size"])
        try:
            frames = [grab(shot["take"], shot["trim_in"] + (t - shot["start"]) * shot["speed"], size)
                      for t in sample_times(shot)[::3]]
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            r.add("LOOK", "W12", f"{name}: could not read its take ({error}); check the empty page around the app by eye")
            continue
        content = cb.union([cb.content_box(f, crop) for f in frames])
        if content is None:
            r.add("LOOK", "W12", f"{name}: no content found against a plain page; check the padding by eye")
            continue
        blank = cb.blank_share(content, crop)
        min_w = w * size[0] / spec.CSS_WIDTH / spec.READ_UI_MAX
        target = cb.hug(content, size, w / h, min_w)
        k = spec.PLAN_WIDTH / size[0]
        suggest = [round(v * k) for v in target]
        if blank <= limit + 0.005:
            r.check(True, "W12", f"{name}: {blank:.0%} of the window is empty page (bar: <= {limit:.0%})")
        elif crop.w > target.w * 1.03:
            r.check(False, "W12", f"{name}: {blank:.0%} of the window is empty page around the app (bar: <= "
                    f"{limit:.0%}). Tighten its crop to about {suggest} (demo.json px), which hugs the app")
        else:
            r.add("PASS", "W12", f"{name}: {blank:.0%} empty page, but the crop already hugs the app as far as "
                  f"W11 allows (UI at {spec.READ_UI_MAX:g}x); a small app keeps some page around it")


def check_readability(r: Report, plan: dict, plan_dir: Path, demo_dir: Path) -> None:
    """W11: every scene shows enough of the page to read it, without being zoomed in too far. The UI's
    size in the window, as a multiple of its CSS size, is (window px / crop px) x (take px / CSS px):
    a take is CSS_WIDTH CSS px wide whatever size it was encoded at. Checked at rest and at each zoom's
    peak. Text size itself (W2) stays a LOOK: open the rest frames."""
    try:
        shots, source = crop_sources(plan, plan_dir, demo_dir)
    except (lib.UnsafePath, PlanError) as error:
        r.check(False, "W11", f"readability not checked: {error}")
        return
    if not shots:
        r.add("LOOK", "W11", "plan.json has no crops and no demo.json sits beside it; rebuild, then check by eye "
              "that each scene shows enough of the page and is not zoomed in too far")
        return
    window_w = plan_look(plan)["window"]["rect"][2]
    lo, hi, peak_max = spec.READ_UI_MIN, spec.READ_UI_MAX, spec.ZOOM_MAX_UI
    need = window_w * spec.PLAN_WIDTH / spec.CSS_WIDTH / hi
    zooms = [z for run in plan["runs"] for z in run["zooms"] if z["scale"] > 1]
    for shot in shots:
        take_w = shot["take_size"][0]
        ui = window_w / shot["crop"].w * take_w / spec.CSS_WIDTH
        shown = shot["crop"].w * spec.CSS_WIDTH / take_w
        name = f"scene {shot['scene']}"
        if ui > hi + 0.005:
            r.check(False, "W11", f"{name} is zoomed in too far: the window shows {shown:.0f} of the page's "
                    f"{spec.CSS_WIDTH} CSS px, so the UI is {ui:.2f}x its size at rest (bar: {lo:g} to {hi:g}x). "
                    f"Widen its crop to at least {need:.0f} px wide (demo.json px)")
        elif ui < lo - 0.005:  # a WARN: small-window looks (paper, quiet) show the whole page by design
            r.add("WARN", "W11", f"{name} may be hard to read: the UI is {ui:.2f}x its size at rest (bar: "
                  f"{lo:g} to {hi:g}x). Tighten its crop, unless the look shows the whole page on purpose")
        else:
            r.check(True, "W11", f"{name}: the UI is {ui:.2f}x its size at rest, {shown:.0f} of "
                    f"{spec.CSS_WIDTH} CSS px shown (bar: {lo:g} to {hi:g}x; crops from {source})")
        for z in (z for z in zooms if shot["start"] - 0.01 <= z["start"] < shot["end"]):
            peak = ui * z["scale"]
            r.check(peak <= peak_max + 0.01, "W11", f"{name}: the zoom at {z['start']:.2f}s takes the UI to "
                    f"{peak:.2f}x its size (bar: at most {peak_max:g}x). Lower its `scale` or leave it out")


def main() -> int:
    parser = argparse.ArgumentParser(prog="check-cut.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("cut")
    parser.add_argument("--plan")
    parser.add_argument("--frames", help="save sample frames here as PNG")
    parser.add_argument("--json", help="write the results as JSON here")
    args = parser.parse_args()
    cut = Path(args.cut).resolve()
    if not cut.exists():
        sys.exit(f"check-cut: {cut} not found")
    plan_path, plan = find_plan(cut, args.plan)
    frames_dir = Path(args.frames).resolve() if args.frames else None
    if frames_dir:
        frames_dir.mkdir(parents=True, exist_ok=True)

    def save(name: str, t: float) -> None:
        if frames_dir:
            subprocess.run(lib.ffmpeg_cmd(["ffmpeg", "-y", "-v", "error", "-ss", f"{max(0, t):.3f}", "-i", cut,
                                         "-frames:v", "1", frames_dir / f"{name}-{t:06.2f}s.png"]), check=False)

    r = Report()
    print(f"Quality bar checklist for {cut.name} ({plan['total']:.1f}s). Bar: docs/quality-bar.md section 4.")
    info = check_streams(r, cut)
    has_audio = any(s["codec_type"] == "audio" for s in info["streams"])
    check_audio(r, cut, plan, find_voice(cut), has_audio)
    check_opening(r, cut, plan, save)
    check_background(r, cut, plan)
    check_windows(r, cut, plan, save)
    check_opening_shots(r, plan)
    check_overlays(r, cut, plan, save)
    check_highlight_motion(r, plan, plan_path.parent, demo_folder(plan_path))
    check_crop_edges(r, plan, plan_path.parent, demo_folder(plan_path))
    check_readability(r, plan, plan_path.parent, demo_folder(plan_path))
    check_padding(r, plan, plan_path.parent, demo_folder(plan_path))
    check_ending(r, cut, plan, save)
    own = [f for f in (plan.get("brand", {}).get(k) for k in ("font", "title_font")) if f and f.startswith("fonts/")]
    if own:  # the product's own font file; build-keynote.py already refused a system fallback
        r.check(bool(plan.get("fonts")), "T1", f"painted fonts {plan.get('fonts')} (bar: the product's own {', '.join(own)})")
    else:
        r.check(bool(plan.get("fonts")) and all("Inter" in f or "Geist" in f for f in plan.get("fonts", [])), "T1",
                f"painted fonts {plan.get('fonts')} (bar: bundled Inter, or Geist when brand.font is geist)")
    r.add("LOOK", "W2", "no empty panel over 15% of the window and the text reads easily: open the "
          "10-run*-rest frames")
    r.add("LOOK", "K1-K2", "cursor is the pointing hand (default) or the arrow (developer tools), present and never "
          "a dot or a recorder-style click circle: open the rest and zoom frames")
    r.add("LOOK", "X1", "end-card words appear just before they are spoken: watch the last 13 s with sound")
    for warning in plan.get("warnings", []):
        r.add("WARN", "plan", warning)
    if args.json:
        Path(args.json).write_text(json.dumps(r.rows, indent=2) + "\n")
    passed = sum(1 for row in r.rows if row["status"] == "PASS")
    warned = sum(1 for x in r.rows if x["status"] == "WARN")
    print(f"\n{passed} pass, {r.failed} fail, {sum(1 for x in r.rows if x['status'] == 'LOOK')} to look at"
          + (f", {warned} warning(s)" if warned else "") + (f"; frames in {frames_dir}" if frames_dir else ""))
    return 1 if r.failed else 0


if __name__ == "__main__":
    sys.exit(main())
