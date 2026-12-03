"""check-cut.py reads the look a cut was built with, so its checks hold in every look (house, paper,
midnight, mono) and still catch a broken cut in each; and W10 flags crop edges that slice through
text. Uses small synthetic frames painted in memory, plus one tiny ffmpeg clip for W10's fallback.
Run: python3 -I tests/test_check_cut.py"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from keynote import crop_edges, look as looks, measure as m, spec  # noqa: E402
from keynote.spec import Rect  # noqa: E402
from keynote.storyboard_page import push_marks  # noqa: E402
from keynote.model import Shot  # noqa: E402


def load_check_cut():
    module_spec = importlib.util.spec_from_file_location("check_cut", REPO / "scripts" / "check-cut.py")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


check_cut = load_check_cut()


def template_look(name: str) -> dict:
    data = json.loads((REPO / "look-templates" / name / "template.json").read_text())
    return looks.effective(data["look"])


LOOKS = {name: template_look(name) for name in ("house", "paper", "midnight", "mono")}


def rgb(value: str) -> tuple[int, int, int]:
    return m.hex_rgb(value[:7])


def blend(top: tuple[int, int, int], under: tuple[int, int, int], alpha: float) -> tuple[int, int, int]:
    return tuple(round(a * alpha + b * (1 - alpha)) for a, b in zip(top, under))


class Canvas:
    """A frame painted row by row: a flat field, then boxes over it."""

    def __init__(self, field: tuple[int, int, int], size=(1920, 1080)):
        self.w, self.h = size
        self.rows = [bytearray(bytes(field) * self.w) for _ in range(self.h)]

    def box(self, x: int, y: int, w: int, h: int, colour: tuple[int, int, int]) -> "Canvas":
        x0, x1 = max(0, x), min(self.w, x + w)
        for row in self.rows[max(0, y):min(self.h, y + h)]:
            row[x0 * 3:x1 * 3] = bytes(colour) * (x1 - x0)
        return self

    def text(self, x: int, y: int, w: int, h: int, colour: tuple[int, int, int], cell: int = 8) -> "Canvas":
        """A block of glyph-like ink: strokes `cell` px apart both ways, like a line of letters."""
        for yy in range(y, y + h):
            if (yy - y) % cell < 2:
                self.box(x, yy, w, 1, colour)
            else:
                for xx in range(x, x + w, cell):
                    self.box(xx, yy, 3, 1, colour)
        return self

    def glow(self, x: int, y: int, w: int, h: int, to: tuple[int, int, int]) -> "Canvas":
        """A soft field glow: the colour eases from the field at x to `to` at x + w."""
        for xx in range(x, x + w):
            k = (xx - x) / w
            base = tuple(self.rows[y][xx * 3:xx * 3 + 3])
            for row in self.rows[y:y + h]:
                row[xx * 3:xx * 3 + 3] = bytes(round(a + (b - a) * k) for a, b in zip(base, to))
        return self

    def frame(self) -> m.Frame:
        return m.Frame(b"".join(self.rows), self.w, self.h)

    def gray(self) -> crop_edges.Gray:
        rgb_bytes = b"".join(self.rows)
        return crop_edges.Gray(bytes(round(0.299 * rgb_bytes[i] + 0.587 * rgb_bytes[i + 1] + 0.114 * rgb_bytes[i + 2])
                                     for i in range(0, len(rgb_bytes), 3)), self.w, self.h)


def window_canvas(look: dict, field: str | None = None, shadow: bool = True, top: int | None = None) -> Canvas:
    """The look's field with its window (white page, a grey header bar) at rest, or with its top at `top`,
    and the look's own shadow under it."""
    base = rgb(field or look["brand"]["background"]["base"])
    x, y, w, h = (round(v) for v in look["window"]["rect"])
    y = y if top is None else top
    canvas = Canvas(base)
    if shadow:
        bottom = y + h
        luma = check_cut.hex_luma(field or look["brand"]["background"]["base"])
        for d in range(0, 200):
            dark = check_cut.shadow_darkening(look["window"]["shadow"], luma, d + 0.5)
            k = max(0.0, (luma - dark) / luma) if luma else 1.0
            canvas.box(x, bottom + d, w, 1, tuple(round(c * k) for c in base))
    canvas.box(x, y, w, min(h, 1080 - y), (255, 255, 255))
    canvas.box(x, y, w, 40, (250, 250, 251))
    canvas.text(x + 60, y + 120, 400, 20, (40, 40, 40))
    return canvas


def pill_canvas(look: dict, field: str | None = None, pill: bool = True) -> Canvas:
    base = rgb(field or look["brand"]["background"]["base"])
    canvas = Canvas(base)
    if pill:
        cy, ph = look["pill"]["center_y"], look["pill"]["height"]
        top = round(cy - ph / 2)
        canvas.box(660, top, 600, ph, blend((255, 255, 255), base, 0.95))
        canvas.text(700, top + ph // 2 - 10, 520, 20, (30, 30, 30))
    return canvas


class PillsInEveryLook(unittest.TestCase):
    def found(self, look, canvas):
        frame = canvas.frame()
        cy = look["pill"]["center_y"]
        return m.pill_box(frame, cy, m.pill_bright(frame, cy), look["pill"]["height"])

    def test_a_pill_is_found_centred_and_full_height_in_every_look(self):
        for name, look in LOOKS.items():
            with self.subTest(look=name):
                box = self.found(look, pill_canvas(look))
                self.assertIsNotNone(box)
                self.assertLessEqual(abs(box[1] + box[3] / 2 - look["pill"]["center_y"]), 3)
                self.assertLessEqual(abs(box[3] - look["pill"]["height"]), 2)
                self.assertEqual((box[0], box[2]), (660, 600))

    def test_a_grey_pill_on_the_midnight_field_is_a_pill(self):
        look = LOOKS["midnight"]
        luma = m.Frame(bytes(blend((255, 255, 255), rgb("#0A0A0A"), 0.95)), 1, 1).luma(0, 0)
        self.assertLess(luma, 246)  # under the old fixed bar: why the Midnight pills went missing
        self.assertIsNotNone(self.found(look, pill_canvas(look)))

    def test_a_bright_paper_field_without_a_pill_has_no_pill(self):
        look = LOOKS["paper"]
        self.assertIsNone(self.found(look, pill_canvas(look, field="#FAF8F4", pill=False)))
        self.assertIsNotNone(self.found(look, pill_canvas(look, field="#FAF8F4")))

    def test_no_pill_means_none_in_every_look(self):
        for name, look in LOOKS.items():
            with self.subTest(look=name):
                self.assertIsNone(self.found(look, pill_canvas(look, pill=False)))


class WindowInEveryLook(unittest.TestCase):
    def test_the_rest_window_is_found_at_the_looks_own_rect(self):
        for name, look in LOOKS.items():
            with self.subTest(look=name):
                rect = tuple(look["window"]["rect"])
                frame = window_canvas(look).frame()
                box = m.window_box(frame, m.edge_threshold(frame, rect), rect)
                self.assertIsNotNone(box)
                self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(box, rect)), (box, rect))

    def test_a_white_window_on_a_near_white_paper_field_is_found(self):
        look = LOOKS["paper"]
        rect = tuple(look["window"]["rect"])
        frame = window_canvas(look, field="#F5EFE6").frame()
        box = m.window_box(frame, m.edge_threshold(frame, rect), rect)
        self.assertTrue(box and all(abs(a - b) <= 4 for a, b in zip(box, rect)), box)

    def test_no_window_is_no_box_in_every_look(self):
        for name, look in LOOKS.items():
            with self.subTest(look=name):
                rect = tuple(look["window"]["rect"])
                base = rgb(look["brand"]["background"]["base"])
                field = Canvas(base).glow(900, 0, 1020, 1080, tuple(max(0, c - 40) for c in base))  # a soft glow
                frame = field.frame()
                self.assertIsNone(m.window_box(frame, m.edge_threshold(frame, rect), rect))

    def test_the_rising_window_is_not_confused_with_title_words_above_it(self):
        look = LOOKS["midnight"]
        rect = tuple(look["window"]["rect"])
        canvas = window_canvas(look, top=800)
        for x in range(150, 1780, 200):  # a fading title line: words with gaps, their tops aligned
            canvas.box(x, 560, 120, 70, (230, 230, 230))
        frame = canvas.frame()
        self.assertLess(m.top_edge(frame), 700)  # the old scan took the title for the window
        self.assertEqual(m.rising_top(frame, rect, 10), 800)

    def test_a_rising_window_whose_top_bar_matches_a_light_corner_of_the_field_is_found(self):
        look = LOOKS["house"]
        x, _, w, _ = look["window"]["rect"]
        canvas = window_canvas(look, top=500).box(0, 0, x + w // 4, 500, (250, 250, 251))
        self.assertEqual(m.rising_top(canvas.frame(), tuple(look["window"]["rect"]), 10), 500)

    def test_a_window_that_has_not_risen_yet_has_no_top(self):
        look = LOOKS["house"]
        canvas = Canvas(rgb(look["brand"]["background"]["base"]))
        for x in range(300, 1600, 160):  # a title line still on screen: words with gaps between them
            canvas.text(x, 500, 120, 80, (30, 30, 30), cell=7)
        self.assertIsNone(m.rising_top(canvas.frame(), tuple(look["window"]["rect"]), 10))


class ShadowInEveryLook(unittest.TestCase):
    def rows(self, look, canvas):
        report = check_cut.Report()
        rect = tuple(round(v) for v in look["window"]["rect"])
        check_cut.check_shadow(report, canvas.frame(), rect, look)
        return [(row["status"], row["item"]) for row in report.rows]

    def test_the_looks_own_shadow_passes_and_no_shadow_fails(self):
        for name in ("house", "paper", "midnight"):
            # The built-in windows sit 28 to 36 px from the bottom edge, too close to measure (see the
            # next test), so the measurement is tested on each look's shadow under a window with room.
            look = looks.deep_merge(LOOKS[name], {"window": {"rect": [96, 48, 1728, 886]}})
            with self.subTest(look=name):
                self.assertEqual(self.rows(look, window_canvas(look)), [("PASS", "W5")])
                self.assertEqual(self.rows(look, window_canvas(look, shadow=False)), [("FAIL", "W5")])

    def test_a_window_near_the_bottom_edge_is_left_to_the_eye(self):
        for name in ("house", "paper", "midnight", "mono"):
            with self.subTest(look=name):
                self.assertEqual(self.rows(LOOKS[name], window_canvas(LOOKS[name])), [("LOOK", "W5")])

    def test_a_shadow_too_faint_to_measure_on_its_field_is_a_look_line(self):
        look = looks.effective({"window": {"shadow": "0 30px 80px rgba(0,0,0,0.6)"},
                                "brand": {"background": {"base": "#020202"}}})
        self.assertEqual(self.rows(look, window_canvas(look)), [("LOOK", "W5")])


class TitleInkInEveryLook(unittest.TestCase):
    def test_a_dark_look_counts_its_light_ink_not_its_field(self):
        look = LOOKS["midnight"]
        blank = Canvas(rgb("#0A0A0A")).glow(1300, 380, 520, 320, (90, 50, 25))  # a warm glow, no title
        self.assertEqual(check_cut.ink_present(blank.frame(), (380, 700), look, check_cut.INK_FAINT), 0)
        title = Canvas(rgb("#0A0A0A")).text(300, 450, 1200, 120, (242, 242, 242))
        self.assertGreater(check_cut.ink_present(title.frame(), (380, 700), look), 200)

    def test_a_light_look_counts_dark_ink_as_before(self):
        look = LOOKS["house"]
        self.assertEqual(check_cut.ink_present(Canvas(rgb("#E4E3E1")).frame(), (380, 700), look), 0)
        title = Canvas(rgb("#E4E3E1")).text(300, 450, 1200, 120, (26, 26, 26))
        self.assertGreater(check_cut.ink_present(title.frame(), (380, 700), look), 200)

    def test_words_revealed_one_by_one_grow_and_a_settling_blur_may_shed_a_little(self):
        self.assertTrue(check_cut.reveal_grows([0, 900, 2100, 3300, 4000]))
        self.assertTrue(check_cut.reveal_grows([0, 1500, 3000, 4100, 4050]))  # last word settles

    def test_a_title_that_appears_whole_or_fades_away_fails(self):
        self.assertFalse(check_cut.reveal_grows([4000, 4000, 4000, 4000, 4000]))
        self.assertFalse(check_cut.reveal_grows([61418, 58402, 56006, 53773, 52585]))

    def test_the_first_title_word_is_found_in_light_ink(self):
        look = LOOKS["midnight"]
        threshold, light = check_cut.ink_threshold(look, check_cut.INK_WORD)
        frame = Canvas(rgb("#0A0A0A")).box(400, 450, 300, 130, (242, 242, 242)).box(760, 450, 300, 130, (242, 242, 242))
        self.assertEqual(m.first_word_box(frame.frame(), (400, 680), threshold, light), (400, 450, 300, 130))


class TitleCapHeight(unittest.TestCase):
    def test_the_cap_height_measured_by_the_build_wins(self):
        self.assertEqual(check_cut.title_cap({"title_cap": 0.7, "brand": {"font": "fonts/Outfit.woff2"}}), 0.7)

    def test_inter_titles_use_inters_cap_height(self):
        self.assertAlmostEqual(check_cut.title_cap({}), 0.727, places=3)
        self.assertAlmostEqual(check_cut.title_cap({"brand": {"font": "inter"}}), 0.727, places=3)

    def test_an_unmeasured_product_font_has_no_bar_rather_than_inters(self):
        self.assertIsNone(check_cut.title_cap({"brand": {"font": "inter", "title_font": "fonts/Outfit.woff2"}}))
        self.assertIsNone(check_cut.title_cap({"look": LOOKS["paper"]}))  # instrument-serif titles


class TakeSizes(unittest.TestCase):
    def test_a_frame_reads_pixels_at_its_own_size(self):
        frame = Canvas((10, 10, 10), size=(2880, 1620)).box(2870, 1610, 10, 10, (200, 200, 200)).frame()
        self.assertEqual((frame.px(2875, 1615), frame.px(1919, 1079)), ((200, 200, 200), (10, 10, 10)))

    def test_storyboard_marks_land_in_the_window_for_a_2880_take(self):
        size = (2880, 1620)
        wide = Rect(0, 0, 2880, 2880 / spec.WINDOW_ASPECT)
        crop = Rect(720, 405, 1440, 1440 / spec.WINDOW_ASPECT)
        shot = Shot(0, "01", Path("a.mp4"), 0, 5, 1, 0, 150, crop, size, wide=wide, push_at=1.0)
        (_, mark), = push_marks(shot, None)
        rest = spec.WINDOW_REST
        self.assertAlmostEqual(mark.x, rest.x + rest.w / 4, places=3)
        self.assertAlmostEqual(mark.w, rest.w / 2, places=3)


def text_take(size=(1920, 1080)) -> Canvas:
    """A light page with a line of text at y 400 to 440 running from x 200 to 1700."""
    return Canvas((246, 246, 248), size).text(200, 400, 1500, 40, (30, 30, 30))


class CropEdges(unittest.TestCase):
    def test_a_side_edge_through_a_line_of_text_is_flagged(self):
        frame = text_take().gray()
        self.assertEqual(set(crop_edges.cut_edges(frame, Rect(100, 300, 900, 461.54))), {"right"})

    def test_a_crop_around_the_text_is_clean(self):
        frame = text_take().gray()
        self.assertEqual(crop_edges.cut_edges(frame, Rect(150, 300, 1600, 820.51)), {})

    def test_a_top_edge_through_the_text_is_flagged(self):
        frame = text_take().gray()
        self.assertIn("top", crop_edges.cut_edges(frame, Rect(150, 420, 1600, 600)))

    def test_an_edge_on_the_takes_own_edge_is_not_scanned(self):
        frame = Canvas((246, 246, 248)).text(0, 400, 1920, 40, (30, 30, 30)).gray()
        self.assertEqual(crop_edges.cut_edges(frame, Rect(0, 100, 1920, 984.62)), {})

    def test_the_scan_reads_the_crop_as_the_engine_widens_it(self):
        frame = Canvas((246, 246, 248)).text(640, 500, 120, 40, (30, 30, 30)).gray()
        asked = Rect(800, 400, 300, 300)  # its own edges sit clear of the text at x 640 to 760
        self.assertEqual(crop_edges.cut_edges(frame, asked), {})
        shown = crop_edges.window_crop(asked, (1920, 1080), 1.95)
        self.assertEqual((round(shown.x), round(shown.w)), (658, 585))
        self.assertEqual(set(crop_edges.cut_edges(frame, shown)), {"left"})

    def test_takes_of_any_size_are_scanned(self):
        frame = text_take((2880, 1620)).gray()
        self.assertEqual(set(crop_edges.cut_edges(frame, Rect(100, 300, 900, 461.54))), {"right"})


class CheckCutCropEdges(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.demo = Path(self.tmp.name) / "acme"
        (self.demo / "recordings" / "raw").mkdir(parents=True)
        (self.demo / "recordings" / "exports").mkdir()
        self.exports = self.demo / "recordings" / "exports"

    def plan(self, crop):
        (self.demo / "recordings" / "raw" / "01-home-t1.mp4").write_bytes(b"not read: the grab is a stand-in")
        shot = {"scene": "01", "start": 2.0, "end": 6.0, "tight": False, "opens": "crop", "continues": False,
                "take": "../raw/01-home-t1.mp4", "take_size": [1920, 1080], "crop": crop, "trim_in": 1.0, "speed": 1}
        return {"shots": [shot], "look": LOOKS["house"]}

    def rows(self, plan, grab):
        report = check_cut.Report()
        check_cut.check_crop_edges(report, plan, self.exports, self.demo, grab)
        return report.rows

    def test_a_crop_edge_through_text_is_a_warning_naming_scene_edge_and_time(self):
        frame = text_take().gray()
        rows = self.rows(self.plan([100, 300, 900, 461.54]), lambda take, t, size: frame)
        self.assertEqual([(r["status"], r["item"]) for r in rows], [("WARN", "W10")])
        self.assertRegex(rows[0]["text"], r"^scene 01 at \d+\.\d\ds: the right edge of crop \[100, 300, 900, 462\]")

    def test_clean_crops_pass(self):
        frame = text_take().gray()
        rows = self.rows(self.plan([150, 300, 1600, 820.51]), lambda take, t, size: frame)
        self.assertEqual([(r["status"], r["item"]) for r in rows], [("PASS", "W10")])

    def test_cut_time_maps_onto_the_take_through_trim_and_speed(self):
        seen = []
        self.rows(self.plan([150, 300, 1600, 820.51]), lambda take, t, size: seen.append(t) or text_take().gray())
        self.assertAlmostEqual(seen[0], 1.0)
        self.assertAlmostEqual(seen[-1], 1.0 + 4.0 - 1 / 30)

    def test_a_take_outside_the_demo_folder_fails(self):
        plan = self.plan([150, 300, 1600, 820.51])
        plan["shots"][0]["take"] = "../../../../elsewhere.mp4"
        rows = self.rows(plan, lambda take, t, size: text_take().gray())
        self.assertEqual((rows[0]["status"], rows[0]["item"]), ("FAIL", "W10"))

    def test_an_older_plan_reads_crops_from_demo_json_widened_by_the_engine(self):
        take = self.demo / "recordings" / "raw" / "01-home-t1.mp4"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0xF6F6F8:s=640x360:r=30:d=3",
                        "-vf", "drawbox=x=100:y=150:w=400:h=24:c=0x1E1E1E:t=fill,"
                        "drawgrid=x=100:y=150:w=6:h=6:t=2:c=0xF6F6F8",
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p", str(take)],
                       check=True)
        (self.demo / "demo.json").write_text(json.dumps({
            "title": "Acme", "sequence": [{"scene": "01", "stem": "01-home", "crop": [60, 180, 849, 435.39],
                                           "trim": [0.2, 2.5]}]}))
        plan = {"shots": [{"scene": "01", "start": 0.0, "end": 2.3, "tight": False, "opens": "crop",
                           "continues": False}], "look": LOOKS["house"]}
        rows = self.rows(plan, crop_edges.grab_gray)
        self.assertEqual([(r["status"], r["item"]) for r in rows], [("WARN", "W10")])
        self.assertIn("right edge", rows[0]["text"])



class CheckCutReadability(unittest.TestCase):
    """W11: a scene zoomed in too far, at rest or at a zoom's peak, FAILs; the take's encode size does
    not change the verdict."""
    def rows(self, crop, take_size=(1920, 1080), zooms=()):
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(tmp) / "acme"
            (demo / "recordings" / "raw").mkdir(parents=True)
            (demo / "recordings" / "exports").mkdir()
            (demo / "recordings" / "raw" / "01-home-t1.mp4").write_bytes(b"not read")
            shot = {"scene": "01", "start": 2.0, "end": 9.0, "tight": True, "opens": "crop", "continues": False,
                    "take": "../raw/01-home-t1.mp4", "take_size": list(take_size), "crop": crop, "trim_in": 0,
                    "speed": 1}
            plan = {"shots": [shot], "look": LOOKS["house"], "runs": [{"zooms": list(zooms)}]}
            report = check_cut.Report()
            check_cut.check_readability(report, plan, demo / "recordings" / "exports", demo)
            return [(r["status"], r["item"], r["text"]) for r in report.rows]

    def test_a_tight_crop_fails_as_zoomed_in(self):
        rows = self.rows([540, 150, 840, 430.77])
        self.assertEqual([r[:2] for r in rows], [("FAIL", "W11")])
        self.assertIn("zoomed in too far", rows[0][2])
        self.assertIn("2.92x", rows[0][2])  # 1840 px window / (840 take px * 0.75 CSS px each)

    def test_a_wide_enough_crop_passes_at_any_encode_size(self):
        self.assertEqual([r[:2] for r in self.rows([300, 120, 1320, 677])], [("PASS", "W11")])
        self.assertEqual([r[:2] for r in self.rows([450, 180, 1980, 1015.5], (2880, 1620))], [("PASS", "W11")])

    def test_a_zoom_peak_past_2_1x_fails(self):
        zooms = [{"start": 4.0, "scale": 1.8}]
        rows = self.rows([300, 120, 1320, 677], zooms=zooms)
        self.assertEqual([r[:2] for r in rows], [("PASS", "W11"), ("FAIL", "W11")])
        self.assertIn("3.35x", rows[1][2])  # 1840 / (1320 * 0.75) at rest, times the 1.8x zoom
        rows = self.rows([300, 120, 1320, 677], zooms=[{"start": 4.0, "scale": 1.1}])  # 1.86x at rest, 2.04x at the peak
        self.assertEqual([r[0] for r in rows], ["PASS", "PASS"])



class CheckCutInsideZoom(unittest.TestCase):
    """Z1, inside style: through a zoom the window must stay at its rest rect; a window that grows or
    moves (the old camera look) FAILs. The zoom itself is read from plan.json."""
    ZOOM = {"start": 4.0, "landed": 4.8, "out": 7.8, "end": 8.6, "scale": 1.5, "scene": "01",
            "shows": [100.0, 60.0, 880.0, 451.25]}

    def rows(self, look, drawn_rect=None, zoom=None):
        drawn = {**look, "window": {**look["window"], "rect": drawn_rect or look["window"]["rect"]}}
        frame = window_canvas(drawn).frame()
        shot = {"scene": "01", "start": 2.0, "end": 12.0, "crop": [0.0, 0.0, 1320.0, 676.88]}
        plan = {"look": look, "shots": [shot], "runs": []}
        report, saved = check_cut.Report(), []
        check_cut.check_inside_zoom(report, (0, 0), zoom or self.ZOOM, plan, lambda t: frame,
                                    lambda name, t: saved.append(name))
        self.assertTrue(saved == ["20-run0-zoom0-peak"] or (zoom or self.ZOOM)["scale"] <= 1, saved)
        return [(r["status"], r["item"], r["text"]) for r in report.rows]

    def test_a_window_at_rest_through_the_zoom_passes_in_every_look(self):
        for name, look in LOOKS.items():
            with self.subTest(look=name):
                rows = self.rows(look)
                self.assertEqual([r[:2] for r in rows], [("PASS", "Z1"), ("PASS", "Z2-Z3"), ("LOOK", "Z2-Z3"),
                                                         ("PASS", "Z4"), ("PASS", "Z5")], rows)

    def test_the_built_in_looks_zoom_inside_the_window(self):
        self.assertEqual({look["zoom"]["style"] for look in LOOKS.values()}, {"inside"})

    def test_a_window_that_grows_or_moves_during_the_zoom_fails(self):
        look = LOOKS["house"]
        x, y, w, h = look["window"]["rect"]
        grown = [round(960 - w * 0.54), round(500 - h * 0.54), round(w * 1.08), round(h * 1.08)]
        for drawn in (grown, [x + 30, y, w, h], [x, y + 20, w, h]):
            rows = self.rows(look, drawn)
            self.assertEqual(rows[0][:2], ("FAIL", "Z1"), (drawn, rows))
            self.assertIn("at the peak", rows[0][2])

    def test_a_peak_wider_than_the_crop_over_the_scale_passes_it_kept_its_box_in_view(self):
        rows = self.rows(LOOKS["house"], zoom={**self.ZOOM, "shows": [100.0, 60.0, 1100.0, 564.07]})
        self.assertEqual([r[:2] for r in rows][:2], [("PASS", "Z1"), ("PASS", "Z2-Z3")], rows)

    def test_a_peak_tighter_than_the_scale_or_outside_the_crop_fails(self):
        for shows in ([100.0, 60.0, 600.0, 307.67], [900.0, 60.0, 880.0, 451.25]):
            rows = self.rows(LOOKS["house"], zoom={**self.ZOOM, "shows": shows})
            self.assertEqual([r[:2] for r in rows][:2], [("PASS", "Z1"), ("FAIL", "Z2-Z3")], rows)

    def test_a_skipped_zoom_is_a_pass_without_measuring(self):
        rows = self.rows(LOOKS["house"], zoom={**self.ZOOM, "scale": 1.0})
        self.assertEqual([r[:2] for r in rows], [("PASS", "Z9")])


class CheckCutPadding(unittest.TestCase):
    """W12: a crop that leaves over 30% of the window as empty page fails and names a crop that hugs
    the app; a small app that cannot fill the window within W11's cap passes."""
    def rows(self, crop, app):
        page = Canvas((244, 244, 246)).box(*app, (255, 255, 255)).text(app[0] + 40, app[1] + 40, app[2] - 80, 30,
                                                                         (40, 40, 40))
        frame = page.gray()
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(tmp) / "acme"
            (demo / "recordings" / "raw").mkdir(parents=True)
            (demo / "recordings" / "exports").mkdir()
            (demo / "recordings" / "raw" / "01-home-t1.mp4").write_bytes(b"not read")
            shot = {"scene": "01", "start": 0.0, "end": 4.0, "tight": False, "opens": "crop", "continues": False,
                    "take": "../raw/01-home-t1.mp4", "take_size": [1920, 1080], "crop": crop, "trim_in": 0,
                    "speed": 1}
            report = check_cut.Report()
            check_cut.check_padding(report, {"shots": [shot], "look": LOOKS["house"]},
                                    demo / "recordings" / "exports", demo, lambda take, t, size: frame)
            return [(r["status"], r["item"], r["text"]) for r in report.rows]

    def test_a_crop_with_lots_of_empty_page_fails_and_names_a_hugging_crop(self):
        rows = self.rows([0, 0, 1920, 1068.5], (300, 150, 1300, 640))
        self.assertEqual([r[:2] for r in rows], [("FAIL", "W12")])
        self.assertIn("Tighten its crop to about [248, 79, 1404, 781]", rows[0][2])

    def test_a_crop_that_hugs_the_app_passes(self):
        rows = self.rows([248, 110, 1404, 720], (300, 150, 1300, 640))
        self.assertEqual([r[:2] for r in rows], [("PASS", "W12")])

    def test_a_small_app_at_the_w11_cap_passes_with_a_note(self):
        rows = self.rows([384, 70, 1152, 591], (660, 200, 600, 300))
        self.assertEqual([r[:2] for r in rows], [("PASS", "W12")])
        self.assertIn("as far as W11 allows", rows[0][2])


if __name__ == "__main__":
    unittest.main(verbosity=1)
