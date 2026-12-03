"""A supplied outro (demo.json `outro_clip`): the product's own ending video, played after the cut
exactly as it was made. The engine adds nothing to it and takes nothing away: no crop, no stretch,
no recolour, no overlay, no speed change, no logo of its own. It is only fitted inside the 1920x1080
frame (bars when its shape differs) and brought to the cut's frame rate. A clip with transparency
is laid over the cut's last frame, held still."""
from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass
from pathlib import Path

import demolib as lib

from . import spec

VIDEO_TYPES = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
MAX_SECONDS = 60.0  # the timing sidecar caps an outro at a minute


class OutroClipError(ValueError):
    pass


@dataclass(frozen=True)
class OutroClip:
    path: Path
    value: str                     # as written in demo.json, relative to it
    start: float                   # seconds of the clip skipped at its head
    seconds: float                 # shown length, after `start`
    alpha: bool
    audio: bool
    size: tuple[int, int] = (spec.FRAME_W, spec.FRAME_H)
    bt709: bool = True             # its colours are already the cut's (or untagged, as HD video is)

    @property
    def frames(self) -> int:
        return round(self.seconds * spec.FPS)


def _probe(path: Path) -> tuple[float, bool, tuple[int, int], bool]:
    """(duration, has transparency, size, colours already BT.709) of the clip's first video stream."""
    out = lib.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                   "stream=pix_fmt,width,height,color_space:format=duration", "-of", "json", path], "ffprobe")
    data = json.loads(out)
    streams = data.get("streams") or []
    if not streams:
        raise OutroClipError(f"outro_clip.file: {path.name} has no video")
    pix_fmt = streams[0].get("pix_fmt", "")
    alpha = pix_fmt.startswith(("yuva", "gbra", "rgba", "argb", "bgra", "abgr", "ya"))
    stream = streams[0]
    bt709 = stream.get("color_space", "unknown") in ("bt709", "unknown", "gbr")
    return float(data["format"]["duration"]), alpha, (int(stream["width"]), int(stream["height"])), bt709


def load(cfg: dict, demo_dir: Path) -> OutroClip | None:
    """The supplied outro named in demo.json, checked and measured; None when there is none.
    Raises OutroClipError or lib.UnsafePath."""
    entry = cfg.get("outro_clip")
    if not entry:
        return None
    value = entry["file"]
    path = lib.safe_join(demo_dir, value, "outro_clip.file")
    if path.suffix.lower() not in VIDEO_TYPES:
        raise OutroClipError(f"outro_clip.file: {value} must be a {', '.join(VIDEO_TYPES)} video")
    if not path.is_file():
        raise OutroClipError(f"outro_clip.file: video not found: {value}")
    duration, alpha, size, bt709 = _probe(path)
    start = float(entry.get("start", 0.0))
    seconds = duration - start
    if seconds < 0.5:
        raise OutroClipError(f"outro_clip.start {start:g} leaves {max(seconds, 0):.2f}s of a {duration:.2f}s clip; "
                             "lower it")
    if seconds > MAX_SECONDS:
        raise OutroClipError(f"outro_clip: {seconds:.1f}s is longer than the {MAX_SECONDS:g}s an outro may run")
    return OutroClip(path, value, start, round(seconds * spec.FPS) / spec.FPS, alpha, lib.has_audio(path),
                     size, bt709)


def fit_filter(clip: OutroClip) -> str:
    """Brings the clip to the cut's frame: same picture, fitted inside 1920x1080 without cropping or
    stretching. Nothing here draws on the clip or changes its colours, and a clip that already fits
    the frame is not resampled at all: its pixels pass straight through."""
    w, h = spec.FRAME_W, spec.FRAME_H
    steps = [f"fps={spec.FPS}"]
    factor = min(w / clip.size[0], h / clip.size[1])
    if factor != 1 or not clip.bt709:
        fitted = (w, h) if factor == 1 else (round(clip.size[0] * factor / 2) * 2, round(clip.size[1] * factor / 2) * 2)
        steps.append(f"scale={fitted[0]}:{fitted[1]}:flags=lanczos:out_color_matrix=bt709:out_range=tv")
    steps.append("setsar=1")
    if clip.alpha:
        steps.append("format=rgba")
    if factor != 1 or clip.size != (w, h):
        steps.append(f"pad={w}:{h}:-1:-1:color={'black@0' if clip.alpha else 'black'}")
    return ",".join(steps)


def append(clip: OutroClip, intermediate: Path, cut_frames: int, work: Path) -> Path:
    """Writes the cut followed by the clip to a new lossless intermediate and returns it."""
    out = work / "composite-with-outro.mkv"
    inputs = ["-i", intermediate, "-ss", f"{clip.start:.3f}", "-i", clip.path]
    tags = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv"
    if clip.alpha:
        last = work / "outro-under.png"
        lib.run(["ffmpeg", "-y", "-loglevel", "error", "-i", intermediate, "-vf",
                 f"select=gte(n\\,{cut_frames - 1})", "-frames:v", "1", last])
        inputs += ["-loop", "1", "-framerate", str(spec.FPS), "-i", last]
        graph = (f"[1:v]{fit_filter(clip)}[clip];[2:v][clip]overlay=0:0:format=auto:shortest=1,"
                 f"format=yuv420p,{tags}[outro];")
    else:
        graph = f"[1:v]{fit_filter(clip)},format=yuv420p,{tags}[outro];"
    # Both halves carry the same colour tags. Without that ffmpeg converts the clip to match an untagged
    # cut, and its brightness shifts.
    graph += f"[0:v]{tags}[cut];[cut][outro]concat=n=2:v=1:a=0,trim=end_frame={cut_frames + clip.frames}[out]"
    lib.run_progress(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", graph, "-map", "[out]",
                      "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", out],
                     "outro-clip", cut_frames + clip.frames)
    (work / "outro-under.png").unlink(missing_ok=True)
    return out


def still(clip: OutroClip, out: Path) -> None:
    """The clip's last moment as a picture, for the preview page (transparency shows as black)."""
    lib.run(["ffmpeg", "-y", "-loglevel", "error", "-sseof", "-0.2", "-i", clip.path, "-vf",
             fit_filter(dataclasses.replace(clip, alpha=False)), "-frames:v", "1", out])


def sidecar(clip: OutroClip, cut_seconds: float) -> dict:
    """What narrate.py and check-cut.py need to know about the clip."""
    return {"file": clip.value, "at": round(cut_seconds, 3), "start": clip.start,
            "duration": round(clip.seconds, 3), "audio": clip.audio}
