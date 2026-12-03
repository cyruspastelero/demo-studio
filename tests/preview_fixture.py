"""Writes a preview page for tests/test_preview_page.mjs without rendering anything: the real page
code on a tiny plan, with one-pixel pictures. Usage: python3 -I tests/preview_fixture.py <demo dir>"""
import base64
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from keynote.storyboard_page import Frame, LookOption, Options, page  # noqa: E402
from keynote.timeline import build_plan  # noqa: E402

PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
SEQUENCE = [
    {"card": "intro", "kind": "hero", "title": "Invoices, fast", "subtitle": "Acme"},
    {"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": [500, 100, 900, 460], "voiceover": "Open the inbox."},
    {"card": "end", "title": "Acme", "outro": 3.5},
]


def main() -> None:
    demo = Path(sys.argv[1])
    out = demo / "storyboard"
    (out / "frames").mkdir(parents=True)
    (out / "looks").mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp)
        (raw / "01-a-t1.mp4").write_bytes(b"x")
        plan = build_plan({"title": "Acme", "sequence": SEQUENCE}, raw, lambda path: (12.0, (1920, 1080)))
    frames = []
    for n, item in enumerate(plan.items):
        png = out / "frames" / f"{n:02d}.png"
        png.write_bytes(PIXEL)
        frames.append(Frame(item, "card", "A frame", 1.0, png))
    for look in ("house", "paper"):
        (out / "looks" / f"{look}-1.png").write_bytes(PIXEL)
    looks = tuple(LookOption(i, i.title(), f"The {i} look.", (out / "looks" / f"{i}-1.png",), current=i == "house")
                  for i in ("house", "paper"))
    look = {"template": "house", "font": "inter", "title_font": "inter", "painted": [], "accent": "#0A6FA8",
            "seconds": plan.seconds, "title": "Acme", "built": "2026-12-03T00:00:00+00:00"}
    html = page({"title": "Acme", "sequence": SEQUENCE}, plan, frames, {}, look,
                lambda p: f"{p.parent.name}/{p.name}", options=Options(looks=looks, notes="Create: nothing."))
    (out / "index.html").write_text(html)
    (demo / "demo.json").write_text("{}")


if __name__ == "__main__":
    main()
