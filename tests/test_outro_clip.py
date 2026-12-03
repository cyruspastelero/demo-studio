"""A demo's own outro clip (demo.json `outro_clip`) is played exactly as given: the engine draws no
sweep, lockup or logo next to it, and the clip's pixels reach the cut uncropped, unstretched and
unrecoloured. Needs ffmpeg. Run: python3 -I tests/test_outro_clip.py"""

import dataclasses
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import demolib as lib  # noqa: E402
from keynote import outro_clip, spec  # noqa: E402
from keynote.timeline import build_plan  # noqa: E402


def load_narrate():
    module_spec = importlib.util.spec_from_file_location("narrate", REPO / "scripts" / "narrate.py")
    module = importlib.util.module_from_spec(module_spec)
    sys.modules["narrate"] = module
    module_spec.loader.exec_module(module)
    return module


W, H, FPS = spec.FRAME_W, spec.FRAME_H, spec.FPS
SEQUENCE = [{"card": "intro", "kind": "hero", "title": "Invoices", "subtitle": "Acme"},
            {"card": "end", "title": "Acme Invoice Bot", "accent": "Bot"}]


def ffmpeg(*args) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


def luma(video: Path, frame: int) -> bytes:
    """The stored brightness plane of one frame, as it is in the file (no colour conversion)."""
    out = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(video), "-vf",
                          f"select=eq(n\\,{frame}),format=yuv420p,extractplanes=y", "-frames:v", "1",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True, capture_output=True)
    return out.stdout


def column_range(plane: bytes, width: int, first: int, last: int) -> bytes:
    return b"".join(plane[row + first:row + last] for row in range(0, len(plane), width))


class Plan(unittest.TestCase):
    def plan(self, sequence=SEQUENCE, **extra):
        return build_plan({"title": "Acme", "sequence": sequence, **extra}, Path("."), lambda p: (1.0, (W, H)))

    def test_without_a_supplied_outro_an_end_card_asking_for_one_gets_the_engine_sweep_and_logo(self):
        end = self.plan([SEQUENCE[0], {**SEQUENCE[1], "outro": 4}]).cards[-1]
        self.assertGreater(end.outro_frames, 0)
        self.assertTrue(end.logo)

    def test_a_supplied_outro_turns_off_the_engine_sweep_lockup_and_logo(self):
        plan = self.plan(outro_clip={"file": "assets/outro.mov"})
        end = plan.cards[-1]
        self.assertEqual((end.outro_frames, end.logo, plan.outro_frames), (0, False, 0))

    def test_an_end_card_that_still_asks_for_a_logo_or_outro_is_told_they_are_ignored(self):
        sequence = [SEQUENCE[0], {**SEQUENCE[1], "logo": True, "outro": 4}]
        plan = self.plan(sequence, outro_clip={"file": "assets/outro.mov"})
        self.assertEqual((plan.cards[-1].outro_frames, plan.cards[-1].logo), (0, False))
        self.assertTrue(any("outro_clip" in w and "ignored" in w for w in plan.warnings))


class Config(unittest.TestCase):
    def test_the_schema_takes_a_clip_inside_the_demo_and_refuses_one_outside(self):
        cfg = {"title": "Acme", "sequence": SEQUENCE, "outro_clip": {"file": "assets/outro.mov", "start": 2}}
        self.assertEqual(lib.validate(cfg, "demo"), [])
        for bad in ({"file": "../outro.mov"}, {"file": "/tmp/outro.mov"}, {}, {"file": "a.mov", "speed": 2}):
            self.assertTrue(lib.validate({**cfg, "outro_clip": bad}, "demo"), bad)


class Clip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.demo = Path(cls.tmp.name)
        (cls.demo / "assets").mkdir()
        cls.work = cls.demo / "work"
        cls.work.mkdir()
        # The cut the engine drew: one second of flat mid grey, lossless, like composite.mkv.
        cls.cut = cls.work / "composite.mkv"
        ffmpeg("-f", "lavfi", "-i", f"color=c=0x808080:s={W}x{H}:r={FPS}:d=1", "-c:v", "libx264", "-preset",
               "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", cls.cut)
        cls.cut_frames = FPS
        common = ["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p"]
        # "Their outro": a detailed moving test picture with sound, frame-sized.
        ffmpeg("-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={FPS}:d=2", "-f", "lavfi", "-i", "sine=f=440:d=2",
               *common, "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
               "-c:a", "aac", "-shortest", cls.demo / "assets" / "outro.mp4")
        # A square one, silent.
        ffmpeg("-f", "lavfi", "-i", f"testsrc2=s=1080x1080:r={FPS}:d=1", *common, "-colorspace", "bt709",
               cls.demo / "assets" / "square.mp4")
        # One with transparency: a white block on a see-through field.
        ffmpeg("-f", "lavfi", "-i", f"color=c=black@0.0:s={W}x{H}:r={FPS}:d=1,format=rgba,"
               "drawbox=x=760:y=440:w=400:h=200:color=white@1.0:t=fill:replace=1", "-c:v", "png", cls.demo / "assets" / "alpha.mov")
        (cls.demo / "assets" / "notes.txt").write_text("not a video")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def load(self, **entry):
        return outro_clip.load({"outro_clip": entry}, self.demo)

    def test_no_outro_clip_means_none(self):
        self.assertIsNone(outro_clip.load({}, self.demo))

    def test_the_clip_is_measured_and_its_sound_noticed(self):
        clip = self.load(file="assets/outro.mp4")
        self.assertEqual((clip.seconds, clip.frames, clip.alpha, clip.audio), (2.0, 2 * FPS, False, True))
        self.assertEqual((self.load(file="assets/alpha.mov").alpha, self.load(file="assets/square.mp4").audio),
                         (True, False))

    def test_a_missing_clip_a_non_video_a_late_start_and_a_path_outside_are_refused(self):
        for entry in ({"file": "assets/gone.mp4"}, {"file": "assets/notes.txt"}, {"file": "assets/outro.mp4", "start": 1.8}):
            with self.assertRaises(outro_clip.OutroClipError, msg=entry):
                self.load(**entry)
        with self.assertRaises(lib.UnsafePath):
            self.load(file="../outro.mp4")

    def test_a_frame_sized_clip_reaches_the_cut_pixel_for_pixel(self):
        clip = self.load(file="assets/outro.mp4")
        joined = outro_clip.append(clip, self.cut, self.cut_frames, self.work)
        for n in (0, 17, clip.frames - 1):
            self.assertEqual(luma(joined, self.cut_frames + n), luma(clip.path, n), n)
        self.assertEqual(len(luma(joined, self.cut_frames + clip.frames)), 0)  # and nothing after it
        self.assertEqual(luma(joined, 5), luma(self.cut, 5))  # the cut itself is untouched

    def test_start_skips_the_head_of_the_clip_and_nothing_else(self):
        clip = self.load(file="assets/outro.mp4", start=1.0)
        joined = outro_clip.append(clip, self.cut, self.cut_frames, self.work)
        self.assertEqual(clip.frames, FPS)
        self.assertEqual(luma(joined, self.cut_frames), luma(clip.path, FPS))

    def test_a_clip_of_another_shape_is_fitted_with_bars_never_cropped_or_stretched(self):
        clip = self.load(file="assets/square.mp4")
        joined = outro_clip.append(clip, self.cut, self.cut_frames, self.work)
        frame = luma(joined, self.cut_frames + 10)
        side = (W - H) // 2
        self.assertLessEqual(max(column_range(frame, W, 0, side - 2)), 20)        # left bar is black
        self.assertLessEqual(max(column_range(frame, W, W - side + 2, W)), 20)    # right bar is black
        middle = column_range(frame, W, side, side + H)
        self.assertEqual(middle, luma(clip.path, 10))  # the picture itself is not resampled

    def test_a_see_through_clip_sits_on_the_cuts_last_frame_and_its_own_pixels_are_kept(self):
        clip = self.load(file="assets/alpha.mov")
        joined = outro_clip.append(clip, self.cut, self.cut_frames, self.work)
        frame = luma(joined, self.cut_frames + 10)
        under = luma(self.cut, self.cut_frames - 1)
        row = 540 * W
        self.assertLessEqual(abs(frame[row + 100] - under[row + 100]), 1)  # see-through part: the cut shows
        self.assertGreaterEqual(frame[row + 960], 233)                     # the block is still white

    def test_a_smaller_clip_is_scaled_up_whole_to_fit(self):
        small = dataclasses.replace(self.load(file="assets/outro.mp4"), size=(1280, 720))
        self.assertIn("scale=1920:1080", outro_clip.fit_filter(small))
        tall = dataclasses.replace(small, size=(1080, 1920))
        self.assertIn("scale=608:1080", outro_clip.fit_filter(tall))
        self.assertIn("pad=1920:1080", outro_clip.fit_filter(tall))

    def test_the_sidecar_says_where_the_clip_starts_and_validates(self):
        clip = self.load(file="assets/outro.mp4", start=0.5)
        entry = outro_clip.sidecar(clip, 12.4)
        self.assertEqual(entry, {"file": "assets/outro.mp4", "at": 12.4, "start": 0.5, "duration": 1.5, "audio": True})
        timing = {"total": 13.9, "outro": 1.5, "items": [], "outro_clip": entry}
        self.assertEqual(lib.validate(timing, "sidecars", "timing"), [])

    def test_nothing_in_the_fit_draws_on_or_recolours_the_clip(self):
        for name in ("outro.mp4", "square.mp4", "alpha.mov"):
            chain = outro_clip.fit_filter(self.load(file=f"assets/{name}"))
            for banned in ("crop", "drawtext", "drawbox", "eq=", "hue", "colorbalance", "curves", "setpts", "overlay"):
                self.assertNotIn(banned, chain)


class Sound(unittest.TestCase):
    def test_the_clips_own_sound_joins_the_mix_where_the_clip_starts(self):
        narrate = load_narrate()
        graph = narrate.mix_filter([(0.3, 2.0)], 20.0, None, 0.2, outro_input=2, outro_at=15.0, outro_from=2.0)
        self.assertIn("[2:a]atrim=start=2.000", graph)
        self.assertIn("adelay=15000|15000[outroa]", graph)
        self.assertIn("[voice][outroa]amix=inputs=2:normalize=0:duration=first[withoutro]", graph)
        self.assertNotIn("outroa", narrate.mix_filter([(0.3, 2.0)], 20.0, None, 0.2))


if __name__ == "__main__":
    unittest.main()
