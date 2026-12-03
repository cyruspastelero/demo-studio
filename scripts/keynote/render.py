"""Chrome renders the graphics: background keyframes, the window card and mask, and every unique
overlay frame. Each PNG is named by a hash of what it shows, so a rebuild only renders what changed.
The per-frame sequences ffmpeg reads are hard links to those PNGs (no copies, no symlinks)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import demolib as lib

from . import spec
from .brand import Brand, is_demo_font
from .window import canvas_size

SCRIPTS = Path(__file__).resolve().parent.parent
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".svg": "image/svg+xml"}
ROLE_GREY = "#7A8089"  # C3: role text in a person pill


class RenderError(RuntimeError):
    pass


def image_uri(demo_dir: Path, value: str, field: str) -> str:
    """A data: URI for an image named in demo.json; the path must stay inside the demo folder."""
    path = lib.safe_join(demo_dir, value, field)
    mime = IMAGE_TYPES.get(path.suffix.lower())
    if not mime:
        raise lib.UnsafePath(f"{field}: {value} must be a {', '.join(IMAGE_TYPES)} image")
    if not path.is_file():
        raise lib.UnsafePath(f"{field}: image not found: {value}")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def card_styles(has_logo: bool) -> dict:
    """Type sizes (T2, T5, T6) and vertical positions per card kind, for the page."""
    title_y = 560 if has_logo else 500
    return {
        "hero": {**_type(spec.HERO, spec.SUBTITLE), "titleY": 540, "subY": 578},
        "section": {**_type(spec.HERO, spec.SUBTITLE), "titleY": 540, "subY": 660},
        "end": {**_type(spec.END_TITLE, spec.TAGLINE), "titleY": title_y, "subY": title_y + 100},
    }


def _type(title: dict, sub: dict) -> dict:
    return {"size": title["size"], "tracking": title["tracking"], "subSize": sub["size"], "subTracking": sub["tracking"]}


def page_look() -> dict:
    """Geometry the page draws with (C1, C2, C5, H1 to H3, T2), from spec, so a look template reaches it.
    keynote-render.mjs checks every value is a finite number before it goes into CSS."""
    return {"pill": {"centerY": spec.PILL_CENTER[1], "height": spec.PILL_HEIGHT, "radius": spec.PILL_RADIUS,
                     "fontSize": spec.PILL_FONT_SIZE, "ink": 1 if spec.PILL_STYLE == "ink" else 0},
            "box": {"stroke": spec.HIGHLIGHT_STROKE, "radius": spec.HIGHLIGHT_RADIUS, "fill": spec.HIGHLIGHT_FILL_ALPHA,
                    "halo": spec.HIGHLIGHT_HALO_ALPHA, "haloWidth": spec.HIGHLIGHT_HALO},
            "title": {"weight": spec.TITLE_WEIGHT, "left": 1 if spec.TITLE_ALIGN == "left" else 0}}


def title_family(brand: Brand) -> str:
    """The font key title cards use: brand.title_font; else the product's own font file when brand.font
    is one (it wins over a look's title font); else the look's title.font, else brand.font."""
    if brand.title_font:
        return brand.title_font
    if is_demo_font(brand.font):
        return brand.font
    return spec.TITLE_FONT or brand.font


def font_job(brand: Brand) -> dict:
    """Which files the page loads as 'DS Text' (pills, captions) and 'DS Display' (titles, end card):
    bundled names from assets/fonts, or `*_demo` ids of the demo's own font files (fonts.mjs checks them)."""
    text, title = brand.font, title_family(brand)
    job = {"text_demo": text} if is_demo_font(text) else {"text": spec.FONTS[text]["text"]}
    if is_demo_font(title):
        return {**job, "display_demo": title, "display": {}}
    # Display faces exist only for some weights; any other weight uses the variable text face.
    display = {str(k): v for k, v in spec.FONTS[title]["display"].items()}
    if str(spec.TITLE_WEIGHT) not in display:
        display = {}
    return {**job, "display": display, "display_text": spec.FONTS[title]["text"]}


def demo_fonts(brand: Brand, text_fonts: tuple[str, ...]) -> list[str]:
    """Every font file from the demo's fonts/ folder this render loads."""
    return sorted({f for f in (*text_fonts, brand.font, title_family(brand)) if is_demo_font(f)})


def state_key(state: dict, salt: str) -> str:
    return hashlib.sha1((salt + json.dumps(state, sort_keys=True, separators=(",", ":"))).encode()).hexdigest()[:20]


def window_statics() -> list[dict]:
    rest = spec.WINDOW_REST
    # The card carries only the shadow: an outer box-shadow is not painted under its own box, and the
    # footage fills the box, so a transparent fill leaves no light fringe at the rounded corners.
    card = {"window": {"x": spec.CANVAS_PAD_SIDE, "y": spec.CANVAS_PAD_TOP, "w": rest.w, "h": rest.h,
                       "radius": spec.WINDOW_RADIUS, "fill": "transparent", "shadow": spec.WINDOW_SHADOW}}
    mask = {"window": {"x": 0, "y": 0, "w": rest.w, "h": rest.h, "radius": spec.WINDOW_RADIUS, "fill": "#FFFFFF"}}
    return [{"name": "window-card.png", "state": card, "size": list(canvas_size())},
            {"name": "window-mask.png", "state": mask, "size": [int(rest.w), int(rest.h)]}]


class Renderer:
    """Collects unique states, renders the missing ones in one Chrome session, links sequences."""

    def __init__(self, work: Path, brand: Brand, images: dict[str, str], has_logo: bool,
                 demo_dir: Path | None = None, text_fonts: tuple[str, ...] = ()):
        self.work = work
        self.demo_dir = demo_dir
        self.text_fonts = text_fonts  # fonts picked for single pills in the editor
        self.cache = work / "png"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.brand = brand
        self.images = images
        self.styles = card_styles(has_logo)
        # The cache key covers everything a PNG depends on: brand, images, layout and the renderer's
        # own code, so an engine update never reuses a picture drawn by an older page.
        code = "".join((SCRIPTS / name).read_text() for name in ("keynote-page.mjs", "keynote-render.mjs"))
        fonts = "".join(sorted(f"{f.name}:{f.stat().st_size}"
                               for f in (SCRIPTS.parent / "assets" / "fonts").glob("*.woff2")))
        # A demo font (the brand's, or one picked for a pill): its bytes, so replacing the file redraws.
        fonts += "".join(f"{fid}:{hashlib.sha1((demo_dir / fid).read_bytes()).hexdigest()}"
                         for fid in demo_fonts(brand, text_fonts) if demo_dir and (demo_dir / fid).is_file())
        self.look = page_look()
        salt = json.dumps([brand.__dict__, sorted(images.items()), self.styles, code, fonts, self.look,
                           title_family(brand)],
                          sort_keys=True, default=str)
        self.salt = hashlib.sha1(salt.encode()).hexdigest()
        self.pending: dict[str, dict] = {}
        self.custom: list[str] = []  # painted families that came from a loaded font file, not the system
        self.title_cap: float | None = None  # the title font's cap height / size, measured in Chrome (T2)

    def add(self, state: dict, size: tuple[int, int] = (spec.FRAME_W, spec.FRAME_H)) -> str:
        key = state_key({"s": state, "z": list(size)}, self.salt)
        if not (self.cache / f"{key}.png").exists():
            self.pending[key] = {"path": f"png/{key}.png", "state": state, "size": list(size)}
        return key

    def job(self, kind: str, font_probe: dict | None) -> dict:
        b = self.brand
        groups = {"backgrounds": [], "static": [], "frames": []}
        for entry in self.pending.values():
            target = "backgrounds" if "background" in entry["state"] else (
                "static" if "window" in entry["state"] else "frames")
            groups[target].append(entry)
        return {"out_dir": str(self.work), "kind": kind,
                "demo_dir": str(self.demo_dir or ""), "text_fonts": list(self.text_fonts),
                "font": font_job(b),
                "look": self.look,
                "colors": {"ink": b.ink, "secondary": b.secondary, "accent": b.accent, "role": ROLE_GREY,
                           "pill": b.pill_text, "highlight": b.highlight,
                           "dark": b.dark, "sweep": list(b.sweep), "skew": spec.SWEEP_SKEW},
                "images": self.images, "styles": self.styles, "font_probe": font_probe, **groups}

    def run(self, font_probe: dict | None) -> list[str]:
        """Renders what is pending; returns the font families Chrome painted (when probed)."""
        if not self.pending and not font_probe:
            return []
        job_path = self.work / "render-job.json"
        job_path.write_text(json.dumps(self.job("keynote", font_probe)))
        print(f"render: {len(self.pending)} new image(s) with headless Chrome", flush=True)
        fonts: list[str] = []
        # stderr goes to a file, not a pipe: a child that fills a stderr pipe nobody reads would block.
        with tempfile.TemporaryFile() as errors:
            proc = subprocess.Popen(["node", str(SCRIPTS / "keynote-render.mjs"), str(job_path)],
                                    stdout=subprocess.PIPE, stderr=errors, text=True)
            for line in proc.stdout:
                line = line.strip()
                if line.startswith("PROGRESS"):
                    print(line, flush=True)
                elif line.startswith("FONTS "):
                    fonts = sorted({str(f) for f in json.loads(line[6:])})
                elif line.startswith("CUSTOM "):
                    self.custom = sorted({str(f) for f in json.loads(line[7:])})
                elif line.startswith("CAP "):
                    cap = json.loads(line[4:])
                    self.title_cap = float(cap) if isinstance(cap, (int, float)) and 0.3 < cap < 1 else None
            code = proc.wait()
            errors.seek(max(0, errors.seek(0, os.SEEK_END) - 6000))
            stderr = errors.read().decode(errors="replace")
        if code:
            raise RenderError(f"keynote-render.mjs failed:\n{stderr[-1500:]}\nCheck Chrome with: bash "
                              f"{SCRIPTS / 'doctor.sh'}")
        job_path.unlink(missing_ok=True)
        self.pending = {}
        return fonts

    def png(self, key: str) -> Path:
        return self.cache / f"{key}.png"

    def link_sequence(self, folder: str, keys: list[str], pattern: str) -> Path:
        """folder/pattern % i -> hard link to the cached PNG of keys[i]. Returns the folder."""
        target = self.work / folder
        if target.exists():
            lib.safe_rmtree(self.work, target, f".keynote/{folder}")
        target.mkdir()
        for i, key in enumerate(keys):
            os.link(self.png(key), target / (pattern % i))
        return target

    def prune(self, keep: set[str]) -> None:
        """Deletes cached PNGs no longer used, so the cache does not grow without end."""
        for path in self.cache.glob("*.png"):
            if path.stem not in keep and not path.is_symlink():
                path.unlink()


def check_fonts(painted: list[str], brand: Brand, custom: list[str] | None = None) -> None:
    own = demo_fonts(brand, ())
    if own:  # the product's own font: every painted family must come from a loaded file, none from the system
        stray = [name for name in painted if name not in (custom or [])]
        if painted and stray:
            sys.exit(f"build-keynote: Chrome painted {stray} from the system, not {', '.join(own)}. Check the "
                     "file is a real font (open it in Font Book) and run again.")
        if painted:
            print(f"fonts: painted {', '.join(painted)} (the product's own {', '.join(own)})", flush=True)
        return
    families = {spec.FONTS[brand.font]["family"], spec.FONTS[title_family(brand)]["family"]}
    family = " and ".join(sorted(families))
    if painted and not all(any(f in name for f in families) for name in painted):
        sys.exit(f"build-keynote: Chrome painted {painted}, not the bundled {family}. Check assets/fonts/ "
                 "is complete (git checkout assets/fonts) and run again.")
    if painted:
        print(f"fonts: painted {', '.join(painted)} (bundled {family})", flush=True)
