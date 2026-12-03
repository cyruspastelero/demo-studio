"""Sound cues under the narration (scripts/narration/cues.py), the ElevenLabs voice settings and
line context, and click finding for supplied takes (scripts/find-clicks.py).
Run: python3 -I tests/test_cues.py"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


narrate = load("narrate", REPO / "scripts" / "narrate.py")
find_clicks = load("find_clicks", REPO / "scripts" / "find-clicks.py")
from narration import cues  # noqa: E402  (narrate.py put scripts/ on the path)

SEQUENCE = [
    {"card": "intro", "title": "Hi"},
    {"scene": "01", "stem": "01-a"},
    {"scene": "02", "stem": "02-b", "cues": [{"at": 1.5, "name": "pop"}]},
    {"scene": "03", "stem": "02-b", "wide": False, "cues": [{"at": 0.5, "name": "success", "gain": -18}]},
    {"card": "outro", "title": "Bye"},
]
TIMINGS = [narrate.ItemTiming("card-intro", 0.0, 2.0), narrate.ItemTiming("01", 2.0, 5.0),
           narrate.ItemTiming("02", 7.0, 4.0), narrate.ItemTiming("03", 11.0, 3.0),
           narrate.ItemTiming("card-outro", 14.0, 3.0)]


class PlanCues(unittest.TestCase):
    def test_every_new_page_gets_a_quiet_swish_just_before_it_lands(self):
        swishes = [c for c in cues.plan_cues(SEQUENCE, TIMINGS, 17.0) if c.name == "swish"]
        self.assertEqual([round(c.at, 2) for c in swishes], [1.85, 6.85])  # not the continuing scene 03
        self.assertTrue(all(c.gain_db == cues.PAGE_GAIN_DB for c in swishes))

    def test_item_cues_count_from_the_item_start(self):
        planned = {c.name: c for c in cues.plan_cues(SEQUENCE, TIMINGS, 17.0)}
        self.assertAlmostEqual(planned["pop"].at, 8.5)
        self.assertEqual(planned["pop"].gain_db, cues.CUE_GAIN_DB)
        self.assertAlmostEqual(planned["success"].at, 11.5)
        self.assertEqual(planned["success"].gain_db, -18)

    def test_page_swish_can_be_turned_off(self):
        planned = cues.plan_cues(SEQUENCE, TIMINGS, 17.0, {"page_change": False})
        self.assertEqual(sorted(c.name for c in planned), ["pop", "success"])

    def test_unknown_sound_names_the_kit(self):
        bad = [*SEQUENCE[:2], {"scene": "02", "stem": "02-b", "cues": [{"at": 1, "name": "boom"}]}]
        with self.assertRaises(narrate.NarrateError) as caught:
            cues.plan_cues(bad, TIMINGS[:3], 17.0)
        self.assertIn("pop", str(caught.exception.fixes))

    def test_a_cue_after_its_item_ends_is_refused(self):
        bad = [*SEQUENCE[:2], {"scene": "02", "stem": "02-b", "cues": [{"at": 9, "name": "pop"}]}]
        with self.assertRaises(narrate.NarrateError):
            cues.plan_cues(bad, TIMINGS[:3], 17.0)

    def test_a_loud_cue_is_refused(self):
        bad = [*SEQUENCE[:2], {"scene": "02", "stem": "02-b", "cues": [{"at": 1, "name": "pop", "gain": 6}]}]
        with self.assertRaises(narrate.NarrateError):
            cues.plan_cues(bad, TIMINGS[:3], 17.0)

    def test_every_schema_sound_is_in_the_kit(self):
        schema = json.loads((REPO / "schemas" / "demo.schema.json").read_text())
        self.assertEqual(set(schema["$defs"]["cue"]["properties"]["name"]["enum"]), cues.kit_sounds())


class MixGraph(unittest.TestCase):
    def test_cues_are_mixed_after_the_voice_without_apad(self):
        planned = cues.plan_cues(SEQUENCE, TIMINGS, 17.0)
        graph = narrate.mix_filter([(0.3, 2.0)], 17.0, None, 0.2, cues=planned, cue_input=2)
        self.assertIn("[voice][cues]amix=inputs=2:normalize=0:duration=first[cued]", graph)
        self.assertIn("adelay=8500|8500", graph)  # the pop
        self.assertIn("volume=-24.0dB", graph)  # the page swish
        self.assertNotIn("apad,atrim=0:17.000[cues]", graph)  # apad after asplit hangs ffmpeg

    def test_one_input_per_sound_in_input_order(self):
        planned = cues.plan_cues(SEQUENCE, TIMINGS, 17.0)
        names = cues.cue_inputs(planned)
        self.assertEqual(names, ["pop", "success", "swish"])
        graph = cues.cue_chain(5, planned)
        self.assertIn("[5:a]", graph)  # pop
        self.assertIn("[7:a]", graph)  # swish
        self.assertIn("asplit=2", graph)  # two swishes from one input

    def test_no_cues_means_no_cue_stage(self):
        self.assertNotIn("[cues]", narrate.mix_filter([(0.3, 2.0)], 14.0, None, 0.2))

    def test_the_mix_renders_with_ffmpeg(self):
        planned = cues.plan_cues(SEQUENCE, TIMINGS, 17.0)
        with tempfile.TemporaryDirectory() as tmp:
            line = Path(tmp) / "line.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=220:d=1.5", str(line)], check=True)
            graph = narrate.mix_filter([(0.3, 1.8)], 17.0, None, 0.2, cues=planned, cue_input=2)
            inputs = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=17", "-i", str(line)]
            for name in cues.cue_inputs(planned):
                inputs += ["-i", str(cues.KIT / f"{name}.wav")]
            out = Path(tmp) / "mix.wav"
            result = subprocess.run(["ffmpeg", "-v", "error", *inputs, "-filter_complex", graph, "-map", "[out]",
                                     str(out)], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr[-500:])
            self.assertTrue(out.stat().st_size > 0)


class ElevenLabsVoice(unittest.TestCase):
    KEY = "test-key-not-real"

    def test_style_speed_and_boost_are_sent_only_when_set(self):
        plain = narrate.Voice.from_config({})
        self.assertEqual(set(narrate.eleven_settings(plain)), {"stability", "similarity_boost"})
        tuned = narrate.Voice.from_config({"elevenlabs": {"style": 0.25, "speed": 1.05, "use_speaker_boost": True}})
        self.assertEqual(narrate.eleven_settings(tuned)["style"], 0.25)
        self.assertEqual(narrate.eleven_settings(tuned)["speed"], 1.05)
        self.assertTrue(narrate.eleven_settings(tuned)["use_speaker_boost"])

    def test_each_line_carries_the_lines_around_it(self):
        voice = narrate.Voice.from_config({})
        lines = [narrate.Line(n, f"k{n}", text, 0, 3) for n, text in enumerate(["One.", "Two.", "Three."], 1)]
        middle = narrate.with_context(lines, voice)[1]
        self.assertEqual((middle.before, middle.after), ("One.", "Three."))
        body = json.loads(narrate.build_tts_request(middle.text, voice, self.KEY, middle.before, middle.after).data)
        self.assertEqual((body["previous_text"], body["next_text"]), ("One.", "Three."))

    def test_context_can_be_turned_off(self):
        voice = narrate.Voice.from_config({"elevenlabs": {"context": False}})
        lines = [narrate.Line(1, "a", "One.", 0, 3), narrate.Line(2, "b", "Two.", 3, 3)]
        self.assertEqual(narrate.with_context(lines, voice), lines)

    def test_context_is_part_of_the_cache_key(self):
        voice = narrate.Voice.from_config({})
        folder = Path("/cache")
        self.assertNotEqual(narrate.eleven_cache_path("Two.", voice, folder, "One.", ""),
                            narrate.eleven_cache_path("Two.", voice, folder))
        self.assertEqual(narrate.eleven_cache_path("Two.", voice, folder), narrate.eleven_cache_path("Two.", voice, folder, "", ""))


class FindClicks(unittest.TestCase):
    def take(self, folder: Path) -> Path:
        """3 s of grey with a white panel that appears at 1.5 s, like a menu opening on a click."""
        path = folder / "01-supplied-t1.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=640x360:d=3:r=30",
                        "-vf", "drawbox=x=100:y=80:w=300:h=200:color=white:t=fill:enable='gte(t,1.5)'",
                        "-pix_fmt", "yuv420p", str(path)], check=True)
        return path

    def test_a_sudden_change_is_a_candidate_just_before_it_shows(self):
        with tempfile.TemporaryDirectory() as tmp:
            take = self.take(Path(tmp))
            found = find_clicks.candidates(find_clicks.changes(find_clicks.frames(take, 0, 3, None), 0), 0.01)
            self.assertEqual(len(found), 1)
            self.assertAlmostEqual(found[0][0], 1.45, delta=0.1)

    def test_write_saves_sorted_seconds_next_to_the_take(self):
        with tempfile.TemporaryDirectory() as tmp:
            take = self.take(Path(tmp))
            target = find_clicks.write(take, "2.0, 1.45")
            self.assertEqual(target.name, "01-supplied-t1.clicks.json")
            self.assertEqual(json.loads(target.read_text()), [1.45, 2.0])

    def test_write_refuses_a_second_outside_the_take(self):
        with tempfile.TemporaryDirectory() as tmp:
            take = self.take(Path(tmp))
            with self.assertRaises(SystemExit):
                find_clicks.write(take, "1.0,9.5")


if __name__ == "__main__":
    unittest.main()
