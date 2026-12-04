"""Behaviour of the keynote engine (scripts/keynote/): easing, the window and zoom math, pill and
highlight geometry, title timing, plan building from demo.json, and the new schema fields.
Every expected number comes from docs/quality-bar.md. Run: python3 -I tests/test_keynote.py"""

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import demolib as lib  # noqa: E402
from keynote import look as looks, spec  # noqa: E402
from keynote.brand import background_fields, load_brand  # noqa: E402
from keynote.compose import piecewise  # noqa: E402
from keynote.easing import EASE_IN_OUT_CUBIC, EASE_IN_OUT_SINE, EASE_OUT_CUBIC, cubic_bezier  # noqa: E402
from keynote.model import (Callout, Card, PlanError, Run, Shot, Zoom, accent_index, card_kind, fit_crop,  # noqa: E402
                           rest_ui_scale)
from keynote.overlay import box_geometry, box_state, pill_state, title_card_state  # noqa: E402
from keynote.spec import Rect  # noqa: E402
from keynote.timeline import build_plan  # noqa: E402
from keynote.voice_sync import end_card_times, match_times, word_offsets  # noqa: E402
from narration.core import DEFAULT_LEAD_IN  # noqa: E402
from keynote.window import quantize, rise_offset, run_frames, window_rect, zoom_center, zoom_progress  # noqa: E402

FPS = spec.FPS


def run_with(*zooms, frames=600):
    return Run(shots=(0,), start=0, frames=frames, zooms=tuple(zooms), fade_out=False)


def use_style(test: unittest.TestCase, style: str) -> None:
    """Draws zooms in an older style for one test (the house style is `inside`)."""
    house = spec.ZOOM_STYLE
    spec.ZOOM_STYLE = style
    test.addCleanup(setattr, spec, "ZOOM_STYLE", house)


def evaluate(expression: str, t: float) -> float:
    """Evaluates the if(lt(t,..),..) trees compose.piecewise writes, the way ffmpeg would."""
    if not re.fullmatch(r"[0-9a-z(),.\-]+", expression):  # only our own generated if/lt/number trees
        raise ValueError(expression)
    python = expression.replace("if(", "iff(")
    return eval(python, {"__builtins__": {}, "iff": lambda c, a, b: a if c else b,  # noqa: S307
                         "lt": lambda a, b: a < b, "t": t})


class Easing(unittest.TestCase):
    def test_curves_start_at_zero_and_end_at_one(self):
        for ease in (EASE_OUT_CUBIC, EASE_IN_OUT_CUBIC, EASE_IN_OUT_SINE):
            self.assertEqual((ease(0), ease(1)), (0, 1))
            self.assertEqual((ease(-1), ease(2)), (0, 1))

    def test_in_out_curves_are_symmetric(self):
        for ease in (EASE_IN_OUT_CUBIC, EASE_IN_OUT_SINE):
            self.assertAlmostEqual(ease(0.5), 0.5, places=4)
            for x in (0.1, 0.2, 0.3, 0.4):
                self.assertAlmostEqual(ease(x) + ease(1 - x), 1.0, places=4)

    def test_ease_out_cubic_matches_the_css_curve_closely(self):
        for x in (0.1, 0.3, 0.5, 0.7, 0.9):
            self.assertAlmostEqual(EASE_OUT_CUBIC(x), 1 - (1 - x) ** 3, delta=0.02)

    def test_zoom_ease_is_slow_at_both_ends(self):
        self.assertLess(EASE_IN_OUT_SINE(0.1), 0.05)
        self.assertGreater(EASE_IN_OUT_SINE(0.9), 0.95)

    def test_linear_bezier_is_identity(self):
        line = cubic_bezier(0.25, 0.25, 0.75, 0.75)
        for x in (0.13, 0.5, 0.87):
            self.assertAlmostEqual(line(x), x, places=5)


class WindowMotion(unittest.TestCase):
    def test_window_rests_at_the_bar_rectangle_after_the_rise(self):
        self.assertEqual(window_rect(run_with(), 1.0), Rect(40, 28, 1840, 1024))

    def test_rise_starts_below_frame_and_lands_in_0_7_s_mostly_early(self):
        self.assertEqual(window_rect(run_with(), 0).y, spec.ENTRY_FROM_TOP)
        self.assertEqual(rise_offset(spec.ENTRY_SECONDS), 0)
        halfway = rise_offset(spec.ENTRY_SECONDS / 2)
        self.assertLess(halfway, 0.2 * (spec.ENTRY_FROM_TOP - 48))  # ease-out: most travel in the first half

    def reference_window(self):
        """The window style only fits a window that leaves room to grow (a copied look brings its own
        rect, checked by look.problems); these tests use the reference cut's 1560x800."""
        rest = spec.WINDOW_REST
        spec.WINDOW_REST = Rect(180, 100, 1560, 800)
        self.addCleanup(setattr, spec, "WINDOW_REST", rest)

    def test_window_style_zoom_peaks_at_1_15_and_keeps_40_px_clear(self):
        self.reference_window()
        use_style(self, "window")
        for focus in ((180, 100), (1740, 900), (960, 500), (1700, 150)):
            zoom = Zoom(1.0, 1.15, focus, 3.0)
            frame = quantize(window_rect(run_with(zoom), zoom.landed + 0.5))
            self.assertEqual((frame.w, frame.h), (1794, 920))
            self.assertGreaterEqual(frame.x, 40)
            self.assertGreaterEqual(frame.y, 40)
            self.assertLessEqual(frame.x + frame.w, 1880)
            self.assertLessEqual(frame.y + frame.h, 1040)

    def test_window_style_pan_moves_the_centre_at_most_70_px_toward_the_target(self):
        self.reference_window()
        use_style(self, "window")
        zoom = Zoom(1.0, 1.15, (1700, 900), 3.0)
        cx, cy = zoom_center(zoom)
        self.assertLessEqual(((cx - 960) ** 2 + (cy - 500) ** 2) ** 0.5, 70.001)
        self.assertGreater(cx, 960)
        self.assertGreater(cy, 500)

    def test_zoom_moves_take_0_8_s_and_cover_most_of_the_way_early(self):
        zoom = Zoom(1.0, 1.8, (960, 500), 3.0)
        self.assertEqual(zoom_progress(zoom, 0.99), 0)
        self.assertGreater(zoom_progress(zoom, 1.0 + 0.8 / 3), 0.85)  # fast off the mark
        self.assertLess(zoom_progress(zoom, 1.0 + 0.6), 0.999)        # still settling late in the move
        self.assertEqual(zoom_progress(zoom, 1.8), 1)
        self.assertLess(zoom_progress(zoom, zoom.out_start + 0.8 / 3), 0.15)  # zooms back out just as fast
        self.assertEqual(zoom_progress(zoom, zoom.end), 0)

    def test_camera_zoom_pushes_deep_and_keeps_the_focus_on_screen(self):
        use_style(self, "camera")
        for focus in ((300, 200), (1700, 850), (960, 500)):
            zoom = Zoom(1.0, 1.8, focus, 3.0)
            frame = quantize(window_rect(run_with(zoom), zoom.landed + 0.5))
            self.assertEqual((frame.w, frame.h), (3312, 1843))
            fx = frame.x + (focus[0] - 96) * 1.8
            fy = frame.y + (focus[1] - 48) * 1.8
            self.assertTrue(0 <= fx <= 1920 and 0 <= fy <= 1080, (focus, frame))
            # at most a ZOOM_CAMERA_MARGIN sliver of background shows past the window edge
            self.assertLessEqual(frame.x, 40 * 1.8 + 1)
            self.assertGreaterEqual(frame.x + frame.w, 1920 - 40 * 1.8 - 1)

    def test_camera_zoom_at_rest_and_at_full_zoom_match_the_ends_of_the_move(self):
        use_style(self, "camera")
        zoom = Zoom(1.0, 1.8, (1200, 400), 3.0)
        self.assertEqual(window_rect(run_with(zoom), 0.99), Rect(40, 28, 1840, 1024))
        self.assertEqual(window_rect(run_with(zoom), zoom.end), Rect(40, 28, 1840, 1024))

    def test_whole_window_scales_including_its_canvas(self):
        self.reference_window()
        use_style(self, "window")
        zoom = Zoom(1.0, 1.15, (960, 500), 3.0)
        frames = run_frames(run_with(zoom, frames=200))
        widths = {f.w for f in frames}
        self.assertIn(1560, widths)
        self.assertIn(1794, widths)
        peak = max(frames, key=lambda f: f.w)
        self.assertAlmostEqual(peak.canvas_w / peak.w, frames[-1].canvas_w / frames[-1].w, places=2)


class Geometry(unittest.TestCase):
    def test_crop_is_widened_to_the_window_shape_and_kept_inside(self):
        crop = fit_crop(Rect(540, 150, 840, 300), (1920, 1080))
        self.assertAlmostEqual(crop.w / crop.h, spec.WINDOW_ASPECT, places=2)
        self.assertGreaterEqual(crop.y, 0)
        edge = fit_crop(Rect(1800, 900, 120, 180), (1920, 1080))
        self.assertLessEqual(edge.x + edge.w, 1920.01)
        self.assertLessEqual(edge.y + edge.h, 1080.01)

    def test_highlight_box_maps_through_the_window_and_is_padded(self):
        crop = Rect(540, 150, 840, 430.77)
        frame = quantize(Rect(180, 100, 1560, 800))
        box = box_geometry(Rect(673, 366, 268, 32), crop, frame)
        k = 1560 / 840
        self.assertAlmostEqual(box.x, 180 + (673 - 540) * k - 15, places=3)
        self.assertAlmostEqual(box.y, 100 + (366 - 150) * k - 9, places=3)
        self.assertAlmostEqual(box.w, 268 * k + 30, places=3)
        self.assertAlmostEqual(box.h, 32 * k + 18, places=3)

    def test_highlight_box_moves_with_a_zooming_window(self):
        use_style(self, "window")
        crop = Rect(540, 150, 840, 430.77)
        zoom = Zoom(1.0, 1.15, (960, 500), 3.0)
        run = run_with(zoom)
        at_rest = box_geometry(Rect(673, 366, 268, 32), crop, quantize(window_rect(run, 0.9)))
        zoomed = box_geometry(Rect(673, 366, 268, 32), crop, quantize(window_rect(run, zoom.landed + 1)))
        self.assertGreater(zoomed.w, at_rest.w)

    def test_pill_constants_match_the_bar(self):
        self.assertEqual(spec.PILL_CENTER, (960, 984))
        # C1: the caption sits on the window, clear of its bottom edge, not in a band of empty background
        self.assertLessEqual(spec.PILL_CENTER[1] + spec.PILL_HEIGHT / 2 + 20, spec.WINDOW_REST.bottom)
        self.assertGreater(spec.PILL_CENTER[1] - spec.PILL_HEIGHT / 2, spec.WINDOW_REST.y + spec.WINDOW_REST.h / 2)
        self.assertEqual(spec.PILL_HEIGHT, 68)
        self.assertEqual(spec.PILL_AVATAR, 50)
        self.assertEqual((spec.PILL_FONT_SIZE, spec.PILL_FONT_WEIGHT), (30, 500))
        # The page draws pill and box geometry from the job's look (a template may change it); the
        # house values reach it through render.page_look() and are the page's own fallback too.
        from keynote.render import page_look
        self.assertEqual(page_look(), {"pill": {"centerY": 984, "height": 68, "radius": 16, "fontSize": 30, "ink": 1},
                                       "box": {"stroke": 3, "radius": 12, "fill": 0.07, "halo": 0.10, "haloWidth": 6},
                                       "title": {"weight": 500, "left": 1}})
        page = (REPO / "scripts" / "keynote-page.mjs").read_text()
        for snippet in ("top: ${k.pill.centerY - k.pill.height / 2}px", "height: ${k.pill.height}px",
                        "padding: 9px 30px 9px 9px", "padding: 16px 32px",
                        "font-size: ${k.pill.fontSize}px; font-weight: 500; letter-spacing: -0.3px",
                        "width: 50px; height: 50px",
                        "border: ${k.box.stroke}px solid ${c.highlight}; border-radius: ${k.box.radius}px",
                        "background: ${rgba(c.highlight, k.box.fill)}; box-shadow: 0 0 0 ${k.box.haloWidth}px",
                        "pill: { centerY: 984, height: 68, radius: 16, fontSize: 30, ink: 1 }",
                        "box: { stroke: 3, radius: 12, fill: 0.07, halo: 0.1, haloWidth: 6 }"):
            self.assertIn(snippet, page)


class Pills(unittest.TestCase):
    CALLOUT = Callout(10.0, 14.0, "statement", "One click clears them")

    def test_pill_enters_over_0_45_s_and_exits_over_0_35_s(self):
        self.assertIsNone(pill_state(self.CALLOUT, 9.99))
        start = pill_state(self.CALLOUT, 10.0)
        self.assertEqual(start["opacity"], 0)
        self.assertEqual(start["ty"], 16)
        landed = pill_state(self.CALLOUT, 10.45)
        self.assertEqual((landed["opacity"], landed["ty"], landed["scale"]), (1, 0, 1))
        leaving = pill_state(self.CALLOUT, 14.35 - 1 / FPS)
        self.assertLess(leaving["opacity"], 0.05)
        self.assertGreater(leaving["blur"], 5)
        self.assertIsNone(pill_state(self.CALLOUT, 14.35))

    def test_words_stagger_by_0_07_s_with_blur(self):
        state = pill_state(self.CALLOUT, 10.07)
        first, second = state["words"][0], state["words"][1]
        self.assertGreater(first[2], 0)
        self.assertEqual(second[2], 0)
        self.assertEqual(second[3], spec.PILL_WORD_BLUR)
        self.assertTrue(all(w[1] == "pill" for w in state["words"]))  # brand-derived pill colour

    def test_a_pill_with_a_position_is_centred_there_in_frame_px(self):
        moved = Callout(0, 4, "statement", "Over here", pos=(0.25, 0.5))
        state = pill_state(moved, 2)
        self.assertEqual((state["x"], state["y"]), (480, 540))
        self.assertNotIn("x", pill_state(self.CALLOUT, 12))

    def test_a_pill_with_its_own_font_names_that_family_for_the_page(self):
        own = Callout(0, 4, "statement", "Brand words", font="fonts/Brand Sans.woff2")
        # The same name fontFamily() in app/shared/text-style.mjs gives (tests/test_fonts.mjs).
        self.assertEqual(pill_state(own, 2)["family"], "dsf-fonts-Brand-Sans-woff2-b59e44fc")
        self.assertNotIn("family", pill_state(self.CALLOUT, 12))

    def test_person_pill_has_name_in_ink_and_role_in_grey(self):
        person = Callout(0, 4, "person", "Ana Cruz", "Product lead", "people/ana.png")
        state = pill_state(person, 2)
        self.assertEqual([w[0] for w in state["words"]], ["Ana", "Cruz,", "Product", "lead"])
        self.assertEqual([w[1] for w in state["words"]], ["ink", "ink", "role", "role"])
        self.assertEqual(state["avatar"], "people/ana.png")

    def test_keys_pill_shows_every_key_at_once_in_the_keycap_colour(self):
        keys = Callout(0, 2, "keys", "⌥ ⌘ ↑")
        state = pill_state(keys, 0.05)
        self.assertEqual([w[0] for w in state["words"]], ["⌥", "⌘", "↑"])
        self.assertEqual({w[1] for w in state["words"]}, {"keys"})
        self.assertEqual(len({w[2] for w in state["words"]}), 1)  # no stagger: a shortcut is one press
        self.assertEqual(state["variant"], "keys")


class Titles(unittest.TestCase):
    CARD = Card(0, "card-intro", "hero", "Meet the team today", "Who builds it.", "team", "", False, 0, 90, 0, "")

    def with_accent_word(self, on: bool) -> None:
        saved = spec.ACCENT_WORD
        spec.ACCENT_WORD = on
        self.addCleanup(setattr, spec, "ACCENT_WORD", saved)

    def test_words_reveal_one_by_one_with_one_accent(self):
        self.with_accent_word(True)
        state = title_card_state(self.CARD, 0.13, 3.0, 0.4)
        opacities = [w[2] for w in state["title"]["words"]]
        self.assertGreater(opacities[0], 0)
        self.assertEqual(opacities[1:], [0, 0, 0])
        roles = [w[1] for w in state["title"]["words"]]
        self.assertEqual(roles.count("accent"), 1)
        self.assertEqual(roles[2], "accent")
        self.assertEqual(state["title"]["words"][1][3], spec.WORD_BLUR)

    def test_a_look_without_accent_words_draws_every_word_in_ink(self):
        self.with_accent_word(False)
        state = title_card_state(self.CARD, 2.0, 3.0, 0.4)
        self.assertEqual({w[1] for w in state["title"]["words"]}, {"ink"})

    def test_hero_settles_to_0_52_and_the_subtitle_follows(self):
        before = title_card_state(self.CARD, 0.9, 3.0, 0.4)
        self.assertEqual(before["title"]["scale"], 1)
        self.assertEqual(before["sub"]["words"][0][2], 0)
        after = title_card_state(self.CARD, 2.5, 3.0, 0.4)
        self.assertEqual(after["title"]["scale"], 0.52)
        self.assertEqual(after["title"]["ty"], -70)
        self.assertEqual(after["sub"]["words"][0][2], 1)

    def test_card_exit_fades_rises_and_blurs(self):
        self.assertEqual(title_card_state(self.CARD, 2.0, 3.0, 0.4)["block"], [1, 0, 0])
        gone = title_card_state(self.CARD, 3.4, 3.0, 0.4)["block"]
        self.assertEqual(gone[0], 0)
        self.assertEqual(gone[1], -60)

    def test_accent_matching_and_card_kinds(self):
        self.assertEqual(accent_index("Who is on the team?", "team"), 4)
        self.assertEqual(accent_index("Who is on the team?", "nope"), -1)
        self.assertEqual(card_kind({"subtitle": "x"}, False), "hero")
        self.assertEqual(card_kind({}, False), "section")
        self.assertEqual(card_kind({}, True), "end")
        self.assertEqual(card_kind({"kind": "section"}, True), "section")

    def test_end_card_words_lead_the_voice_by_0_1_s(self):
        card = Card(4, "card-end", "end", "Real app. Real clicks.", "", "clicks.", "", True, 0, 237, 150,
                    "Real app, real clicks. Made on a laptop.")
        title, _ = end_card_times(card, lead_in=0.3, seconds=4.0)
        offsets = dict((i, f) for i, (_, f) in enumerate(word_offsets(card.voiceover)))
        self.assertAlmostEqual(title[0], max(0, 0.3 - 0.1), places=6)
        self.assertAlmostEqual(title[3], 0.3 + offsets[3] * 4.0 - 0.1, places=6)
        self.assertEqual(title, sorted(title))


class SpokenWords(unittest.TestCase):
    def test_a_dotted_name_syncs_to_the_spoken_x_dot_y(self):
        spoken = word_offsets("Start today at example dot review.")
        times, cursor = match_times(["example.review"], spoken, 0, 0.0, 10.0, 0.05)
        self.assertEqual(cursor, 6)
        self.assertAlmostEqual(times[0], 10.0 * spoken[3][1] - spec.END_REVEAL_LEAD, places=6)

    def test_multi_word_matches_join_any_separator(self):
        spoken = word_offsets("Our AI powered notes app")
        times, cursor = match_times(["AI-powered", "notes"], spoken, 0, 0.0, 10.0, 0.05)
        self.assertEqual(cursor, 4)
        self.assertLess(times[0], times[1])

    def test_a_word_that_is_never_said_falls_back_to_the_stagger(self):
        spoken = word_offsets("Hello there")
        times, cursor = match_times(["missing.word"], spoken, 0, 2.0, 10.0, 0.05)
        self.assertEqual((times, cursor), ([2.05], 0))


class ProductColours(unittest.TestCase):
    """Boxes and statement pills take the product's colour (brand.accent), never a fixed red."""

    def test_no_brand_accent_means_neutral_ink_never_red(self):
        brand = load_brand({})
        self.assertEqual((brand.highlight, brand.pill_text), ("#171717", "#171717"))
        r, g, b = (int(brand.highlight[i:i + 2], 16) for i in (1, 3, 5))
        self.assertLess(max(r, g, b) - min(r, g, b), 8)  # grey, no hue

    def test_box_stroke_and_pill_text_follow_the_brand_accent(self):
        brand = load_brand({"accent": "#1d4ed8"})
        self.assertEqual(brand.highlight, "#1D4ED8")
        self.assertEqual(brand.pill_text, "#1D4ED8")  # already reads on white: kept as is

    def test_pill_text_is_darkened_until_it_reads_on_white(self):
        from keynote.brand import contrast_on_white
        brand = load_brand({"accent": "#22D3EE"})  # light cyan: about 1.8:1 on white
        self.assertEqual(brand.highlight, "#22D3EE")  # the box keeps the product's own colour
        self.assertGreaterEqual(contrast_on_white(brand.pill_text), spec.PILL_TEXT_MIN_CONTRAST)
        self.assertLess(contrast_on_white(brand.pill_text), spec.PILL_TEXT_MIN_CONTRAST + 0.5)  # no darker than needed
        r, g, b = (int(brand.pill_text[i:i + 2], 16) for i in (1, 3, 5))
        self.assertTrue(b >= g > r)  # same hue

    def test_alpha_in_the_accent_is_dropped_for_box_and_pill(self):
        self.assertEqual(load_brand({"accent": "#1D4ED8CC"}).highlight, "#1D4ED8")

    def test_render_job_carries_the_hex_colours_the_page_validates(self):
        from keynote.render import Renderer
        with tempfile.TemporaryDirectory() as tmp:
            job = Renderer(Path(tmp), load_brand({"accent": "#22D3EE"}), {}, has_logo=False).job("keynote", None)
        hex_colour = re.compile(r"^#[0-9A-F]{6}$")
        self.assertRegex(job["colors"]["highlight"], hex_colour)
        self.assertRegex(job["colors"]["pill"], hex_colour)


class Expressions(unittest.TestCase):
    def test_piecewise_returns_each_frames_value(self):
        values = [5, 5, 5, 7, 9, 9, 2]
        expression = piecewise(values, start_frame=30)
        for i, value in enumerate(values):
            self.assertEqual(evaluate(expression, (30 + i) / FPS), value)

    def test_constant_runs_collapse_to_one_value(self):
        self.assertEqual(piecewise([4] * 50, 0), "4")


class Background(unittest.TestCase):
    def test_fields_drift_2_to_4_percent_and_never_jump(self):
        brand = load_brand({})
        start = background_fields(brand, 0)
        for t in range(1, 85):
            now = background_fields(brand, t)
            for (_, _, x0, y0), (_, _, x, y), (fx, fy) in zip(start, now, [(f[2], f[3]) for f in spec.BG_FIELDS]):
                self.assertLessEqual(abs(x - fx * 19.2), 0.04 * 1920 + 0.1)
                self.assertLessEqual(abs(y - fy * 10.8), 0.04 * 1080 + 0.1)
        one_second = background_fields(brand, 1)
        for (_, _, x0, y0), (_, _, x1, y1) in zip(start, one_second):
            self.assertLess(abs(x1 - x0) + abs(y1 - y0), 12)

    def test_brand_defaults_and_bad_colours(self):
        brand = load_brand(None)
        self.assertEqual((brand.font, brand.accent, brand.base), ("inter", "#E8622A", "#ECEDEF"))
        with self.assertRaises(PlanError) as caught:
            load_brand({"accent": "red; background:url(x)"})
        self.assertIn("brand.accent", str(caught.exception))
        with self.assertRaises(PlanError):
            load_brand({"font": "Comic Sans"})


def make_demo(tmp: Path, sequence: list) -> tuple[dict, Path]:
    raw = tmp / "recordings" / "raw"
    raw.mkdir(parents=True)
    for item in sequence:
        if "stem" in item:
            (raw / f"{item['stem']}-t1.mp4").write_bytes(b"x")
    return {"title": "T", "sequence": sequence}, raw


PROBE = lambda path: (12.0, (1920, 1080))  # noqa: E731


class Plans(unittest.TestCase):
    SEQUENCE = [
        {"card": "intro", "title": "Hello there", "subtitle": "Sub", "accent": "there"},
        {"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": [500, 100, 900, 460],
         "callouts": [{"at": 0.76, "dur": 3.5, "text": "Type it."}]},
        {"scene": "02", "stem": "02-b", "trim": [0, 6], "crop": [500, 100, 900, 460],
         "zooms": [{"at": 0.5, "focus": [900, 300], "dur": 2.5}], "highlights": [{"rect": [800, 280, 200, 30]}]},
        {"card": "end", "title": "Bye now", "accent": "now"},
    ]

    def plan(self, sequence):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, raw = make_demo(Path(tmp), sequence)
            self.assertEqual(lib.validate(cfg, "demo"), [])
            return build_plan(cfg, raw, PROBE)

    def test_items_runs_and_frames(self):
        plan = self.plan(self.SEQUENCE)
        self.assertEqual([i.start for i in plan.items], [0, 90, 270, 450])
        self.assertEqual(len(plan.runs), 1)
        self.assertEqual((plan.runs[0].start, plan.runs[0].frames, plan.runs[0].fade_out), (90, 360, True))
        self.assertEqual(plan.cards[-1].kind, "end")
        self.assertEqual(plan.outro_frames, 0)  # the house ends on a plain end card, no sweep outro
        self.assertEqual(plan.total_frames, 450 + round(5.0 * FPS))

    def test_demo_json_positions_are_1080p_px_even_on_a_2880_take(self):
        """Scout rects are px of a 1920 wide take; a take encoded at 2880x1620 must frame the same UI,
        not a 1.5x tighter, up-and-left shifted part of it (the over-zoom bug)."""
        sequence = [{**item, "crop": [300, 120, 1320, 677]} if "scene" in item else item for item in self.SEQUENCE]
        small = self.plan(sequence)
        with tempfile.TemporaryDirectory() as tmp:
            cfg, raw = make_demo(Path(tmp), sequence)
            big = build_plan(cfg, raw, lambda path: (12.0, (2880, 1620)))
        for a, b in zip(small.shots, big.shots):
            for u, v in zip(b.crop, a.crop):
                self.assertAlmostEqual(u, v * 1.5, delta=0.02)
            self.assertAlmostEqual(rest_ui_scale(a), rest_ui_scale(b), places=4)
        self.assertEqual(big.highlights[0].rect, Rect(*(v * 1.5 for v in small.highlights[0].rect)))
        for a, b in zip(big.runs[0].zooms, small.runs[0].zooms):
            self.assertAlmostEqual(a.focus[0], b.focus[0], delta=0.05)
            self.assertAlmostEqual(a.focus[1], b.focus[1], delta=0.05)

    def test_a_crop_that_zooms_the_ui_past_2x_warns(self):
        plan = self.plan(self.SEQUENCE)  # 900 px wide: the UI at 2.56x its size
        found = [w for w in plan.warnings if "too zoomed in" in w]
        self.assertEqual(len(found), 2, plan.warnings)
        self.assertIn("at least 1227 px wide (W11)", found[0])
        wide = [{**item, "crop": [300, 120, 1320, 677]} if "scene" in item else item for item in self.SEQUENCE]
        self.assertFalse([w for w in self.plan(wide).warnings if "too zoomed in" in w])

    def test_an_automatic_zoom_never_takes_the_ui_past_2_1x(self):
        wide = [{**item, "crop": [300, 120, 1320, 677]} if "scene" in item else item for item in self.SEQUENCE]
        plan = self.plan(wide)
        shot = plan.shots[1]
        self.assertLessEqual(rest_ui_scale(shot) * plan.runs[0].zooms[0].scale, spec.ZOOM_MAX_UI + 0.01)

    def test_highlight_without_at_follows_its_zoom_by_0_17_s(self):
        plan = self.plan(self.SEQUENCE)
        zoom = plan.runs[0].zooms[0]
        self.assertAlmostEqual(plan.highlights[0].start, 3.0 + zoom.landed + 0.17, places=6)
        self.assertAlmostEqual(plan.highlights[0].end, 3.0 + zoom.end, places=6)

    def test_callout_times_are_scene_relative(self):
        plan = self.plan(self.SEQUENCE)
        self.assertAlmostEqual(plan.callouts[0].start, 3.76, places=6)
        self.assertAlmostEqual(plan.callouts[0].end, 7.26, places=6)

    def test_old_zoom_and_caption_still_build(self):
        old = [{"card": "a", "title": "Hi"},
               {"scene": "01", "stem": "01-a", "trim": [0, 8], "caption": "It works.", "zoom": [1.6, 900, 300, 0.8, 0.6]},
               {"card": "b", "title": "Bye"}]
        plan = self.plan(old)
        self.assertEqual(len(plan.runs[0].zooms), 1)
        self.assertEqual(plan.runs[0].zooms[0].scale, 1.5)  # an old factor is capped at the house zoom
        self.assertEqual(plan.callouts[0].text, "It works.")
        self.assertTrue(any("old [factor" in w for w in plan.warnings))

    def test_a_moved_caption_or_callout_keeps_its_position(self):
        moved = json.loads(json.dumps(self.SEQUENCE))
        moved[1]["callouts"][0]["pos"] = [0.25, 0.1]
        moved[2]["caption"] = "Moved."
        moved[2]["caption_pos"] = [0.75, 0.5]
        moved[2].pop("zooms")
        moved[2].pop("highlights")
        plan = self.plan(moved)
        self.assertEqual([c.pos for c in plan.callouts], [(0.25, 0.1), (0.75, 0.5)])

    def test_caption_and_callout_fonts_reach_the_pills(self):
        styled = json.loads(json.dumps(self.SEQUENCE))
        styled[1]["callouts"][0]["font"] = "geist"
        plan = self.plan(styled)
        self.assertEqual(plan.callouts[0].font, "geist")
        old = [{"card": "a", "title": "Hi"}, {"scene": "01", "stem": "01-a", "trim": [0, 8], "caption": "It works.",
                                              "caption_font": "fonts/Mine.ttf"}, {"card": "b", "title": "Bye"}]
        self.assertEqual(self.plan(old).callouts[0].font, "fonts/Mine.ttf")

    def test_unmoved_pills_have_no_position(self):
        self.assertIsNone(self.plan(self.SEQUENCE).callouts[0].pos)

    def test_overlapping_pills_are_refused(self):
        bad = json.loads(json.dumps(self.SEQUENCE))
        bad[1]["callouts"].append({"at": 2.0, "text": "Too soon"})
        with self.assertRaises(PlanError) as caught:
            self.plan(bad)
        self.assertIn("one pill at a time", str(caught.exception))

    def test_crop_outside_the_take_names_the_field(self):
        bad = json.loads(json.dumps(self.SEQUENCE))
        bad[1]["crop"] = [1500, 0, 900, 460]
        with self.assertRaises(PlanError) as caught:
            self.plan(bad)
        self.assertIn("sequence[1] (scene 01).crop", str(caught.exception))

    def test_opening_on_footage_warns_only_when_the_window_rises_in(self):
        shots_only = self.SEQUENCE[1:3]
        self.assertTrue(any("(bar O1)" in w for w in self.plan(shots_only).warnings))
        saved = spec.ENTRY_SECONDS
        spec.ENTRY_SECONDS = 0.0  # a look with window_in 0 shows the window on frame 0
        try:
            self.assertFalse(any("(bar O1)" in w for w in self.plan(shots_only).warnings))
        finally:
            spec.ENTRY_SECONDS = saved

    def test_warnings_name_bar_rows(self):
        long_pill = json.loads(json.dumps(self.SEQUENCE))
        long_pill[1]["callouts"][0]["dur"] = 6.5
        long_pill[0].pop("accent")
        warnings = "\n".join(self.plan(long_pill).warnings)
        self.assertIn("(C8)", warnings)
        self.assertNotIn("(T9)", warnings)  # the built-in looks draw titles in one colour
        saved, spec.ACCENT_WORD = spec.ACCENT_WORD, True
        self.addCleanup(setattr, spec, "ACCENT_WORD", saved)
        self.assertIn("(T9)", "\n".join(self.plan(long_pill).warnings))

    def test_highlight_without_at_never_pairs_with_another_scenes_zoom(self):
        other = json.loads(json.dumps(self.SEQUENCE))
        other[1]["zooms"] = [{"at": 0.8, "focus": [900, 300], "dur": 2.5}]
        other[2]["zooms"] = []
        with self.assertRaises(PlanError) as caught:
            self.plan(other)
        message = str(caught.exception)
        self.assertIn("sequence[2].highlights[0]", message)
        self.assertIn("its scene has no zoom", message)
        self.assertIn("Give `at`", message)

    def test_highlight_without_at_follows_its_own_scenes_zoom_not_an_earlier_one(self):
        both = json.loads(json.dumps(self.SEQUENCE))
        both[1]["zooms"] = [{"at": 0.8, "focus": [900, 300], "dur": 2.5}]
        both[1]["callouts"] = []
        plan = self.plan(both)
        own = plan.runs[0].zooms[1]
        self.assertAlmostEqual(plan.highlights[0].start, 3.0 + own.landed + 0.17, places=6)
        self.assertEqual(plan.highlights[0].where, "sequence[2].highlights[0]")

    def test_unknown_accent_word_is_an_error(self):
        bad = json.loads(json.dumps(self.SEQUENCE))
        bad[0]["accent"] = "missing"
        with self.assertRaises(PlanError):
            self.plan(bad)


class OpensWide(unittest.TestCase):
    """W9: a tightly cropped scene shows the whole page first, then eases into its crop."""
    TIGHT = [500, 100, 900, 460]

    def plan(self, *scenes, after_card=True):
        sequence = ([{"card": "intro", "title": "Hello there"}] if after_card else []) + list(scenes)
        with tempfile.TemporaryDirectory() as tmp:
            cfg, raw = make_demo(Path(tmp), sequence)
            self.assertEqual(lib.validate(cfg, "demo"), [])
            return build_plan(cfg, raw, PROBE)

    def test_first_scene_of_a_window_holds_the_whole_page_after_the_rise_then_pushes_in(self):
        shot = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": self.TIGHT}).shots[0]
        self.assertEqual(shot.wide, Rect(0.0, 0.0, 1920, 1068.52))
        self.assertAlmostEqual(shot.push_at, spec.ENTRY_SECONDS + spec.WIDE_HOLD)
        self.assertEqual(shot.crop_at(0.0), shot.wide)
        self.assertEqual(shot.crop_at(shot.push_at), shot.wide)
        middle = shot.crop_at(shot.push_at + spec.WIDE_MOVE_SECONDS / 2)
        self.assertTrue(shot.crop.w < middle.w < shot.wide.w)
        for a, b in zip(shot.crop_at(shot.settled), shot.crop):
            self.assertAlmostEqual(a, b, places=6)

    def test_a_scene_cut_inside_the_window_holds_the_page_from_its_first_frame(self):
        plan = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 4], "crop": [0, 0, 1900, 974]},
                         {"scene": "02", "stem": "02-b", "trim": [0, 5], "crop": self.TIGHT})
        self.assertIsNone(plan.shots[0].wide)  # close to the whole page: nothing to establish
        self.assertAlmostEqual(plan.shots[1].push_at, spec.WIDE_HOLD)

    def test_wide_false_continues_the_scene_before_and_opens_on_the_crop(self):
        plan = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": self.TIGHT},
                         {"scene": "02", "stem": "01-a", "trim": [6, 9], "crop": self.TIGHT, "wide": False})
        self.assertIsNotNone(plan.shots[0].wide)
        self.assertIsNone(plan.shots[1].wide)
        self.assertTrue(plan.shots[1].continues)
        self.assertFalse(any("W9" in w for w in plan.warnings))

    def test_wide_false_with_a_new_crop_on_the_same_take_glides_from_the_crop_before(self):
        """W13: no snap. The view eases from the previous framing to the new crop."""
        wider = [0, 0, 1900, 1056]
        plan = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": wider},
                         {"scene": "02", "stem": "01-a", "trim": [6, 12], "crop": self.TIGHT, "wide": False})
        before, shot = plan.shots
        self.assertTrue(shot.continues)
        self.assertEqual(shot.wide, before.crop)
        self.assertEqual(shot.crop_at(0.0), before.crop)
        middle = shot.crop_at(spec.WIDE_MOVE_SECONDS / 2)
        self.assertTrue(shot.crop.w < middle.w < before.crop.w)
        for a, b in zip(shot.crop_at(spec.WIDE_MOVE_SECONDS), shot.crop):
            self.assertAlmostEqual(a, b, places=6)

    def test_wide_false_from_another_take_still_cuts(self):
        plan = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": [0, 0, 1900, 1056]},
                         {"scene": "02", "stem": "02-b", "trim": [0, 6], "crop": self.TIGHT, "wide": False})
        self.assertIsNone(plan.shots[1].wide)

    def test_a_number_sets_the_hold(self):
        shot = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": self.TIGHT, "wide": 1.5}).shots[0]
        self.assertAlmostEqual(shot.push_at, spec.ENTRY_SECONDS + 1.5)

    def test_the_push_lands_before_the_first_zoom_or_the_scene_opens_on_its_crop_with_a_warning(self):
        late = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 9], "crop": self.TIGHT,
                          "zooms": [{"at": 3.0, "focus": [900, 300], "dur": 2.5}]}).shots[0]
        self.assertLessEqual(late.settled, 3.0)
        early = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 9], "crop": self.TIGHT,
                           "zooms": [{"at": 0.8, "focus": [900, 300], "dur": 2.5}]})
        self.assertIsNone(early.shots[0].wide)
        self.assertTrue(any("(W9)" in w and "opens straight on its tight crop" in w for w in early.warnings))

    def test_a_scene_too_short_to_open_wide_says_so(self):
        plan = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 2.5], "crop": self.TIGHT})
        self.assertIsNone(plan.shots[0].wide)
        self.assertTrue(any("the scene is only 2.5s" in w for w in plan.warnings))

    def test_the_composited_take_fills_the_window_with_each_frames_rect(self):
        from keynote.compose import wide_frames
        shot = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": self.TIGHT}).shots[0]
        frames = wide_frames(shot)
        self.assertEqual(frames[0], (1840, 1035, 0, 0))  # the whole 1920 px take in the 1840 px window
        last = frames[-1]
        self.assertEqual(last[0], round(1920 * 1840 / shot.crop.w))
        self.assertEqual(last[2], -round(shot.crop.x * last[0] / 1920))

    def test_a_box_with_a_fixed_time_waits_for_the_push_and_sits_on_the_settled_crop(self):
        from keynote.overlay import box_state
        plan = self.plan({"scene": "01", "stem": "01-a", "trim": [0, 9], "crop": self.TIGHT,
                          "highlights": [{"rect": [800, 280, 200, 30], "at": 3.5, "dur": 3}]})
        shot, frame = plan.shots[0], quantize(spec.WINDOW_REST)
        self.assertIsNotNone(shot.wide)
        self.assertLessEqual(shot.settled, 3.5)
        state = box_state(plan.highlights[0], shot, shot.start / FPS + 4.0, frame)
        settled = box_geometry(Rect(800, 280, 200, 30), shot.crop, frame)
        self.assertAlmostEqual(state[0], round(settled.x, 1), places=1)


class WordCues(unittest.TestCase):
    """`at` may name a spoken word of the scene's own voiceover; it is resolved to seconds at build time."""
    LINE = "Please invite your team today."
    SOURCE = "voiceover/01.mp3"

    def sequence(self, at, voiceover=LINE, kind="callouts", extra=None):
        cue = {"callouts": {"at": at, "dur": 3, "text": "Invite."},
               "zooms": {"at": at, "focus": [900, 300], "dur": 2.5},
               "highlights": {"at": at, "dur": 2, "rect": [800, 280, 200, 30]}}[kind]
        scene = {"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": [500, 100, 900, 460], kind: [cue],
                 **({"voiceover": voiceover} if voiceover is not None else {}), **(extra or {})}
        return [{"card": "intro", "title": "Hello"}, scene, {"card": "end", "title": "Bye"}]

    def plan(self, at, seconds=3.0, **kwargs):
        sequence = self.sequence(at, **kwargs)
        with tempfile.TemporaryDirectory() as tmp:
            cfg, raw = make_demo(Path(tmp), sequence)
            self.assertEqual(lib.validate(cfg, "demo"), [])
            return build_plan(cfg, raw, PROBE, lambda text, number: (seconds, self.SOURCE))

    def fraction(self, word, line=LINE, nth=1):
        hits = [f for w, f in word_offsets(line) if w == word]
        return hits[nth - 1]

    def test_seconds_cues_resolve_identically_to_before(self):
        def refuse(text, number):
            raise AssertionError("a seconds cue must not measure a line")

        sequence = self.sequence(0.76)
        with tempfile.TemporaryDirectory() as tmp:
            cfg, raw = make_demo(Path(tmp), sequence)
            plan = build_plan(cfg, raw, PROBE, refuse)
        self.assertAlmostEqual(plan.callouts[0].start, plan.shots[0].start / FPS + 0.76, places=6)
        self.assertEqual(plan.word_cues, ())

    def test_word_cue_lands_at_lead_in_plus_line_fraction(self):
        plan = self.plan({"word": "invite"})
        expected = DEFAULT_LEAD_IN + self.fraction("invite") * 3.0
        self.assertAlmostEqual(plan.callouts[0].start - plan.shots[0].start / FPS, expected, places=6)

    def test_zooms_and_highlights_take_word_cues_too(self):
        expected = DEFAULT_LEAD_IN + self.fraction("team") * 3.0
        zoom = self.plan({"word": "team"}, kind="zooms").runs[0].zooms[0]
        self.assertAlmostEqual(zoom.at, expected, places=6)
        plan = self.plan({"word": "team"}, kind="highlights")
        box = plan.highlights[0]
        self.assertAlmostEqual(box.start - plan.shots[0].start / FPS, expected, places=6)

    def test_offset_shifts_the_resolved_time(self):
        plain = self.plan({"word": "team"}).callouts[0].start
        early = self.plan({"word": "team", "offset": -0.2}).callouts[0].start
        self.assertAlmostEqual(early, plain - 0.2, places=6)

    def test_nth_picks_the_second_occurrence(self):
        line = "Invite one person, then invite two."
        plan = self.plan({"word": "invite", "nth": 2}, voiceover=line)
        expected = DEFAULT_LEAD_IN + self.fraction("invite", line, 2) * 3.0
        self.assertAlmostEqual(plan.callouts[0].start - plan.shots[0].start / FPS, expected, places=6)

    def test_matching_ignores_case_and_punctuation(self):
        line = "Please Invite, your team."
        plan = self.plan({"word": "INVITE"}, voiceover=line)
        self.assertAlmostEqual(plan.callouts[0].start - plan.shots[0].start / FPS, DEFAULT_LEAD_IN + self.fraction("invite", line) * 3.0,
                               places=6)

    def test_missing_word_fails_and_lists_the_line_words(self):
        with self.assertRaises(PlanError) as caught:
            self.plan({"word": "dashboard"})
        message = str(caught.exception)
        self.assertIn("sequence[1].callouts[0].at", message)
        for word in ("please", "invite", "your", "team", "today"):
            self.assertIn(word, message)

    def test_nth_beyond_the_occurrences_fails(self):
        with self.assertRaisesRegex(PlanError, "nth 3.*said 1 time"):
            self.plan({"word": "invite", "nth": 3})

    def test_scene_without_voiceover_fails(self):
        with self.assertRaisesRegex(PlanError, "no `voiceover`"):
            self.plan({"word": "invite"}, voiceover=None)

    def test_cue_past_scene_end_fails_and_so_does_one_before_its_start(self):
        with self.assertRaisesRegex(PlanError, "after the scene ends"):
            self.plan({"word": "today", "offset": 5})
        with self.assertRaisesRegex(PlanError, "before the scene starts"):
            self.plan({"word": "please", "offset": -1})

    def test_repeated_word_without_nth_warns_and_uses_the_first(self):
        line = "Invite one person, then invite two."
        plan = self.plan({"word": "invite"}, voiceover=line)
        self.assertIn("sequence[1].callouts[0].at: 'invite' is said 2 times, using the first; set nth",
                      plan.warnings)
        self.assertAlmostEqual(plan.callouts[0].start - plan.shots[0].start / FPS, DEFAULT_LEAD_IN + self.fraction("invite", line) * 3.0,
                               places=6)
        self.assertNotIn("is said", " ".join(self.plan({"word": "invite", "nth": 2}, voiceover=line).warnings))

    def test_cue_is_recorded_in_plan_json_with_its_source(self):
        plan = self.plan({"word": "invite", "offset": 0.1})
        [record] = plan.word_cues
        self.assertEqual({k: v for k, v in record.items() if k != "at"},
                         {"where": "sequence[1].callouts[0].at", "word": "invite", "nth": 1,
                          "line": 1, "line_seconds": 3.0, "source": self.SOURCE})
        self.assertAlmostEqual(record["at"], DEFAULT_LEAD_IN + self.fraction("invite") * 3.0 + 0.1, places=3)
        sidecar = {"video": "x.mp4", "total": 10, "runs": [], "cards": [], "callouts": [], "highlights": [],
                   "word_cues": list(plan.word_cues)}
        self.assertEqual(lib.validate(sidecar, "sidecars", "plan"), [])


class Schema(unittest.TestCase):
    def check(self, scene=None, card=None, brand=None):
        cfg = {"title": "x", "sequence": [{"card": "a", "title": "t", **(card or {})},
                                          {"scene": "01", "stem": "01-a", **(scene or {})}]}
        if brand is not None:
            cfg["brand"] = brand
        return lib.validate(cfg, "demo")

    def test_new_fields_validate(self):
        self.assertEqual(self.check(
            scene={"crop": [0, 0, 1560, 800], "zooms": [{"at": 1, "scale": 1.15, "focus": [10, 20], "dur": 3}],
                   "callouts": [{"at": 1, "dur": 4, "kind": "person", "text": "Ana", "role": "Lead",
                                 "avatar": "people/ana.png"}],
                   "highlights": [{"rect": [1, 2, 3, 4]}, {"at": 2, "dur": 2, "rect": [1, 2, 3, 4]}]},
            card={"kind": "end", "accent": "t", "outro": 5},
            brand={"font": "geist", "accent": "#FF0000", "background": {"base": "#E3E3E4",
                   "fields": ["#FFFFFF", "#000000", "#111111", "#222222", "#333333CC"]},
                   "sweep": ["#EF4849", "#F68C41"], "dark": "#1B1D21", "logo_on_dark": "assets/logo-white.svg"}), [])

    def test_schema_accepts_word_object_and_rejects_unknown_keys(self):
        word = {"word": "invite", "nth": 2, "offset": -0.2}
        scene = {"voiceover": "Invite, then invite.", "zooms": [{"at": word, "focus": [10, 20]}],
                 "callouts": [{"at": {"word": "invite"}, "text": "A"}],
                 "highlights": [{"at": word, "rect": [1, 2, 3, 4]}]}
        self.assertEqual(self.check(scene=scene), [])
        for bad in ({"word": "invite", "extra": 1}, {"nth": 1}, {"word": ""}, {"word": "two words"},
                    {"word": "invite", "nth": 0}, {"word": "invite", "nth": 1.5}, {"word": "invite", "offset": 9},
                    {"word": "x" * 80}):
            self.assertTrue(self.check(scene={"callouts": [{"at": bad, "text": "A"}]}), bad)
            self.assertTrue(self.check(scene={"zooms": [{"at": bad, "focus": [1, 2]}]}), bad)
            self.assertTrue(self.check(scene={"highlights": [{"at": bad, "rect": [1, 2, 3, 4]}]}), bad)

    def test_a_bad_cue_time_says_what_is_wrong_with_it_once(self):
        def message(at) -> str:
            [error] = self.check(scene={"zooms": [{"at": at, "focus": [1, 2]}]})
            return error

        self.assertIn(".zooms[0].at: must be >= 0", message(-1))
        self.assertIn(".zooms[0].at: expected number or object, got str", message("1"))
        self.assertIn(".zooms[0].at: expected number or object, got bool", message(True))
        # A word cue with a mistake is told about the word cue, not that it should have been a number.
        self.assertIn(".zooms[0].at: unknown field 'wrd'", message({"wrd": "invite"}))
        self.assertIn(".zooms[0].at: missing required field 'word'", message({"wrd": "invite"}))
        self.assertIn(".zooms[0].at.nth: must be >= 1", message({"word": "invite", "nth": 0}))
        for at in (-1, "1", True, {"wrd": "invite"}, {"word": "invite", "nth": 0}, {"word": "two words"}):
            self.assertNotIn("got dict", message(at), at)
            self.assertEqual(message(at).count("does not match any allowed shape"), 1, at)

    def test_file_fields_must_stay_inside_the_demo_folder(self):
        for path in ("/etc/passwd", "../outside.png", "C:\\x.png", "a/../../b.png"):
            errors = self.check(scene={"callouts": [{"at": 1, "text": "A", "avatar": path}]})
            self.assertTrue(errors, path)
            self.assertTrue(self.check(brand={"logo_on_dark": path}), path)

    def test_bad_values_are_rejected(self):
        self.assertTrue(self.check(scene={"zooms": [{"at": 1, "scale": 1.5, "focus": [1, 2]}]}))
        self.assertTrue(self.check(scene={"crop": [0, 0, 100]}))
        self.assertTrue(self.check(scene={"callouts": [{"at": 1, "text": "A", "kind": "banner"}]}))
        self.assertTrue(self.check(brand={"accent": "red"}))
        self.assertTrue(self.check(brand={"font": "papyrus"}))
        self.assertTrue(self.check(card={"kind": "outro"}))
        self.assertTrue(self.check(scene={"highlights": [{"at": 1}]}))

    def test_shipped_examples_and_templates_validate(self):
        for name in ("templates/demo.json", "samples/plan/demo.json", "examples/todo-sample/demo.json",
                     "examples/acme-invoice-bot/demo.json"):
            self.assertEqual(lib.validate(json.loads((REPO / name).read_text()), "demo"), [], name)


class Fonts(unittest.TestCase):
    def test_bundled_fonts_and_licences_are_present(self):
        fonts = REPO / "assets" / "fonts"
        for family in spec.FONTS.values():
            self.assertTrue((fonts / family["text"]).is_file(), family["text"])
            for file in family["display"].values():
                self.assertTrue((fonts / file).is_file(), file)
        self.assertIn("SIL OPEN FONT LICENSE", (fonts / "OFL.txt").read_text().upper())
        self.assertIn("SIL OPEN FONT LICENSE", (fonts / "OFL-Geist.txt").read_text().upper())
        self.assertIn("assets/fonts", (REPO / "NOTICE").read_text())

    def test_a_demo_font_file_is_accepted_as_the_brand_font(self):
        from keynote.render import font_job, title_family
        brand = load_brand({"font": "fonts/Outfit.woff2"})
        self.assertEqual(title_family(brand), "fonts/Outfit.woff2")
        self.assertEqual(font_job(brand), {"text_demo": "fonts/Outfit.woff2", "display_demo": "fonts/Outfit.woff2",
                                           "display": {}})
        both = load_brand({"font": "inter", "title_font": "fonts/Outfit-SemiBold.woff2"})
        self.assertEqual(font_job(both)["text"], "InterVariable.woff2")
        self.assertEqual(font_job(both)["display_demo"], "fonts/Outfit-SemiBold.woff2")
        self.assertEqual(font_job(load_brand({"font": "geist"}))["text"], "GeistVariable.woff2")

    def test_a_missing_demo_font_file_is_a_clear_plan_error(self):
        from keynote.brand import check_font_files
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PlanError) as caught:
                check_font_files(load_brand({"title_font": "fonts/Outfit.woff2"}), Path(tmp))
        self.assertIn("brand.title_font: fonts/Outfit.woff2 was not found in the demo's fonts/ folder",
                      str(caught.exception))
        for bad in ("fonts/../x.woff2", "Outfit.woff2", "fonts/x.exe"):
            with self.assertRaises(PlanError):
                load_brand({"font": bad})

    @unittest.skipUnless(shutil.which("node") and (REPO / "node_modules" / "playwright-core").exists(),
                         "needs node with playwright-core and Chrome")
    def test_titles_and_pills_are_painted_in_the_demo_font_file(self):
        from keynote.brand import check_font_files
        from keynote.render import Renderer
        card = Card(0, "card-intro", "hero", "Hello there", "", "", "", False, 0, 90, 0, "")
        probe = {"card": title_card_state(card, 5.0, 99.0, 0.4),
                 "pill": pill_state(Callout(0, 3, "statement", "Probe text"), 1.0)}
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(tmp) / "demo"
            (demo / "fonts").mkdir(parents=True)
            shutil.copy(REPO / "assets" / "fonts" / "FigtreeVariable.woff2", demo / "fonts" / "Figtree.woff2")
            brand = load_brand({"font": "fonts/Figtree.woff2"})
            check_font_files(brand, demo)
            renderer = Renderer(Path(tmp) / "work", brand, {}, False, demo_dir=demo)
            painted = renderer.run(probe)
        self.assertTrue(painted)
        self.assertTrue(all("Figtree" in name for name in painted), painted)
        self.assertEqual(sorted(renderer.custom), painted)

    def test_no_system_font_in_the_page(self):
        page = (REPO / "scripts" / "keynote-page.mjs").read_text()
        self.assertIsNone(re.search(r"system-ui|-apple-system|SF Pro|Helvetica", page))



class LookColoursFollowTheProduct(unittest.TestCase):
    """A look's sweep and coloured glow take the demo's brand.accent, so no look forces its own hue."""

    def setUp(self):
        self.look = json.loads((REPO / "look-templates/midnight/template.json").read_text())["look"]

    def hue_is_blue(self, value):
        r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
        return b > r and b > g

    def test_a_stage_look_becomes_one_flat_deep_shade_of_the_accent(self):
        brand = load_brand(looks.brand_config(self.look, {"accent": "#2563EB"}))
        self.assertEqual(brand.sweep[0], "#2563EB")
        self.assertTrue(self.hue_is_blue(brand.sweep[1]), brand.sweep)
        self.assertEqual(len(set(brand.fields + (brand.base,))), 1, brand.fields)  # flat: no glow
        self.assertTrue(self.hue_is_blue(brand.base), brand.base)
        self.assertLess(sum(int(brand.base[i:i + 2], 16) for i in (1, 3, 5)), 3 * 80)  # deep enough for white type

    def test_a_glow_look_still_tints_its_most_colourful_glow(self):
        glow = {"brand": {"background": {"base": "#E4E3E1",
                                         "fields": ["#FBFBFA", "#CFCDCA", "#F3CDB4", "#D8D6D3", "#F3F2F0"]}}}
        brand = load_brand(looks.brand_config(glow, {"accent": "#2563EB"}))
        changed = [i for i, (a, b) in enumerate(zip(brand.fields, glow["brand"]["background"]["fields"])) if a != b]
        self.assertEqual(changed, [2], brand.fields)
        self.assertTrue(self.hue_is_blue(brand.fields[2]), brand.fields)

    def test_a_demo_that_sets_its_own_sweep_and_background_keeps_them(self):
        own = {"accent": "#2563EB", "sweep": ["#111111", "#222222"],
               "background": {"fields": ["#101010", "#202020", "#303030", "#404040", "#505050"]}}
        brand = load_brand(looks.brand_config(self.look, own))
        self.assertEqual(brand.sweep, ("#111111", "#222222"))
        self.assertEqual(brand.fields[2], "#303030")

    def test_a_demo_with_no_template_keeps_the_flat_house_background(self):
        brand = load_brand(looks.brand_config(None, {"accent": "#2563EB"}))
        self.assertEqual(set(brand.fields), {"#ECEDEF"}, brand.fields)

    def test_a_flat_grey_look_gets_no_glow_from_the_accent(self):
        flat = json.loads((REPO / "look-templates/mono/template.json").read_text())["look"]
        brand = load_brand(looks.brand_config(flat, {"accent": "#2563EB"}))
        self.assertEqual(list(brand.fields), [c.upper() for c in flat["brand"]["background"]["fields"]])
        self.assertEqual(brand.sweep[0], "#2563EB")  # the sweep still follows the product

    def test_without_an_accent_the_look_keeps_its_own_colours(self):
        brand = load_brand(looks.brand_config(self.look, {}))
        self.assertEqual(list(brand.sweep), [c.upper() for c in self.look["brand"]["sweep"]])


class MotionBlur(unittest.TestCase):
    def test_the_window_blurs_only_while_it_moves_and_most_early_in_the_move(self):
        use_style(self, "camera")
        from keynote.blur import window_speed
        zoom = Zoom(1.0, 1.8, (960, 500), 3.0)
        frames = run_frames(run_with(zoom, frames=240))
        at = lambda t: window_speed(frames, round(t * spec.FPS))  # noqa: E731
        self.assertEqual(at(0.9), 0)            # at rest before the zoom
        self.assertEqual(at(zoom.landed + 1), 0)  # holding at full zoom
        self.assertGreater(at(1.05), at(1.6))   # fast off the mark, slow settle
        self.assertGreater(at(1.05) * spec.ZOOM_BLUR_PER_PX, 2)

    def test_the_rise_in_is_never_blurred(self):
        from types import SimpleNamespace
        from keynote.blur import sigmas
        run = run_with(frames=60)
        plan = SimpleNamespace(total_frames=60, runs=[run], shots=[SimpleNamespace(wide=None)])
        self.assertEqual(max(sigmas(plan, {0: run_frames(run)})), 0)

    def test_blur_stages_switch_on_only_for_their_frames(self):
        from keynote.blur import stages
        graph = stages([0, 0, 3.4, 3.6, 0.2, 9])
        self.assertIn("gblur=sigma=3.5:steps=2:enable='between(n,2,3)'", graph)
        self.assertIn("gblur=sigma=8:steps=2:enable='between(n,5,5)'", graph)
        self.assertNotIn("between(n,4", graph)
        self.assertEqual(stages([0, 0.3, 0]), "")

    def test_a_look_can_turn_the_blur_off(self):
        from keynote.blur import stages
        spec.ZOOM_BLUR = False
        self.addCleanup(setattr, spec, "ZOOM_BLUR", True)
        self.assertEqual(stages([0, 5, 5]), "")


class ZoomOnlyWhenItHelps(unittest.TestCase):
    """Z9: a zoom must make the UI easier to read, or it is cut down or skipped."""

    def needed(self, crop_w, source_w=1920):
        from types import SimpleNamespace
        from keynote.timeline import _needed_scale
        warn = []
        shot = SimpleNamespace(scale=1560 / crop_w, source_size=(source_w, source_w * 9 // 16))
        return _needed_scale(shot, "sequence[1].zooms[0]", warn), warn

    def test_a_wide_crop_gets_the_full_house_zoom(self):
        scale, warn = self.needed(1800)  # UI at about 1.15x its CSS size at rest
        self.assertEqual((scale, warn), (1.5, []))

    def test_a_medium_crop_zooms_less_so_the_ui_is_never_blown_up(self):
        scale, warn = self.needed(1400)
        self.assertLess(scale, 1.5)
        self.assertGreater(scale, 1.2)
        self.assertIn("Z9", warn[0])

    def test_a_tight_crop_that_already_shows_the_ui_large_holds_still(self):
        scale, warn = self.needed(840)  # the todo sample: UI at about 2.5x at rest
        self.assertEqual(scale, 1.0)
        self.assertIn("skipped", warn[0])

    def test_a_skipped_zoom_never_moves_the_window(self):
        zoom = Zoom(1.0, 1.0, (960, 500), 3.0)
        for t in (1.1, 2.0, 4.5):
            self.assertEqual(window_rect(run_with(zoom), t), Rect(40, 28, 1840, 1024))


def shot_with(*zooms, crop=Rect(300, 120, 1320, 676.88), frames=300, **more) -> Shot:
    return Shot(index=1, key="01", source=Path("01-a-t1.mp4"), trim_in=0.0, trim_out=frames / FPS, speed=1.0,
                start=0, frames=frames, crop=crop, source_size=(1920, 1080), zooms=tuple(zooms), **more)


class InsideZoom(unittest.TestCase):
    """Z1 to Z3, house style: the window never moves or grows; the content inside it zooms."""
    REST = Rect(40, 28, 1840, 1024)
    WIDE = [{"card": "intro", "title": "Hello there", "subtitle": "Sub"},
            {"scene": "01", "stem": "01-a", "trim": [0, 8], "crop": [0, 0, 1920, 1068.5],
             "zooms": [{"at": 2.0, "focus": [400, 300], "dur": 2.5}], "highlights": [{"rect": [300, 280, 200, 30]}]},
            {"card": "end", "title": "Bye now"}]

    def plan(self, sequence, size=(1920, 1080)):
        with tempfile.TemporaryDirectory() as tmp:
            cfg, raw = make_demo(Path(tmp), sequence)
            return build_plan(cfg, raw, lambda path: (12.0, size))

    def test_the_house_style_is_inside_at_1_5x(self):
        self.assertEqual((spec.ZOOM_STYLE, spec.ZOOM_MAX, spec.ZOOM_MAX_UI), ("inside", 1.5, 2.1))

    def test_the_window_never_moves_or_grows_during_a_zoom(self):
        for focus in ((40, 28), (1880, 1052), (960, 500)):
            zoom = Zoom(1.0, 1.5, focus, 3.0)
            run = run_with(zoom, frames=240)
            rise = round(spec.ENTRY_SECONDS * FPS)
            frames = run_frames(run)
            self.assertEqual(set(frames[rise:]), {quantize(self.REST)})  # at rest on every frame of the zoom
            self.assertEqual({(f.x, f.w, f.h) for f in frames}, {(40, 1840, 1024)})  # the rise only moves it down
            for t in (zoom.at + 0.1, zoom.landed, zoom.landed + 1, zoom.out_start + 0.2):
                self.assertEqual(window_rect(run, t), self.REST)

    def test_at_the_peak_the_window_shows_the_crop_over_the_scale_centred_on_the_focus(self):
        zoom = Zoom(1.0, 1.5, (900, 400), 3.0)  # focus in px of the take
        shot = shot_with(zoom)
        self.assertEqual(shot.crop_at(0.99), shot.crop)
        peak = shot.crop_at(zoom.landed + 1)
        self.assertAlmostEqual(peak.w, shot.crop.w / 1.5, places=6)
        self.assertAlmostEqual(peak.h, shot.crop.h / 1.5, places=6)
        self.assertAlmostEqual(peak.center[0], 900, places=6)
        self.assertAlmostEqual(peak.center[1], 400, places=6)
        self.assertEqual(shot.crop_at(zoom.end), shot.crop)

    def test_a_focus_at_a_corner_keeps_the_view_inside_the_scenes_crop(self):
        for focus in ((300, 120), (1620, 796.88), (0, 1080), (1620, 120)):
            zoom = Zoom(1.0, 1.5, focus, 3.0)
            shot = shot_with(zoom)
            for n in range(shot.frames):
                rect = shot.crop_at(n / FPS)
                self.assertGreaterEqual(rect.x, shot.crop.x - 1e-6)
                self.assertGreaterEqual(rect.y, shot.crop.y - 1e-6)
                self.assertLessEqual(rect.right, shot.crop.right + 1e-6)
                self.assertLessEqual(rect.bottom, shot.crop.bottom + 1e-6)
                self.assertAlmostEqual(rect.w / rect.h, shot.crop.w / shot.crop.h, places=6)
            self.assertAlmostEqual(shot.crop_at(zoom.landed).w, shot.crop.w / 1.5, places=6)

    def test_the_content_eases_in_and_out_like_every_zoom(self):
        zoom = Zoom(1.0, 1.5, (900, 400), 3.0)
        shot = shot_with(zoom)
        gain = lambda t: (shot.crop.w - shot.crop_at(t).w) / (shot.crop.w - shot.crop.w / 1.5)  # noqa: E731
        for t in (1.1, 1.0 + 0.8 / 3, zoom.landed, zoom.out_start + 0.3):
            self.assertAlmostEqual(gain(t), zoom_progress(zoom, t), places=6)

    def test_a_skipped_zoom_and_the_older_styles_leave_the_content_alone(self):
        still = shot_with(Zoom(1.0, 1.0, (900, 400), 3.0))
        self.assertEqual(still.crop_at(2.5), still.crop)
        self.assertFalse(still.animated)
        shot = shot_with(Zoom(1.0, 1.5, (900, 400), 3.0))
        self.assertTrue(shot.animated)
        use_style(self, "camera")
        self.assertEqual(shot.crop_at(2.5), shot.crop)
        self.assertFalse(shot.animated)

    def test_a_plan_gives_each_scene_its_zooms_on_its_own_clock(self):
        plan = self.plan(self.WIDE)
        shot, zoom = plan.shots[0], plan.runs[0].zooms[0]
        self.assertEqual(len(shot.zooms), 1)
        self.assertAlmostEqual(shot.zooms[0].at, 2.0, places=6)
        self.assertEqual(shot.zooms[0].scale, zoom.scale)
        self.assertAlmostEqual(shot.zooms[0].focus[0], 400, places=3)  # px of the take
        self.assertAlmostEqual(shot.zooms[0].focus[1], 300, places=3)
        self.assertEqual(set(run_frames(plan.runs[0])[30:]), {quantize(self.REST)})

    def test_the_ui_is_never_magnified_past_the_bar_at_the_peak(self):
        for width in (1920, 1700, 1500, 1320):
            sequence = [{**i, "crop": [0, 0, width, width / 1.95]} if "scene" in i else i for i in self.WIDE]
            plan = self.plan(sequence)
            shot = plan.shots[0]
            peak = shot.crop_at(shot.zooms[0].landed + 0.5)
            ui = spec.WINDOW_REST.w / peak.w * shot.source_size[0] / spec.CSS_WIDTH
            self.assertLessEqual(ui, spec.ZOOM_MAX_UI + 0.01, width)
            self.assertLessEqual(shot.zooms[0].scale, spec.ZOOM_MAX)
        self.assertEqual(self.plan(self.WIDE).shots[0].zooms[0].scale, 1.5)  # a wide page gets the full zoom

    def test_a_highlight_stays_on_its_target_at_the_peak(self):
        plan = self.plan(self.WIDE)
        shot, h = plan.shots[0], plan.highlights[0]
        t = h.start + 1.0  # the box is fully in, the zoom holds
        local = t - shot.start / FPS
        view = shot.crop_at(local)
        self.assertAlmostEqual(view.w, shot.crop.w / 1.5, places=3)
        frame = quantize(window_rect(plan.runs[0], t - plan.runs[0].start / FPS))
        self.assertEqual((frame.x, frame.y, frame.w, frame.h), (40, 28, 1840, 1024))
        x, y, w, hh = box_state(h, shot, t, frame)[:4]
        k = 1840 / view.w  # 1.4375 frame px per take px: 0.958 at rest times the 1.5x zoom
        self.assertAlmostEqual(k, 1.4375, places=3)
        self.assertAlmostEqual(x, 40 + (300 - view.x) * k - 15, delta=0.06)
        self.assertAlmostEqual(y, 28 + (280 - view.y) * k - 9, delta=0.06)
        self.assertAlmostEqual(w, 200 * k + 30, delta=0.06)
        self.assertAlmostEqual(hh, 30 * k + 18, delta=0.06)
        self.assertTrue(96 <= x and x + w <= 1824 and 48 <= y and y + hh <= 934)  # inside the window
        self.assertFalse([w for w in plan.warnings if "outside what the window shows" in w])

    def boxed(self, rect):
        plan = self.plan([{**i, "highlights": [{"rect": rect}]} if "scene" in i else i for i in self.WIDE])
        shot, h = plan.shots[0], plan.highlights[0]
        return plan, shot, h, shot.zoom_rect(shot.zooms[0])

    def test_a_zoom_aimed_away_from_its_box_shifts_to_keep_the_whole_box_in_view(self):
        """The reported fault: a zoom that cuts through the thing it highlights reads as cropped."""
        for rect in ([1600, 800, 200, 30], [20, 20, 200, 30], [900, 20, 300, 40]):
            plan, shot, h, view = self.boxed(rect)
            self.assertLessEqual(view.x, h.rect.x, rect)
            self.assertLessEqual(view.y, h.rect.y, rect)
            self.assertGreaterEqual(view.right, h.rect.right, rect)
            self.assertGreaterEqual(view.bottom, h.rect.bottom, rect)
            self.assertAlmostEqual(view.w, shot.crop.w / shot.zooms[0].scale, places=3)  # still the full zoom
            self.assertTrue(shot.crop.x <= view.x and view.right <= shot.crop.right + 1e-6)
            self.assertFalse([w for w in plan.warnings if "(Z3)" in w], rect)

    def test_a_box_wider_than_the_zoomed_view_makes_the_zoom_gentler_not_cropped(self):
        plan, shot, h, view = self.boxed([200, 300, 1500, 60])
        self.assertGreater(view.w, shot.crop.w / shot.zooms[0].scale)
        self.assertLessEqual(view.w, shot.crop.w + 1e-6)
        self.assertAlmostEqual(view.w / view.h, shot.crop.w / shot.crop.h, places=3)
        self.assertTrue(view.x <= h.rect.x and h.rect.right <= view.right)

    def test_a_zoom_still_on_at_a_cut_carries_into_the_next_scene(self):
        sequence = [{"card": "intro", "title": "Hello there", "subtitle": "Sub"},
                    {"scene": "01", "stem": "01-a", "trim": [0, 4], "crop": [0, 0, 1920, 984.6],
                     "zooms": [{"at": 2.0, "focus": [400, 300], "dur": 2.5}]},
                    {"scene": "02", "stem": "02-b", "trim": [0, 6], "crop": [0, 0, 1920, 984.6], "wide": False},
                    {"card": "end", "title": "Bye now"}]
        plan = self.plan(sequence)
        first, second = plan.shots
        self.assertEqual(len(second.zooms), 1)
        self.assertAlmostEqual(second.zooms[0].at, -2.0, places=6)
        self.assertEqual(first.crop_at(4.0 - 1 / FPS), second.crop_at(0.0))  # no jump at the cut
        self.assertEqual(second.crop_at(second.zooms[0].end), second.crop)

    def test_the_content_is_drawn_per_frame_at_the_rest_size(self):
        from keynote.compose import content_scale, shot_chain, wide_frames
        zoom = Zoom(1.0, 1.5, (960, 458), 3.0)
        shot = shot_with(zoom, crop=Rect(0, 0, 1920, 1068.52))
        self.assertEqual(content_scale(run_with(zoom)), 1.0)
        frames = wide_frames(shot)
        self.assertEqual(frames[0], (1840, 1035, 0, 0))
        w, h, x, y = frames[round((zoom.landed + 1) * FPS)]
        self.assertEqual((w, h), (2760, 1552))  # the take drawn 1.5x larger behind the same window
        self.assertEqual((x, y), (-460, -146))  # focus centred: 920 - 960 * 1.4375, 512 - 458 * 1.4375
        graph = shot_chain("0:v", shot, "s0")
        self.assertIn("eval=frame", graph)
        self.assertIn("color=c=white:s=1840x1024", graph)

    def test_an_inside_zoom_adds_no_motion_blur(self):
        from keynote.blur import sigmas
        from types import SimpleNamespace
        zoom = Zoom(1.0, 1.5, (900, 400), 3.0)
        run, shot = run_with(zoom, frames=240), shot_with(zoom, frames=240)
        plan = SimpleNamespace(total_frames=240, runs=[run], shots=[shot])
        self.assertEqual(max(sigmas(plan, {0: run_frames(run)})), 0)

    def test_a_template_that_names_camera_still_gets_the_camera_move(self):
        looks.apply(looks.effective({"zoom": {"style": "camera", "scale": 1.8}}))
        self.addCleanup(looks.reset)
        self.assertEqual(spec.ZOOM_STYLE, "camera")
        for focus in ((300, 200), (1700, 850), (960, 500)):
            zoom = Zoom(1.0, 1.8, focus, 3.0)
            frame = quantize(window_rect(run_with(zoom), zoom.landed + 0.5))
            self.assertEqual((frame.w, frame.h), (3312, 1843))
            self.assertLessEqual(frame.x, 40 * 1.8 + 1)
            self.assertGreaterEqual(frame.x + frame.w, 1920 - 40 * 1.8 - 1)
        centre = quantize(window_rect(run_with(Zoom(1.0, 1.8, (960, 500), 3.0)), 2.5))
        self.assertEqual((centre.x, centre.y), (-696, -310))
        corner = quantize(window_rect(run_with(Zoom(1.0, 1.8, (300, 200), 3.0)), 2.5))
        self.assertEqual((corner.x, corner.y), (72, 72))
        plan = self.plan(self.WIDE)
        self.assertEqual(plan.shots[0].crop_at(4.0), plan.shots[0].crop)  # the content is not zoomed twice
        looks.reset()
        self.assertEqual(spec.ZOOM_STYLE, "inside")

    def test_a_template_that_names_window_still_grows_the_window(self):
        looks.apply(looks.effective({"window": {"rect": [180, 100, 1560, 800]}, "zoom": {"style": "window", "scale": 1.15}}))
        self.addCleanup(looks.reset)
        frame = quantize(window_rect(run_with(Zoom(1.0, 1.15, (960, 500), 3.0)), 2.5))
        self.assertEqual((frame.x, frame.y, frame.w, frame.h), (63, 40, 1794, 920))


class Clicks(unittest.TestCase):
    def test_clicks_land_on_the_cut_where_their_shot_plays_them(self):
        import importlib.util
        import json
        import tempfile
        from types import SimpleNamespace
        path = Path(__file__).resolve().parent.parent / "scripts" / "build-keynote.py"
        module_spec = importlib.util.spec_from_file_location("build_keynote_clicks", path)
        build = importlib.util.module_from_spec(module_spec)
        module_spec.loader.exec_module(build)
        with tempfile.TemporaryDirectory() as tmp:
            take = Path(tmp) / "01-a-t1.mp4"
            take.with_suffix(".clicks.json").write_text(json.dumps([0.5, 2.0, 3.0, 9.0]))
            shot = SimpleNamespace(source=take, trim_in=1.0, trim_out=8.0, speed=2.0, start=90, frames=120)
            plan = SimpleNamespace(shots=[shot])
            # 0.5 is before the trim and 9.0 after it; 2.0 and 3.0 play at 3 s + (t - 1) / 2
            self.assertEqual(build.cut_clicks(plan), [3.5, 4.0])
            take.with_suffix(".clicks.json").write_text('["soon"]')
            with self.assertRaises(SystemExit):
                build.cut_clicks(plan)


class FasterComposite(unittest.TestCase):
    """The composite skips work whose result it already has: a background that never changes is one
    still, not a blend of identical keyframes, and a shot already rendered for the same take, trim and
    framing is reused from the shot cache."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def keyframes(self, *colours):
        folder = self.tmp / "seq-bg"
        folder.mkdir()
        for i, colour in enumerate(colours, 1):
            lib.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={colour}:s=64x36",
                     "-frames:v", "1", str(folder / f"k{i:04d}.png")])
        return folder

    def test_identical_background_keyframes_are_drawn_as_one_still(self):
        from keynote.compose import background_chain, background_is_still
        self.assertTrue(background_is_still(self.keyframes("0xECEDEF", "0xECEDEF", "0xECEDEF")))
        chain = background_chain(90, still=True)
        self.assertNotIn("framerate=", chain)
        self.assertIn("trim=end_frame=90", chain)

    def test_a_drifting_background_is_still_blended(self):
        from keynote.compose import background_chain, background_is_still
        self.assertFalse(background_is_still(self.keyframes("0xECEDEF", "0xDDE0E6")))
        self.assertIn("framerate=fps=30", background_chain(90, still=False))

    def take(self, name="take.mp4", colour="testsrc2"):
        path = self.tmp / name
        lib.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"{colour}=s=1920x1080:r=30:d=2",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)])
        return path

    def render(self, shot, cache):
        """compose.render_shot, counting the ffmpeg renders it starts."""
        from unittest import mock
        from keynote import compose
        calls = []
        real = lib.run_progress
        with mock.patch.object(compose.lib, "run_progress", lambda *a, **k: (calls.append(a), real(*a, **k))):
            path = compose.render_shot(shot, 1.0, cache)
        return path, len(calls)

    def frame_count(self, path):
        out = lib.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries",
                       "stream=nb_read_frames", "-of", "csv=p=0", str(path)], tool="ffprobe")
        return int(out.strip())

    def test_a_shot_rendered_once_is_reused_until_its_take_or_framing_changes(self):
        import dataclasses
        source = self.take()
        shot = dataclasses.replace(shot_with(frames=30), source=source)
        cache = self.tmp / "shots"
        first, renders = self.render(shot, cache)
        self.assertEqual(renders, 1)
        self.assertEqual(self.frame_count(first), 30)
        again, renders = self.render(shot, cache)
        self.assertEqual((again, renders), (first, 0))
        moved, renders = self.render(dataclasses.replace(shot, crop=Rect(200, 120, 1320, 676.88)), cache)
        self.assertEqual(renders, 1)
        self.assertNotEqual(moved, first)
        self.take(colour="rgbtestsrc")  # the same file name re-recorded
        _, renders = self.render(shot, cache)
        self.assertEqual(renders, 1)

    def test_a_run_plays_its_cached_shots_back_to_back(self):
        import dataclasses
        from types import SimpleNamespace
        from keynote import compose
        source = self.take()
        shots = [dataclasses.replace(shot_with(frames=30), source=source),
                 dataclasses.replace(shot_with(frames=20, crop=Rect(0, 0, 1920, 1068.52)), source=source, start=30)]
        plan = SimpleNamespace(shots=shots)
        run = Run(shots=(0, 1), start=0, frames=50, zooms=(), fade_out=False)
        playlist = compose.run_content(0, run, plan, self.tmp / "shots", self.tmp / "run0.ffconcat")
        decoded = self.tmp / "run0.mkv"
        lib.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(playlist),
                 "-c", "copy", str(decoded)])
        self.assertEqual(self.frame_count(decoded), 50)

    def test_shots_no_longer_in_the_plan_are_pruned(self):
        from keynote.compose import prune_shots
        cache = self.tmp / "shots"
        cache.mkdir()
        for name in ("keep.mkv", "old.mkv"):
            (cache / name).write_bytes(b"x")
        prune_shots(cache, {cache / "keep.mkv"})
        self.assertEqual(sorted(p.name for p in cache.iterdir()), ["keep.mkv"])


if __name__ == "__main__":
    unittest.main()
