#!/usr/bin/env python3
"""Preview: what the keynote cut will look like, before anything is recorded or cut.

It builds the cut from demo.json with the real engine (the same plan, look, template, window, padding,
corner radius, pills, captions, titles in the chosen font and colours, cards and end card) and keeps
a few composed frames per scene: (a) the whole page it opens on and (b) the zoom (or the crop) the
scene pushes into. A scene's picture is its raw take when every take exists; else a still of the
take's frame, the scout screenshot recordings/scout/<stem>.png (or .jpg/.webp), or a plain
placeholder when there is neither. Each scene is as long as its `trim`, or about as long as its
voiceover when it has no trim yet. It draws at a few frames a second, so it takes about a minute.

The page also offers every look template, drawn on one scene of this demo (storyboard/looks/, kept
between builds), a colour tone and a vibe, each with "You decide", and shows storyboard/notes.txt
(what the agent will do in the app) when that file exists.

Usage (from the demo dir):
  storyboard.py [demo.json]            build storyboard/index.html, storyboard.png, frames/, looks/
  storyboard.py --serve [demo.json]    serve the page on 127.0.0.1 (prints OUTPUT http://...) and wait.
                                       Comments and picks save to storyboard/comments.json as typed.
                                       It stops when the user presses Approve or Send changes and
                                       prints DECISION approved|changes with the picks and comments.
  storyboard.py --apply [demo.json]    write the picked look and colours from comments.json into demo.json
Needs ffmpeg and node with playwright-core and Chrome. Prints PROGRESS and OUTPUT lines.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import demolib as lib  # noqa: E402
from keynote import spec  # noqa: E402
from keynote import outro_clip as outro_clips  # noqa: E402
from keynote.brand import check_font_files, load_brand  # noqa: E402
from keynote.compose import composite  # noqa: E402
from keynote.model import Card, PlanError, Shot, is_tight  # noqa: E402
from keynote.render import title_family  # noqa: E402
from keynote.storyboard_comments import make_server, own_music  # noqa: E402
from keynote.preview_choices import CHOICE_KEYS, apply_choices, music_source, read_choices  # noqa: E402
from keynote.storyboard_page import Frame, LookOption, Options, page, push_marks  # noqa: E402
from keynote.templates import TemplateError, available, find  # noqa: E402
from keynote.timeline import build_plan  # noqa: E402
from keynote.voice_sync import measure_line  # noqa: E402

TOOL = "storyboard"
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
WORDS_PER_SECOND = 2.5   # a scene with no trim yet lasts about as long as its voiceover
MIN_SCENE = 4.0          # ... and at least this long
PLACEHOLDER = "F3F3F6"
DRAFT_FPS = 5            # stills only: a fifth of the frames, so the preview builds in about a minute
DRAFT_BG_SECONDS = 5.0   # the background drifts slowly; a keyframe every 5 s is plenty for stills
SAMPLE_VERSION = "1"     # bump to redraw every cached look sample
SAMPLE_WIDTH = 640


def fail(message: str) -> None:
    sys.exit(f"{TOOL}: {message}")


def load_script(name: str):
    """A sibling script as a module (build-keynote.py has a dash; templates.py shares a package's name)."""
    module_spec = importlib.util.spec_from_file_location(name.replace("-", "_").removesuffix(".py") + "_script", HERE / name)
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


def load_build_keynote():
    return load_script("build-keynote.py")


def draft_speed() -> None:
    """Stills need no smooth motion: draw few frames a second and few background keyframes."""
    spec.FPS = DRAFT_FPS
    spec.BG_KEYFRAME_SECONDS = DRAFT_BG_SECONDS


def take_path(demo_dir: Path, item: dict) -> Path:
    return demo_dir / "recordings" / "raw" / f"{item['stem']}-t{item.get('take', 1)}.mp4"


def scene_seconds(item: dict) -> float:
    """How long the scene's take must be: up to its trim's out point, else about its voiceover."""
    trim = item.get("trim") or [None, None]
    if trim[1] is not None:
        return float(trim[1])
    spoken = len(item.get("voiceover", "").split()) / WORDS_PER_SECOND + 1.0
    return float(trim[0] or 0) + max(MIN_SCENE, spoken) * float(item.get("speed", 1))


def scout_picture(demo_dir: Path, stem: str) -> Path | None:
    for ext in PICTURES:
        path = demo_dir / "recordings" / "scout" / f"{stem}{ext}"
        if path.is_file():
            return lib.ensure_inside(demo_dir, path, f"scout picture {path.name}")
    return None


def still_take(picture: Path | None, frame_at: float | None, seconds: float, size: tuple[int, int], out: Path) -> None:
    """A still take: one picture (a take frame, a scout screenshot or a plain placeholder) held for
    `seconds`, at the take size, top aligned and padded white (a page shorter than the window)."""
    w, h = size
    fit = f"scale={w}:-2:flags=lanczos,crop={w}:'min(ih,{h})':0:0,pad={w}:{h}:0:0:color=white,setsar=1,format=yuv420p"
    if picture is None:
        source = ["-f", "lavfi", "-i", f"color=c=0x{PLACEHOLDER}:s={w}x{h}:r={spec.FPS}"]
    elif frame_at is not None:
        source = ["-ss", f"{frame_at:.3f}", "-i", picture]
    else:
        source = ["-i", picture]
    lib.run(["ffmpeg", "-y", "-loglevel", "error", *source, "-frames:v", "1", "-vf", fit, out.with_suffix(".png")])
    lib.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(spec.FPS), "-i",
             out.with_suffix(".png"), "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "ultrafast",
             "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(spec.FPS), out])
    out.with_suffix(".png").unlink()


def prepare_takes(cfg: dict, demo_dir: Path, work: Path) -> tuple[Path, dict[str, str]]:
    """(raw folder the plan reads, scene key -> where its picture came from). Every take recorded:
    the real recordings/raw. Otherwise still takes in the work folder, one per stem and take."""
    scenes = [i for i in cfg["sequence"] if "scene" in i]
    if scenes and all(take_path(demo_dir, i).is_file() for i in scenes):
        return demo_dir / "recordings" / "raw", {i["scene"]: "the raw take" for i in scenes}
    raw = work / "recordings" / "raw"
    raw.mkdir(parents=True)
    sources, made = {}, {}
    for item in scenes:
        name = f"{item['stem']}-t{item.get('take', 1)}.mp4"
        made.setdefault(name, []).append(item)
    for name, items in made.items():
        first = items[0]
        seconds = max(scene_seconds(i) for i in items) + 0.5
        take, scout = take_path(demo_dir, first), scout_picture(demo_dir, first["stem"])
        if take.is_file():
            picture, where = lib.ensure_inside(demo_dir, take, f"take {name}"), "a still of the raw take"
            at, size = float((first.get("trim") or [0])[0] or 0), lib.probe_size(picture)
        else:
            picture, at, size = scout, None, (1920, 1080)
            where = f"the scout screenshot {scout.relative_to(demo_dir.resolve())}" if scout else "no picture yet (placeholder)"
        still_take(picture, at, seconds, size, raw / name)
        for item in items:
            sources[item["scene"]] = where
    return raw, sources


def clamp_local(shot: Shot, t: float) -> float:
    return min(max(t, 0.0), (shot.frames - 1) / spec.FPS)


def first_zoom(plan, shot: Shot):
    """(run start s, zoom) of the first zoom that starts inside this shot, or None."""
    for run in plan.runs:
        base = run.start / spec.FPS
        for zoom in run.zooms:
            if shot.start <= run.start + zoom.at * spec.FPS < shot.start + shot.frames:
                return base, zoom
    return None


def scene_frames(plan, shot: Shot, first_in_run: bool) -> list[tuple]:
    """[(kind, caption, cut seconds, marks)]: the frame the scene opens on, then its zoom or its crop."""
    start = shot.start / spec.FPS
    settle_lead = spec.ENTRY_SECONDS + 0.15 if first_in_run else 0.15
    found = first_zoom(plan, shot)
    if shot.wide:
        opening = ("wide", f"Opens on the whole page, {shot.push_at - (spec.ENTRY_SECONDS if first_in_run else 0):.1f} s",
                   start + clamp_local(shot, shot.push_at - 0.15), push_marks(shot, found[1].focus if found else None))
    else:
        caption = ("Continues the scene before, on its crop" if shot.continues
                   else "Opens straight on a tight crop: see the W9 warning" if is_tight(shot.crop, shot.source_size)
                   else "Opens on its crop")
        opening = ("open", caption, start + clamp_local(shot, settle_lead), ())
    if found:
        base, zoom = found
        at = min(zoom.landed + spec.HIGHLIGHT_DELAY + spec.HIGHLIGHT_IN + 0.1, zoom.out_start - 0.05)
        return [opening, ("zoom", f"Zoom {zoom.scale:g}x at {base + zoom.at - start:.1f} s, held {zoom.hold:.1f} s",
                          base + at, ())]
    settled = shot.settled + 0.3 if shot.wide else settle_lead
    pills = [c for c in plan.callouts if start + settled <= c.start + 0.9 < c.end and c.start < start + shot.frames / spec.FPS]
    at = pills[0].start + 0.9 - start if pills else settled
    if not shot.wide and not pills:
        return [opening]
    return [opening, ("crop", "Pushed in to the crop" if shot.wide else "With its pill", start + clamp_local(shot, at), ())]


def card_frames(card: Card) -> list[tuple]:
    start = card.start / spec.FPS
    shown = start + min(card.frames - 1, card.frames * 0.85) / spec.FPS
    frames = [("card", {"hero": "Title card", "section": "Section card", "end": "End card"}[card.kind], shown, ())]
    if card.outro_frames:
        frames.append(("outro", "Logo outro", (card.start + card.frames + card.outro_frames - 2) / spec.FPS, ()))
    return frames


def wanted_frames(plan) -> list[tuple]:
    """[(item, kind, caption, cut seconds, marks)] in cut order."""
    out, previous = [], None
    for item in plan.items:
        if isinstance(item, Card):
            out += [(item, *f) for f in card_frames(item)]
        else:
            out += [(item, *f) for f in scene_frames(plan, item, not isinstance(previous, Shot))]
        previous = item
    return out


def grab(video: Path, wanted: list, folder: Path) -> list[Path]:
    """One PNG per wanted frame, in a single pass over the composited cut."""
    numbers = sorted({round(w[3] * spec.FPS) for w in wanted})
    expression = "+".join(f"eq(n\\,{n})" for n in numbers)
    lib.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf", f"select='{expression}'",
             "-fps_mode", "passthrough", folder / "grab-%03d.png"])
    grabbed = {n: folder / f"grab-{i + 1:03d}.png" for i, n in enumerate(numbers)}
    out = []
    for k, (item, kind, _, t, _) in enumerate(wanted):
        target = folder / f"{k + 1:02d}-{item.key}-{kind}.png"
        source = grabbed[round(t * spec.FPS)]
        target.write_bytes(source.read_bytes())
        out.append(target)
    for path in grabbed.values():
        path.unlink(missing_ok=True)
    return out


def thumbnail_uri(png: Path, work: Path) -> str:
    small = work / f"{png.stem}.jpg"
    lib.run(["ffmpeg", "-y", "-loglevel", "error", "-i", png, "-vf", "scale=640:-2", "-q:v", "4", small])
    data = base64.b64encode(small.read_bytes()).decode()
    small.unlink()
    return f"data:image/jpeg;base64,{data}"


def contact_sheet(html: str, out: Path, work: Path) -> None:
    job = work / "sheet.html"
    job.write_text(html)
    result = subprocess.run(["node", str(HERE / "storyboard-sheet.mjs"), str(job), str(out)],
                            capture_output=True, text=True)
    if result.returncode:
        fail(f"storyboard-sheet.mjs failed:\n{result.stderr[-1500:]}\nCheck Chrome with: bash {HERE / 'doctor.sh'}")


def serve(out_dir: Path, port: int = 0) -> None:
    """Serves the built storyboard on 127.0.0.1 and saves the user's comments until stopped."""
    if not (out_dir / "index.html").is_file():
        fail(f"no storyboard yet in {out_dir}; build it first: python3 -I {Path(__file__).resolve()}")
    try:
        lib.refuse_symlinks_under(out_dir, "storyboard")
    except lib.UnsafePath as error:
        fail(str(error))
    try:
        server = make_server(out_dir, port)
    except OSError as error:
        fail(f"could not serve on port {port}: {error.strerror}. Leave --port out to use a free one")
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"storyboard: serving {out_dir} at {url}\nPicks and comments save to {out_dir / 'comments.json'}. "
          f"Waiting for the user to press Approve or Send changes (Ctrl-C stops it).", flush=True)
    lib.output(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    if server.decision:
        print(decision_report(out_dir, server.decision), flush=True)


def saved_comments(out_dir: Path) -> dict:
    path = out_dir / "comments.json"
    if path.is_symlink() or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def decision_report(out_dir: Path, decision: str) -> str:
    """What the agent reads when the server stops: the decision, the picks and every comment."""
    saved = saved_comments(out_dir)
    choices = read_choices(saved)
    lines = [f"DECISION {decision}", *(f"PICK {name}: {value}" for name, value in choices.items())]
    skip = {"decision", "updated", *CHOICE_KEYS}
    lines += [f"COMMENT {key}: {' '.join(str(text).split())}" for key, text in saved.items() if key not in skip]
    lines.append("Next: storyboard.py --apply writes the picked look, colours and music into demo.json. "
                 + ("Then apply the comments and build the preview again." if decision == "changes"
                    else "Then carry on with the next step."))
    return "\n".join(lines)


def apply_saved(cfg_path: Path) -> None:
    """--apply: the picked look, colour tone and music from storyboard/comments.json into demo.json
    (a picked music file is copied to music/bed.<ext> in the demo folder)."""
    demo_dir = cfg_path.parent
    cfg = lib.load_config(cfg_path, "demo", TOOL)
    choices = read_choices(saved_comments(demo_dir / "storyboard"))
    own = own_music(demo_dir / "storyboard")
    updated, notes = apply_choices(cfg, choices, {i for i, _, _ in available(demo_dir)}, own)
    errors = lib.validate(updated, "demo")
    if errors:
        fail("the picks would make demo.json invalid:\n  " + "\n  ".join(errors))
    source = music_source(choices["music"], own)
    if source:
        try:
            target = lib.safe_join(demo_dir, updated["voice"]["music"], "voice.music")
        except lib.UnsafePath as error:
            fail(str(error))
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(source, target)
    if updated != cfg:
        temp = cfg_path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(updated, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temp.replace(cfg_path)
    print("\n".join([*notes, f"{cfg_path.name}: {'updated' if updated != cfg else 'unchanged'}"]), flush=True)


def sample_config(cfg: dict, template_id: str, with_card: bool) -> dict:
    """A two-item cut for one look sample: the first title card (when the look has titles) and the
    scene that shows the most, the first with a zoom, else the first."""
    scenes = [i for i in cfg["sequence"] if "scene" in i]
    scene = next((i for i in scenes if i.get("zooms")), scenes[0])
    scene = {k: v for k, v in scene.items() if k != "wide"}  # alone in its window: it opens wide
    cards = [i for i in cfg["sequence"] if "card" in i and i.get("kind", "section") != "end"][:1] if with_card else []
    sample = {k: v for k, v in cfg.items() if k != "outro_clip"}  # a look sample shows the look, not the ending
    return {**sample, "template": template_id, "sequence": [*cards, scene]}


def sample_key(sample: dict, template_file: Path, demo_dir: Path) -> str:
    """Changes when the sample would draw differently: its plan, the template, or the scene's picture."""
    scene = sample["sequence"][-1]
    pictures = [take_path(demo_dir, scene), scout_picture(demo_dir, scene["stem"])]
    stamps = [(str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in pictures if p and p.is_file()]
    blob = json.dumps([SAMPLE_VERSION, sample, template_file.read_text(), stamps], sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def draw_sample(cfg_path: Path, template_id: str) -> None:
    """--sample <id> (run by the build, one look per process since a look swaps the engine's
    constants): storyboard/looks/<id>-1.png and -2.png, this demo drawn in that look."""
    cfg = lib.load_config(cfg_path, "demo", TOOL)
    demo_dir = cfg_path.parent
    looks_dir, work = demo_dir / "storyboard" / "looks", demo_dir / "storyboard" / ".look-work"
    template = find(template_id, demo_dir)
    sample = sample_config(cfg, template_id, template.look.get("end", {}).get("kind") != "none")
    if work.exists():
        lib.safe_rmtree(demo_dir, work, "storyboard/.look-work")
    (work / "frames").mkdir(parents=True)
    _, frames, _, _ = draw(sample, demo_dir, work, work / "frames")
    cards = [f for f in frames if f.kind == "card"][:1]
    shots = [f for f in frames if isinstance(f.item, Shot)]
    chosen = [*cards, shots[-1]] if cards else [shots[0], shots[-1]]
    for n, frame in enumerate(chosen[:2], 1):
        lib.run(["ffmpeg", "-y", "-loglevel", "error", "-i", frame.png, "-vf", f"scale={SAMPLE_WIDTH}:-2:flags=lanczos",
                 looks_dir / f"{template_id}-{n}.png"])
    (looks_dir / f"{template_id}.key").write_text(sample_key(sample, template.folder / "template.json", demo_dir))
    lib.safe_rmtree(demo_dir, work, "storyboard/.look-work")


def suggested_look(demo_dir: Path) -> str:
    """The look templates.py would suggest from BRIEF.md's "Look traits" line, or "" without one."""
    brief = demo_dir / "BRIEF.md"
    if brief.is_symlink() or not brief.is_file():
        return ""
    line = next((row for row in brief.read_text(errors="replace").splitlines() if "look traits" in row.lower()), "")
    traits = line.split(":", 1)[-1].strip(" *")
    if not traits or traits.startswith("<"):
        return ""
    try:
        return load_script("templates.py").suggest("look", traits, demo_dir)["id"]
    except (StopIteration, KeyError, TemplateError):
        return ""


def look_options(cfg: dict, cfg_path: Path, current: str, samples: bool) -> tuple[LookOption, ...]:
    """Every look template there is, each with two pictures of this demo in it. A sample is redrawn
    only when its plan, template or picture changed; one that fails is listed without pictures."""
    demo_dir = cfg_path.parent
    looks_dir = demo_dir / "storyboard" / "looks"
    looks_dir.mkdir(parents=True, exist_ok=True)
    suggested, out = suggested_look(demo_dir), []
    for template_id, _, _ in available(demo_dir):
        try:
            template = find(template_id, demo_dir)
        except TemplateError as error:
            print(f"WARN look {template_id} skipped: {str(error).splitlines()[0]}", flush=True)
            continue
        sample = sample_config(cfg, template_id, template.look.get("end", {}).get("kind") != "none")
        key_file = looks_dir / f"{template_id}.key"
        fresh = key_file.is_file() and key_file.read_text() == sample_key(sample, template.folder / "template.json", demo_dir)
        if samples and not fresh:
            print(f"PROGRESS look {template_id}", flush=True)
            result = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--sample", template_id,
                                     str(cfg_path)], capture_output=True, text=True)
            if result.returncode:
                print(f"WARN look {template_id}: no sample ({(result.stderr or result.stdout).strip()[-300:]})", flush=True)
        pictures = tuple(p for p in (looks_dir / f"{template_id}-{n}.png" for n in (1, 2)) if p.is_file())
        out.append(LookOption(template.id, template.name, template.description, pictures,
                              current=template.id == current, suggested=template.id == suggested))
    return tuple(out)


def read_notes(demo_dir: Path) -> str:
    notes = demo_dir / "storyboard" / "notes.txt"
    return notes.read_text(errors="replace")[:4000] if notes.is_file() and not notes.is_symlink() else ""


def draw(cfg: dict, demo_dir: Path, work: Path, frames_dir: Path, config_name: str = "demo.json"):
    """(plan, frames, picture sources, look facts): the cut composed at draft speed, its stills kept."""
    draft_speed()
    keynote = load_build_keynote()
    template_id, _, brand_cfg = keynote.resolve_look(cfg, demo_dir)
    spec.ZOOM_BLUR = False  # after the look is applied: a still must never catch motion blur
    try:
        brand = load_brand(brand_cfg)
        check_font_files(brand, demo_dir)
        raw, sources = prepare_takes(cfg, demo_dir, work)
        plan = build_plan(cfg, raw, keynote.probe, lambda text, number: measure_line(demo_dir, cfg, text, number))
        clip = outro_clips.load(cfg, demo_dir)
    except (PlanError, outro_clips.OutroClipError, lib.UnsafePath) as error:
        fail(f"{error}\nFix {config_name}, then run: python3 -I {Path(__file__).resolve()} {config_name}")
    render = work / "keynote"
    render.mkdir()
    bg_dir, overlays, windows, fonts, _ = keynote.render_graphics(plan, brand, cfg, demo_dir, render)
    video = work / "composite.mkv"
    composite(plan, windows, render, bg_dir, overlays, video)
    wanted = wanted_frames(plan)
    pngs = grab(video, wanted, frames_dir)
    video.unlink()
    frames = [Frame(item, kind, caption, t, png, marks) for (item, kind, caption, t, marks), png in zip(wanted, pngs)]
    if clip and plan.items:  # the demo's own outro, shown as it is: nothing of the engine's is drawn on it
        last = plan.items[-1]
        png = frames_dir / f"{len(frames) + 1:02d}-{last.key}-outro.png"
        outro_clips.still(clip, png)
        frames.append(Frame(last, "outro", f"Your own outro clip ({clip.seconds:.1f} s), played exactly as given",
                            plan.seconds + clip.seconds, png))
    look = {"template": template_id or "house", "font": brand.font, "title_font": title_family(brand),
            "painted": fonts, "accent": brand.accent, "seconds": plan.seconds, "title": cfg["title"],
            "built": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return plan, frames, sources, look


def main() -> None:
    parser = argparse.ArgumentParser(prog="storyboard.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("config", nargs="?", default="demo.json")
    parser.add_argument("--serve", action="store_true",
                        help="serve the built preview on 127.0.0.1, save picks and comments to "
                             "storyboard/comments.json, and stop when the user approves or sends changes")
    parser.add_argument("--port", type=int, default=0, help="--serve: the port (default: a free one)")
    parser.add_argument("--apply", action="store_true",
                        help="write the picked look and colours from storyboard/comments.json into demo.json")
    parser.add_argument("--no-looks", action="store_true", help="do not draw the look samples (faster)")
    parser.add_argument("--sample", metavar="LOOK", help=argparse.SUPPRESS)
    args = parser.parse_args()
    cfg_path = Path(args.config).resolve()
    if args.serve:
        return serve(cfg_path.parent / "storyboard", args.port)
    if args.apply:
        return apply_saved(cfg_path)
    lib.require("ffmpeg", "ffprobe", "node")
    if args.sample:
        return draw_sample(cfg_path, args.sample)
    cfg = lib.load_config(cfg_path, "demo", TOOL)
    demo_dir = cfg_path.parent
    out_dir, work = demo_dir / "storyboard", demo_dir / "storyboard" / ".work"
    try:
        lib.refuse_symlinks_under(out_dir, "storyboard")
        lib.refuse_symlinks_under(demo_dir / "recordings" / "voice-cache", "recordings/voice-cache")
    except lib.UnsafePath as error:
        fail(str(error))
    if work.exists():
        lib.safe_rmtree(demo_dir, work, "storyboard/.work")
    if (out_dir / "frames").exists():
        lib.safe_rmtree(demo_dir, out_dir / "frames", "storyboard/frames")
    (out_dir / "frames").mkdir(parents=True)
    work.mkdir()
    plan, frames, sources, look = draw(cfg, demo_dir, work, out_dir / "frames", args.config)
    for warning in plan.warnings:
        print(f"WARN {warning}", flush=True)
    options = Options(looks=look_options(cfg, cfg_path, look["template"], not args.no_looks), notes=read_notes(demo_dir),
                      recorded=bool(sources) and all(v == "the raw take" for v in sources.values()))
    index = out_dir / "index.html"
    index.write_text(page(cfg, plan, frames, sources, look, lambda png: f"{png.parent.name}/{png.name}", options=options))
    sheet = out_dir / "storyboard.png"
    contact_sheet(page(cfg, plan, frames, sources, look, lambda png: thumbnail_uri(png, work), sheet=True), sheet, work)
    lib.safe_rmtree(demo_dir, work, "storyboard/.work")
    print(f"storyboard: {len([i for i in plan.items if isinstance(i, Shot)])} scene(s), {plan.seconds:.1f}s, "
          f"{len(frames)} frame(s), {len(options.looks)} look(s)\n{index}\n{sheet}\n"
          f"Show it and wait for the decision: python3 -I {Path(__file__).resolve()} --serve {args.config}")
    lib.output(index)


if __name__ == "__main__":
    main()
