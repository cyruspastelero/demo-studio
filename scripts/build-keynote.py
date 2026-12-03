#!/usr/bin/env python3
"""Keynote cut from demo.json, built to docs/quality-bar.md: the product in one large rounded
window cropped to the UI that matters, rising in once and staying put while clips cut inside it;
zooms inside the window (1.5x, ease-out quint); highlight boxes glued to the UI; dark caption pills
on the window; word-by-word title cards in bundled Inter; a timed end card, or the demo's own outro clip
played exactly as given (demo.json `outro_clip`); one flat background. Video only: run narrate.py next for voice and music.

A look template (demo.json `"template": "<id>"`, docs/templates.md) swaps in its measured look
under demo.json's own brand; without one the house look in keynote/spec.py is used.

Usage (from the demo dir): build-keynote.py [demo.json] [--strict]
  --strict   treat quality-bar warnings (shot too long, pill too long, no accent word, a highlight over
             a take that scrolls under it...) as errors
Needs: recordings/raw/<stem>-t<take>.mp4, ffmpeg, node with playwright-core and Chrome.
Output: recordings/exports/<slug>-keynote-cut.mp4 (1920x1080, 30 fps, H.264 High, BT.709, 2 s GOP)
plus <slug>-keynote-cut.timing.json (narrate.py reads it) and <slug>-keynote-cut.plan.json (where
every window, zoom, pill, box and card is; check-cut.py reads it). Prints PROGRESS and OUTPUT lines.
Rebuilds are incremental: graphics are cached by content in recordings/exports/.keynote/png/.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # demolib, keynote/ and narration/ sit next to this file

import demolib as lib  # noqa: E402
from keynote import look as looks  # noqa: E402
from keynote import spec  # noqa: E402
from keynote import measure  # noqa: E402
from keynote import outro_clip as outro_clips  # noqa: E402
from keynote.templates import TemplateError, find as find_template  # noqa: E402
from keynote.brand import background_keyframes, check_font_files, load_brand  # noqa: E402
from keynote.compose import composite, encode  # noqa: E402
from keynote.model import Card, PlanError, is_tight  # noqa: E402
from keynote.motion import highlight_warnings  # noqa: E402
from keynote.overlay import OverlayTimeline, pill_state, title_card_state  # noqa: E402
from keynote.render import Renderer, RenderError, check_fonts, image_uri, window_statics  # noqa: E402
from keynote.timeline import build_plan  # noqa: E402
from keynote.voice_sync import measure_line, sync_end_card  # noqa: E402
from keynote.window import run_frames  # noqa: E402

TOOL = "build-keynote"


def fail(message: str) -> None:
    sys.exit(f"{TOOL}: {message}")


def refuse_linked_outputs(demo_dir: Path) -> None:
    """recordings/, recordings/exports/ and recordings/voice-cache/ must be real folders with no
    symlinks under them (the build writes the cut, its sidecars, .keynote/ and the end card's `say`
    line there). Raises lib.UnsafePath."""
    rec = demo_dir / "recordings"
    if rec.is_symlink():
        raise lib.UnsafePath(f"recordings: {rec} is a symlink; refusing to write through it")
    lib.refuse_symlinks_under(rec / "exports", "recordings/exports")
    lib.refuse_symlinks_under(rec / "voice-cache", "recordings/voice-cache")  # the end card may render `say` there


def probe(path: Path) -> tuple[float, tuple[int, int]]:
    return lib.duration(path), lib.probe_size(path)


def collect_images(cfg: dict, demo_dir: Path, plan) -> dict[str, str]:
    images = {}
    try:
        if cfg.get("logo"):
            images["logo"] = image_uri(demo_dir, cfg["logo"], "logo")
        dark = cfg.get("brand", {}).get("logo_on_dark")
        if dark:
            images["logo-dark"] = image_uri(demo_dir, dark, "brand.logo_on_dark")
        for callout in plan.callouts:
            if callout.avatar and callout.avatar not in images:
                images[callout.avatar] = image_uri(demo_dir, callout.avatar, "callouts[].avatar")
    except lib.UnsafePath as error:
        fail(f"{error}. Put the image inside the demo folder and use a relative path.")
    return images


def font_probe(plan) -> dict:
    from keynote.model import Callout
    card = next((c for c in plan.cards), None)
    state = {"pill": pill_state(Callout(0, 3, "statement", "Probe text"), 1.0)}
    if card:
        state["card"] = title_card_state(card, 5.0, 99.0, 0.4)
    return state


def render_graphics(plan, brand, cfg, demo_dir: Path, work: Path) -> tuple[Path, tuple[Path, Path], dict, list[str], dict]:
    images = collect_images(cfg, demo_dir, plan)
    text_fonts = tuple(sorted({c.font for c in plan.callouts if c.font}))
    # With a supplied outro the engine draws no logo of its own: the clip shows it as its owner made it.
    has_logo = "logo" in images and not cfg.get("outro_clip")
    renderer = Renderer(work, brand, images, has_logo=has_logo, demo_dir=demo_dir, text_fonts=text_fonts)
    windows = {n: run_frames(run) for n, run in enumerate(plan.runs)}
    by_frame = {run.start + i: f for n, run in enumerate(plan.runs) for i, f in enumerate(windows[n])}
    end_card = plan.cards[-1] if plan.cards and plan.cards[-1].kind == "end" else None
    timeline = OverlayTimeline(plan, by_frame, cfg["title"], sync_end_card(end_card, demo_dir, cfg),
                               has_logo=has_logo)
    bg_keys = [renderer.add({"background": state}) for state in background_keyframes(brand, plan.seconds)]
    statics = {s["name"]: renderer.add(s["state"], tuple(s["size"])) for s in window_statics()}
    layers = [timeline.layers(f) for f in range(plan.total_frames)]
    under_keys = [renderer.add(under) for under, _ in layers]
    over_keys = [renderer.add(over) for _, over in layers]
    print(f"overlay: {len(set(under_keys) | set(over_keys))} unique frame(s) for {plan.total_frames} frames",
          flush=True)
    try:
        fonts = renderer.run(font_probe(plan))
    except RenderError as error:
        fail(str(error))
    check_fonts(fonts, brand, renderer.custom)
    bg_dir = renderer.link_sequence("seq-bg", bg_keys, "k%04d.png")
    under_dir = renderer.link_sequence("seq-under", under_keys, "f%05d.png")
    over_dir = renderer.link_sequence("seq-over", over_keys, "f%05d.png")
    static_dir = renderer.link_sequence("png-static", list(statics.values()), "static-%d.png")
    for i, name in enumerate(statics):
        (static_dir / f"static-{i}.png").rename(static_dir / name)
    samples = {"background": background_samples(renderer.png, bg_keys, plan), "title_cap": renderer.title_cap}
    renderer.prune(set(bg_keys) | set(under_keys) | set(over_keys) | set(statics.values()))
    return bg_dir, (under_dir, over_dir), windows, fonts, samples


def highlight_sidecar(plan, folder: Path) -> list[dict]:
    """Each box with its rect and how its cut time maps onto the raw take (check-cut.py H8)."""
    out = []
    for h in plan.highlights:
        shot = plan.shots[h.shot]
        out.append({"start": round(h.start, 3), "end": round(h.end, 3), "rect": list(h.rect), "where": h.where,
                    "scene": shot.key, "take": os.path.relpath(shot.source, folder),
                    "take_size": list(shot.source_size), "shot_start": round(shot.start / spec.FPS, 3),
                    "shot_end": round((shot.start + shot.frames) / spec.FPS, 3), "trim_in": shot.trim_in,
                    "speed": shot.speed})
    return out


BG_POINTS = ((40, 40), (960, 40), (1880, 40), (40, 1040), (1880, 1040), (320, 240))  # check-cut.py B3


def background_samples(renderer_png, bg_keys: list[str], plan) -> dict[str, str]:
    """B3 for a template look: the background colours this build drew at the checker's sample points
    and time (the house look is checked against the reference's own measured samples instead)."""
    t = 1.6 if plan.cards and plan.cards[0].start == 0 else 0.0
    k = int(t // spec.BG_KEYFRAME_SECONDS)
    frac = t / spec.BG_KEYFRAME_SECONDS - k
    frames = []
    for key in (bg_keys[k], bg_keys[min(k + 1, len(bg_keys) - 1)]):
        frames.append(measure.grab(renderer_png(key), 0.0))
    out = {}
    for x, y in BG_POINTS:
        a, b = frames[0].px(x, y), frames[1].px(x, y)
        out[f"{x},{y}"] = "#" + "".join(f"{round(p + (q - p) * frac):02X}" for p, q in zip(a, b))
    return out


def resolve_look(cfg: dict, demo_dir: Path) -> tuple[str | None, dict, dict]:
    """(template id or None, effective look, brand dict for load_brand). Applies the look to spec."""
    template_id = cfg.get("template")
    template_look = None
    if template_id:
        try:
            template = find_template(template_id, demo_dir)
        except TemplateError as error:
            fail(str(error))
        template_look = template.look
        print(f"template: {template.id} ({template.where}), using {template.folder / 'template.json'}", flush=True)
    look = looks.effective(template_look)
    looks.apply(look)
    return template_id, look, looks.brand_config(template_look, cfg.get("brand"))


def shot_sidecar(plan, folder: Path) -> list[dict]:
    """How each scene opens (check-cut.py W9): on the whole page, or straight on its crop, and whether
    it says it continues the scene before it in the same window (`"wide": false`). Also the take and
    the crop the window shows, widened to its shape, so check-cut.py W10 can scan the crop's edges."""
    out = []
    for shot in plan.shots:
        entry = {"scene": shot.key, "start": round(shot.start / spec.FPS, 3),
                 "end": round((shot.start + shot.frames) / spec.FPS, 3), "tight": is_tight(shot.crop, shot.source_size),
                 "opens": "wide" if shot.wide else "crop", "continues": shot.continues,
                 "take": os.path.relpath(shot.source, folder), "take_size": list(shot.source_size),
                 "crop": [round(v, 2) for v in shot.crop], "trim_in": shot.trim_in, "speed": shot.speed}
        if shot.wide:
            entry["settled"] = round(shot.start / spec.FPS + shot.settled, 3)
        out.append(entry)
    return out


def take_clicks(source: Path) -> list[float]:
    """Seconds into the take of each click the recorder logged (<take>.clicks.json, written by
    encode-take.sh). Empty for a take recorded before clicks were logged, or one renamed since."""
    sidecar = Path(source).with_suffix(".clicks.json")
    if not sidecar.exists():
        return []
    try:
        data = json.loads(sidecar.read_text())
        return [lib.finite_number(t, f"{sidecar.name}[{n}]", 0, 36000) for n, t in enumerate(data)]
    except (ValueError, TypeError, lib.SidecarError) as error:
        sys.exit(f"build-keynote: {sidecar} is not a list of seconds ({error}); delete it or re-encode the take")


def cut_clicks(plan) -> list[float]:
    """Cut seconds of every recorded click that lands inside a shot's trim, for narrate.py's click sound."""
    out = []
    for shot in plan.shots:
        for t in take_clicks(shot.source):
            if shot.trim_in <= t < shot.trim_out:
                at = shot.start / spec.FPS + (t - shot.trim_in) / shot.speed
                if at < (shot.start + shot.frames) / spec.FPS:
                    out.append(round(at, 3))
    return sorted(out)


def zoom_sidecar(plan, run) -> list[dict]:
    """A run's zooms on the cut's clock. For an inside zoom, also the scene it lands in and the take
    rect the window shows at the peak (check-cut.py Z2-Z3)."""
    base = run.start / spec.FPS
    out = []
    for z in run.zooms:
        entry = {"start": round(base + z.at, 3), "landed": round(base + z.landed, 3),
                 "out": round(base + z.out_start, 3), "end": round(base + z.end, 3), "scale": z.scale}
        landed = run.start + z.landed * spec.FPS
        shot = next((s for s in (plan.shots[i] for i in run.shots) if s.start <= landed < s.start + s.frames), None)
        if shot and shot.inside_zooms:
            entry["scene"] = shot.key
            entry["shows"] = [round(v, 2) for v in shot.crop_at(base + z.landed - shot.start / spec.FPS)]
        out.append(entry)
    return out


def write_sidecars(final: Path, cfg: dict, plan, fonts: list[str], brand, look_info: dict, clip=None) -> Path:
    """timing.json (narrate.py) and plan.json (check-cut.py). `clip`: the supplied outro played after
    the plan's last frame; it counts in the totals and is the cut's narration-free outro."""
    total = round(plan.seconds + (clip.seconds if clip else 0.0), 3)
    supplied = {"outro_clip": outro_clips.sidecar(clip, plan.seconds)} if clip else {}
    items = []
    for n, item in enumerate(plan.items):
        frames = item.frames + (item.outro_frames if isinstance(item, Card) else 0)
        items.append({"index": n, "key": item.key, "start": round(item.start / spec.FPS, 3),
                      "duration": round(frames / spec.FPS, 3)})
    timing = final.with_suffix(".timing.json")
    timing.write_text(json.dumps({"video": final.name, "total": total,
                                  "outro": round(clip.seconds if clip else plan.outro_frames / spec.FPS, 3),
                                  "clicks": cut_clicks(plan), "items": items, **supplied}, indent=2) + "\n")
    runs = []
    for run in plan.runs:
        runs.append({"start": round(run.start / spec.FPS, 3), "end": round(run.end / spec.FPS, 3),
                     "zooms": zoom_sidecar(plan, run),
                     "cuts": [round(plan.shots[s].start / spec.FPS, 3) for s in run.shots[1:]]})
    sidecar = {"video": final.name, "total": total, **supplied, "runs": runs, "shots": shot_sidecar(plan, final.parent),
               "cards": [{"key": c.key, "kind": c.kind, "start": round(c.start / spec.FPS, 3),
                          "end": round((c.start + c.frames) / spec.FPS, 3), "accent": c.accent,
                          "outro": round(c.outro_frames / spec.FPS, 3)} for c in plan.cards],
               "callouts": [{"start": round(c.start, 3), "end": round(c.end, 3), "kind": c.kind, "text": c.text,
                             **({"pos": list(c.pos)} if c.pos else {})}
                            for c in plan.callouts],
               "highlights": highlight_sidecar(plan, final.parent),
               "word_cues": list(plan.word_cues),
               "brand": {"accent": brand.accent, "sweep": list(brand.sweep), "highlight": brand.highlight,
                         "pill": brand.pill_text, "font": brand.font, **({"title_font": brand.title_font} if brand.title_font else {})},
               "fonts": fonts, "warnings": list(plan.warnings), **look_info}
    final.with_suffix(".plan.json").write_text(json.dumps(sidecar, indent=2) + "\n")
    return timing


def card_stills(final: Path, plan, work: Path) -> None:
    """A still of each card at full reveal, for keynote-handoff.py (04-graphics/title-cards)."""
    for card in plan.cards:
        at = (card.start + min(card.frames - 1, card.frames * 0.8)) / spec.FPS
        lib.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.3f}", "-i", final, "-frames:v", "1",
                 work / f"{card.key}.png"])


def main() -> None:
    parser = argparse.ArgumentParser(prog="build-keynote.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("config", nargs="?", default="demo.json")
    parser.add_argument("items", nargs="*", help=argparse.SUPPRESS)  # old per-item rebuild; caching replaces it
    parser.add_argument("--strict", action="store_true", help="fail on quality-bar warnings")
    parser.add_argument("--keep-work", action="store_true", help="keep the frame sequences and intermediate (debugging)")
    args = parser.parse_args()
    lib.require("ffmpeg", "ffprobe", "node")
    cfg_path = Path(args.config).resolve()
    cfg = lib.load_config(cfg_path, "demo", TOOL)
    demo_dir = cfg_path.parent
    rec = demo_dir / "recordings"
    template_id, look, brand_cfg = resolve_look(cfg, demo_dir)
    try:
        brand = load_brand(brand_cfg)
        check_font_files(brand, demo_dir)
        clip = outro_clips.load(cfg, demo_dir)
        plan = build_plan(cfg, rec / "raw", probe, lambda text, number: measure_line(demo_dir, cfg, text, number))
    except (PlanError, outro_clips.OutroClipError, lib.UnsafePath) as error:
        fail(f"{error}\nFix {cfg_path.name}, then run: python3 -I {Path(__file__).resolve()} {args.config}")
    extra = list(highlight_warnings(plan))
    if look["transitions"]["cut"] != "inside-window":
        extra.append(f"template transitions.cut is {look['transitions']['cut']!r}; this engine renders clips cut "
                     "inside the window (W7), so the cut style is recorded but not drawn")
    if look["end"]["kind"] == "none" and plan.cards and plan.cards[-1].kind == "end":
        extra.append("template end.kind is \"none\" but demo.json ends on an end card; drop it or keep it on purpose")
    plan = dataclasses.replace(plan, warnings=plan.warnings + tuple(extra))
    for cue in plan.word_cues:
        print(f"word cue {cue['where']}: '{cue['word']}' at {cue['at']:.2f}s into the scene (estimated: line "
              f"{cue['line']} is {cue['line_seconds']:.2f}s, from {cue['source']})", flush=True)
    for warning in plan.warnings:
        print(f"WARN {warning}", flush=True)
    if args.strict and plan.warnings:
        fail(f"{len(plan.warnings)} quality-bar warning(s) above; fix them or run without --strict")
    work = rec / "exports" / ".keynote"
    try:  # before any folder is made: a planted link must not send the build's writes elsewhere
        refuse_linked_outputs(demo_dir)
    except lib.UnsafePath as error:
        fail(str(error))
    work.mkdir(parents=True, exist_ok=True)
    bg_dir, overlays, windows, fonts, samples = render_graphics(plan, brand, cfg, demo_dir, work)
    final = rec / "exports" / f"{lib.slugify(cfg['title'])}-keynote-cut.mp4"
    intermediate = work / "composite.mkv"
    composite(plan, windows, work, bg_dir, overlays, intermediate)
    joined = intermediate
    if clip:  # the demo's own outro, as given, after the last frame the engine drew
        print(f"outro clip: {clip.value}, {clip.seconds:.1f}s, shown as given"
              + (" over the last frame (it has transparency)" if clip.alpha else ""), flush=True)
        joined = outro_clips.append(clip, intermediate, plan.total_frames, work)
    encode(joined, final, work, plan.total_frames + (clip.frames if clip else 0))
    if not args.keep_work:
        joined.unlink(missing_ok=True)
        intermediate.unlink(missing_ok=True)
        for folder in ("seq-bg", "seq-under", "seq-over"):
            lib.safe_rmtree(work, work / folder, f".keynote/{folder}")
    # The background as drawn: brand_config may have tinted the look's glow to the product accent.
    drawn_look = {**look, "brand": {**look.get("brand", {}), "background": brand_cfg.get("background", {})}}
    look_info = {"look": drawn_look if brand_cfg.get("background") else look,
                 "look_samples": {"background": samples["background"]}}
    if samples["title_cap"]:
        look_info["title_cap"] = samples["title_cap"]
    if template_id:
        look_info["template"] = template_id
    timing = write_sidecars(final, cfg, plan, fonts, brand, look_info, clip)
    card_stills(final, plan, work)
    print(f"{final} ({lib.duration(final):.1f}s)\ntiming: {timing}\n"
          f"Next: narrate it (voice + music):  python3 -I {Path(__file__).resolve().parent / 'narrate.py'} "
          f"{args.config}\nThen check it against the bar:  python3 -I "
          f"{Path(__file__).resolve().parent / 'check-cut.py'} {final.with_name(final.stem + '-narrated.mp4')}")
    if shutil.which("say") is None:
        print("(no macOS say here: narrate with --voice files or ElevenLabs)")
    lib.output(final)


if __name__ == "__main__":
    main()
