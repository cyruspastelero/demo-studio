"""Behaviour of scripts/storyboard.py: where each scene's picture comes from before anything is recorded,
which composed frames it keeps (the whole page, then the zoom or the crop), the page it writes, and
the --serve server that saves the user's comments to storyboard/comments.json.
The full render runs in tests/smoke.sh. Run: python3 -I tests/test_storyboard.py"""

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import demolib as lib  # noqa: E402
from keynote import spec  # noqa: E402
from keynote.storyboard_comments import make_server  # noqa: E402
from keynote.preview_choices import AUTO, BEDS, MUSIC_LIBRARY, TONES, VIBES, apply_choices, music_source, read_choices  # noqa: E402
from keynote.storyboard_page import Frame, LookOption, Options, page  # noqa: E402
from keynote.timeline import build_plan  # noqa: E402


def load_storyboard():
    module_spec = importlib.util.spec_from_file_location("storyboard", REPO / "scripts" / "storyboard.py")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


storyboard = load_storyboard()
TIGHT = [500, 100, 900, 460]
SEQUENCE = [
    {"card": "intro", "kind": "hero", "title": "Invoices <fast>", "subtitle": "Acme"},
    {"scene": "01", "stem": "01-a", "trim": [0, 6], "crop": TIGHT, "voiceover": "Open the inbox.",
     "callouts": [{"at": 3.2, "dur": 2.4, "text": "The deal is agreed."}]},
    {"scene": "02", "stem": "02-b", "trim": [0, 8], "crop": TIGHT,
     "zooms": [{"at": 2.5, "focus": [900, 300], "dur": 2.5}], "highlights": [{"rect": [800, 280, 200, 30]}]},
    {"card": "end", "title": "Acme Invoice Bot", "outro": 3.5},
]
PROBE = lambda path: (12.0, (1920, 1080))  # noqa: E731


def plan_for(sequence):
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "recordings" / "raw"
        raw.mkdir(parents=True)
        for item in sequence:
            if "stem" in item:
                (raw / f"{item['stem']}-t1.mp4").write_bytes(b"x")
        return build_plan({"title": "Acme", "sequence": sequence}, raw, PROBE)


class SceneLength(unittest.TestCase):
    def test_a_trimmed_scene_needs_its_take_up_to_the_out_point(self):
        self.assertEqual(storyboard.scene_seconds({"trim": [1.0, 7.5]}), 7.5)

    def test_an_untrimmed_scene_lasts_about_as_long_as_its_voiceover(self):
        self.assertEqual(storyboard.scene_seconds({}), storyboard.MIN_SCENE)
        line = " ".join(["word"] * 25)  # 10 s at 2.5 words a second, plus a second of air
        self.assertAlmostEqual(storyboard.scene_seconds({"voiceover": line}), 11.0)


class LookSamples(unittest.TestCase):
    def test_a_look_sample_leaves_out_the_demos_own_outro_clip(self):
        cfg = {"title": "Acme", "sequence": SEQUENCE, "outro_clip": {"file": "assets/outro.mov"}}
        sample = storyboard.sample_config(cfg, "paper", True)
        self.assertNotIn("outro_clip", sample)
        self.assertEqual([i.get("card") or i["scene"] for i in sample["sequence"]], ["intro", "02"])


class Frames(unittest.TestCase):
    def setUp(self):
        self.plan = plan_for(SEQUENCE)
        self.wanted = storyboard.wanted_frames(self.plan)

    def kinds(self):
        return [(item.key, kind) for item, kind, *_ in self.wanted]

    def test_each_scene_shows_the_whole_page_then_its_zoom_or_crop_and_the_cards_show_too(self):
        self.assertEqual(self.kinds(), [("card-intro", "card"), ("01", "wide"), ("01", "crop"), ("02", "wide"),
                                        ("02", "zoom"), ("card-end", "card"), ("card-end", "outro")])

    def test_the_wide_frame_is_before_the_push_and_marks_the_crop(self):
        shot = self.plan.shots[0]
        _, _, _, t, marks = self.wanted[1]
        self.assertLess(t, (shot.start / spec.FPS) + shot.push_at)
        self.assertGreater(t, (shot.start / spec.FPS) + spec.ENTRY_SECONDS)  # the window is at rest
        self.assertEqual(marks[0][0], "crop")

    def test_the_zoom_frame_has_the_box_in_and_the_wide_frame_marks_the_target(self):
        run = self.plan.runs[0]
        zoom = run.zooms[0]
        _, _, _, t, _ = self.wanted[4]
        self.assertGreater(t, run.start / spec.FPS + zoom.landed + spec.HIGHLIGHT_DELAY + spec.HIGHLIGHT_IN)
        self.assertLess(t, run.start / spec.FPS + zoom.out_start)
        self.assertEqual([m[0] for m in self.wanted[3][4]], ["crop", "target"])

    def test_the_crop_frame_waits_for_the_pill(self):
        _, _, _, t, _ = self.wanted[2]
        pill = self.plan.callouts[0]
        self.assertTrue(pill.start < t < pill.end)


LOOKS = (LookOption("house", "House look", "The default <b>.", (Path("looks/house-1.png"),), current=True),
         LookOption("paper", "Paper", "Editorial and calm.", (), suggested=True))


def page_for(sheet=False, options=None):
    plan = plan_for(SEQUENCE)
    frames = [Frame(item, kind, caption, t, Path(f"frames/{n}.png"), marks)
              for n, (item, kind, caption, t, marks) in enumerate(storyboard.wanted_frames(plan))]
    look = {"template": "house", "font": "fonts/Outfit.woff2", "title_font": "fonts/Outfit.woff2", "painted": ["Outfit"],
            "accent": "#0A6FA8", "seconds": plan.seconds, "title": "Acme <b>", "built": "2026-11-28T00:00:00+00:00"}
    return page({"title": "Acme", "sequence": SEQUENCE}, plan, frames, {"01": "the raw take"}, look,
                lambda png: str(png), sheet=sheet, options=options)


class Page(unittest.TestCase):
    def test_every_scene_and_card_has_a_comment_box_plus_one_for_the_whole_video(self):
        html = page_for()
        for key in ("overall", "card-intro", "01", "02", "card-end"):
            self.assertEqual(html.count(f'data-comment="{key}"'), 1, key)
        self.assertEqual(html.count("<textarea"), 5)
        self.assertIn("Comment on this scene (Scene 01)", html)
        self.assertIn("Copy for the agent", html)

    def test_the_page_ends_with_the_two_ways_to_finish(self):
        html = page_for()
        self.assertGreater(html.index('id="approve"'), html.index("End card: Acme"))
        self.assertIn('data-decision="approved"', html)
        self.assertIn('data-decision="changes"', html)
        self.assertIn("Approve and record", html)
        self.assertIn("Nothing is recorded until you approve", html)

    def test_once_the_takes_are_recorded_approving_starts_the_cut(self):
        html = page_for(options=Options(recorded=True))
        self.assertIn("Approve and cut the video", html)
        self.assertIn("Nothing is cut until you approve", html)

    def test_look_colours_and_vibe_can_each_be_picked_or_left_to_the_agent(self):
        html = page_for(options=Options(looks=LOOKS))
        for group in ("look", "colours", "vibe", "music"):
            self.assertEqual(html.count(f'name="choice-{group}" value="{AUTO}" checked'), 1, group)
        for look in LOOKS:
            self.assertIn(f'name="choice-look" value="{look.id}"', html)
        for tone in TONES:
            self.assertIn(f'name="choice-colours" value="{tone}"', html)
        for vibe in VIBES:
            self.assertIn(f'name="choice-vibe" value="{vibe}"', html)
        self.assertEqual(html.count(" checked"), 4)  # only the four "You decide"
        self.assertIn('src="looks/house-1.png"', html)
        self.assertIn("it would pick Paper", html)
        self.assertIn("The default &lt;b&gt;.", html)

    def test_music_offers_each_free_bed_to_listen_to_no_music_or_your_own_file(self):
        html = page_for(options=Options(looks=LOOKS))
        self.assertGreaterEqual(len(BEDS), 4)
        for bed in BEDS:
            self.assertIn(f'name="choice-music" value="{bed.id}"', html)
            self.assertIn(f'<audio controls preload="none" src="music/{bed.id}.mp3"', html)
        self.assertIn('name="choice-music" value="none"', html)
        self.assertIn('name="choice-music" value="own"', html)
        self.assertIn('type="file" id="own-music" accept="audio/mpeg,audio/mp4,audio/x-m4a,audio/wav,.mp3,.m4a,.wav"', html)

    def test_the_agents_notes_are_shown_escaped(self):
        html = page_for(options=Options(notes="Create: one <draft> invoice"))
        self.assertIn("What the agent will do", html)
        self.assertIn("one &lt;draft&gt; invoice", html)
        self.assertNotIn("What the agent will do", page_for())

    def test_the_contact_sheet_has_no_comment_boxes_or_script(self):
        html = page_for(sheet=True)
        self.assertNotIn("<textarea", html)
        self.assertNotIn("<script", html)
        self.assertNotIn('id="approve"', html)
        self.assertNotIn('type="radio"', html)

    def test_the_page_lists_every_item_in_order_and_escapes_text(self):
        html = page_for()
        self.assertNotIn("<fast>", html)
        self.assertIn("Invoices &lt;fast&gt;", html)
        self.assertIn("Acme &lt;b&gt;: preview", html)
        self.assertIn("Open the inbox.", html)
        self.assertIn("The deal is agreed.", html)
        self.assertIn("font fonts/Outfit.woff2", html)
        order = [html.index(k) for k in ("Title card: Invoices", "Scene 01", "Scene 02", "End card: Acme")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(html.count('<div class="mark '), 3)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
class Pictures(unittest.TestCase):
    def test_without_takes_a_scene_uses_its_scout_screenshot_or_a_placeholder(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(tmp)
            (demo / "recordings" / "scout").mkdir(parents=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=1440x810",
                            "-frames:v", "1", str(demo / "recordings" / "scout" / "01-a.png")], check=True)
            cfg = {"title": "Acme", "sequence": SEQUENCE}
            raw, sources = storyboard.prepare_takes(cfg, demo, demo / "storyboard" / ".work")
            self.assertEqual(sources, {"01": "the scout screenshot recordings/scout/01-a.png",
                                       "02": "no picture yet (placeholder)"})
            take = raw / "01-a-t1.mp4"
            self.assertEqual(lib.probe_size(take), (1920, 1080))
            self.assertGreaterEqual(lib.duration(take), 6.0)
            plan = build_plan(cfg, raw, lambda p: (lib.duration(p), lib.probe_size(p)))
            self.assertIsNotNone(plan.shots[0].wide)

    def test_with_every_take_recorded_it_reads_the_real_takes(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(tmp)
            raw = demo / "recordings" / "raw"
            raw.mkdir(parents=True)
            for stem in ("01-a", "02-b"):
                (raw / f"{stem}-t1.mp4").write_bytes(b"x")
            found, sources = storyboard.prepare_takes({"title": "Acme", "sequence": SEQUENCE}, demo, demo / "w")
            self.assertEqual(found, raw)
            self.assertEqual(set(sources.values()), {"the raw take"})


class Comments(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        (self.folder / "index.html").write_text("<p>board</p>")
        self.server = make_server(self.folder)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.folder)

    def request(self, path, body=None, kind="application/json", host=None):
        request = urllib.request.Request(self.base + path, data=body, method="POST" if body is not None else "GET")
        if body is not None:
            request.add_header("Content-Type", kind)
        if host:
            request.add_header("Host", host)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            with error:
                return error.code, error.read()

    def saved(self):
        return json.loads((self.folder / "comments.json").read_text())

    def test_posted_comments_are_written_to_comments_json_without_empty_boxes(self):
        body = json.dumps({"01": "Zoom on the total", "overall": "Shorter intro", "02": "  ", "updated": "x"}).encode()
        status, _ = self.request("/comments", body)
        self.assertEqual(status, 200)
        saved = self.saved()
        self.assertEqual({k: v for k, v in saved.items() if k != "updated"}, {"01": "Zoom on the total", "overall": "Shorter intro"})
        self.assertRegex(saved["updated"], r"^\d{4}-\d\d-\d\dT")
        self.assertEqual(json.loads(self.request("/comments")[1])["01"], "Zoom on the total")

    def test_picks_are_saved_with_the_comments(self):
        body = json.dumps({"choice-look": "paper", "choice-colours": "warm", "choice-vibe": "auto", "01": "Wider"}).encode()
        self.assertEqual(self.request("/comments", body)[0], 200)
        self.assertEqual(read_choices(self.saved()), {"look": "paper", "colours": "warm", "vibe": "auto", "music": "auto"})
        self.assertIsNone(self.server.decision)

    def test_a_decision_is_saved_and_stops_the_server_so_the_agent_carries_on(self):
        served = threading.Event()
        original = self.server.shutdown
        self.server.shutdown = lambda: (original(), served.set())
        status, _ = self.request("/comments", json.dumps({"decision": "approved", "overall": "Go"}).encode())
        self.assertEqual(status, 200)
        self.assertTrue(served.wait(5), "the server did not stop after the decision")
        self.assertEqual(self.server.decision, "approved")
        self.assertEqual(self.saved()["decision"], "approved")
        report = storyboard.decision_report(self.folder, "approved")
        self.assertIn("DECISION approved", report)
        self.assertIn("PICK look: auto", report)
        self.assertIn("COMMENT overall: Go", report)

    def test_an_unknown_decision_is_refused(self):
        self.assertEqual(self.request("/comments", b'{"decision": "maybe"}')[0], 400)
        self.assertIsNone(self.server.decision)

    def test_look_samples_are_served(self):
        (self.folder / "looks").mkdir()
        (self.folder / "looks" / "paper-1.png").write_bytes(b"png")
        (self.folder / "looks" / "paper.key").write_text("k")
        self.assertEqual(self.request("/looks/paper-1.png"), (200, b"png"))
        self.assertEqual(self.request("/looks/paper.key")[0], 404)

    def test_the_free_beds_are_served_to_listen_to_and_nothing_else_from_the_library(self):
        bed = BEDS[0].id
        status, body = self.request(f"/music/{bed}.mp3")
        self.assertEqual(status, 200)
        self.assertEqual(body, (MUSIC_LIBRARY / f"{bed}.mp3").read_bytes())
        for path in ("/music/notes.json", "/music/profile.py", "/music/ad-live-funk-115.mp3", "/music/../README.md",
                     "/music/bed-nope-1.mp3"):
            self.assertEqual(self.request(path)[0], 404, path)

    def test_your_own_music_is_saved_and_played_back(self):
        mp3 = b"ID3" + b"\0" * 64
        status, body = self.request("/music", mp3, "audio/mpeg")
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(body)["file"], "music/own")
        self.assertEqual((self.folder / "music" / "own.mp3").read_bytes(), mp3)
        self.assertEqual(self.request("/music/own"), (200, mp3))
        wav = b"RIFF" + b"\0" * 4 + b"WAVE" + b"\0" * 32
        self.assertEqual(self.request("/music", wav, "audio/wav")[0], 200)
        self.assertEqual(sorted(p.name for p in (self.folder / "music").iterdir()), ["own.wav"])

    def test_an_upload_that_is_not_audio_or_comes_from_elsewhere_is_refused(self):
        for body, kind in ((b"<html>hi</html>", "audio/mpeg"), (b"ID3" + b"\0" * 8, "text/plain"),
                           (b"ID3" + b"\0" * 8, "multipart/form-data"), (b"", "audio/mpeg")):
            self.assertIn(self.request("/music", body, kind)[0], (400, 415), kind)
        self.assertEqual(self.request("/music", b"ID3", "audio/mpeg", host="evil.example:80")[0], 403)
        self.assertFalse((self.folder / "music").exists())
        self.assertEqual(self.request("/music/own")[0], 404)

    def test_bad_comments_are_refused_and_nothing_is_written(self):
        for body, kind in ((b"not json", "application/json"), (b"[1, 2]", "application/json"),
                           (b'{"01": 3}', "application/json"), (b'{"../x": "hi"}', "application/json"),
                           (json.dumps({"01": "x" * 9000}).encode(), "application/json"),
                           (b'{"01": "hi"}', "text/plain")):
            status, _ = self.request("/comments", body, kind)
            self.assertIn(status, (400, 413, 415), body[:40])
        self.assertFalse((self.folder / "comments.json").exists())

    def test_a_request_for_another_host_is_refused(self):
        status, _ = self.request("/comments", b'{"01": "hi"}', host="evil.example:80")
        self.assertEqual(status, 403)
        self.assertFalse((self.folder / "comments.json").exists())

    def test_it_serves_the_page_but_nothing_else_in_the_folder(self):
        (self.folder / "secret.txt").write_text("no")
        self.assertEqual(self.request("/"), (200, b"<p>board</p>"))
        self.assertEqual(self.request("/secret.txt")[0], 404)
        self.assertEqual(self.request("/frames/../secret.txt")[0], 404)

    def test_a_head_request_gets_the_page_headers_without_a_body(self):
        request = urllib.request.Request(self.base + "/", method="HEAD")
        with urllib.request.urlopen(request, timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Content-Length"], str(len(b"<p>board</p>")))
            self.assertEqual(response.read(), b"")


class ServerStart(unittest.TestCase):
    def test_starting_the_preview_server_does_no_dns_lookup(self):
        """http.server's server_bind calls socket.getfqdn, a reverse DNS lookup that can stall for
        many seconds on macOS (CI timed out waiting for --serve's url). Bind to 127.0.0.1 without it."""
        import socket
        from unittest import mock
        folder = Path(tempfile.mkdtemp())
        try:
            with mock.patch.object(socket, "getfqdn", side_effect=AssertionError("getfqdn called")):
                server = make_server(folder)
            self.assertEqual(server.server_address[0], "127.0.0.1")
            self.assertGreater(server.server_address[1], 0)
            server.server_close()
        finally:
            shutil.rmtree(folder)


class Choices(unittest.TestCase):
    CFG = {"title": "Acme", "template": "house", "brand": {"accent": "#0A6FA8", "ink": "#111111"}, "sequence": SEQUENCE}

    def test_you_decide_changes_nothing_and_hands_each_pick_to_the_agent(self):
        out, notes = apply_choices(self.CFG, read_choices({}), {"house", "paper"})
        self.assertEqual(out, self.CFG)
        self.assertEqual([n.split(":")[1].strip()[:10] for n in notes], ["you decide"] * 4)

    def test_a_picked_look_and_tone_are_written_and_the_plan_still_validates(self):
        for tone in TONES:
            out, notes = apply_choices(self.CFG, {"look": "paper", "colours": tone, "vibe": "calm"}, {"house", "paper"})
            self.assertEqual(out["template"], "paper")
            self.assertEqual(out["brand"]["accent"], "#0A6FA8")
            self.assertEqual(lib.validate(out, "demo"), [], tone)
            self.assertIn(VIBES["calm"]["agent"], notes[2])
        self.assertEqual(self.CFG["template"], "house")  # the input is not changed

    def test_the_product_tone_drops_a_fixed_background_so_the_accent_tints_it(self):
        dark, _ = apply_choices(self.CFG, {"colours": "dark"}, set())
        self.assertEqual(dark["brand"]["ink"], TONES["dark"]["brand"]["ink"])
        back, _ = apply_choices(dark, {"colours": "product"}, set())
        self.assertNotIn("background", back["brand"])
        self.assertNotIn("ink", back["brand"])

    def test_a_picked_free_bed_is_copied_in_as_the_narration_bed(self):
        out, notes = apply_choices(self.CFG, {"music": BEDS[0].id}, set())
        self.assertEqual(out["voice"]["music"], "music/bed.mp3")
        self.assertEqual(music_source(BEDS[0].id, None), MUSIC_LIBRARY / f"{BEDS[0].id}.mp3")
        self.assertIn(BEDS[0].name, notes[3])
        self.assertEqual(lib.validate(out, "demo"), [])

    def test_your_own_music_keeps_its_format_and_no_music_removes_the_bed(self):
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(tmp) / "own.wav"
            own.write_bytes(b"RIFF")
            out, _ = apply_choices(self.CFG, {"music": "own"}, set(), own_music=own)
            self.assertEqual(out["voice"]["music"], "music/bed.wav")
            self.assertEqual(music_source("own", own), own)
        missing, notes = apply_choices(self.CFG, {"music": "own"}, set())
        self.assertEqual(missing, self.CFG)
        self.assertIn("nothing changed", notes[3])
        cfg = {**self.CFG, "voice": {"music": "music/bed.m4a", "rate_wpm": 150}}
        quiet, _ = apply_choices(cfg, {"music": "none"}, set())
        self.assertEqual(quiet["voice"], {"rate_wpm": 150})
        self.assertIsNone(music_source("none", None))

    def test_apply_copies_the_picked_bed_into_the_demo_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            demo = Path(tmp)
            (demo / "demo.json").write_text(json.dumps(self.CFG))
            (demo / "storyboard").mkdir()
            (demo / "storyboard" / "comments.json").write_text(json.dumps({"choice-music": BEDS[0].id}))
            storyboard.apply_saved(demo / "demo.json")
            self.assertEqual(json.loads((demo / "demo.json").read_text())["voice"]["music"], "music/bed.mp3")
            self.assertEqual((demo / "music" / "bed.mp3").read_bytes(), (MUSIC_LIBRARY / f"{BEDS[0].id}.mp3").read_bytes())

    def test_an_unknown_pick_changes_nothing_and_says_so(self):
        out, notes = apply_choices(self.CFG, {"look": "neon", "colours": "plaid", "vibe": "loud", "music": "kazoo"}, {"house"})
        self.assertEqual(out, self.CFG)
        self.assertTrue(all("nothing changed" in n for n in notes))

    def test_a_look_sample_is_one_title_card_and_the_scene_with_a_zoom(self):
        sample = storyboard.sample_config({"title": "Acme", "sequence": SEQUENCE}, "paper", with_card=True)
        self.assertEqual([i.get("card") or i["scene"] for i in sample["sequence"]], ["intro", "02"])
        self.assertEqual(sample["template"], "paper")
        bare = storyboard.sample_config({"title": "Acme", "sequence": SEQUENCE}, "quiet", with_card=False)
        self.assertEqual([i.get("scene") for i in bare["sequence"]], ["02"])


class DraftSpeed(unittest.TestCase):
    def tearDown(self):
        spec.FPS, spec.BG_KEYFRAME_SECONDS = 30, 1.0

    def test_stills_land_where_they_would_at_full_speed(self):
        """The preview draws few frames a second: each kept frame must still fall inside the hold it
        shows (the whole page before the push, the zoom while it is held), not in a move."""
        storyboard.draft_speed()
        plan = plan_for(SEQUENCE)
        step = 1 / spec.FPS
        for item, kind, _, t, _ in storyboard.wanted_frames(plan):
            drawn = round(t * spec.FPS) * step
            if kind == "wide":
                start = item.start / spec.FPS
                self.assertLess(drawn, start + item.push_at + 1e-6, item.key)
            if kind == "zoom":
                run = next(r for r in plan.runs if r.zooms)
                zoom, base = run.zooms[0], run.start / spec.FPS
                self.assertGreaterEqual(drawn, base + zoom.landed - 1e-6)
                self.assertLessEqual(drawn, base + zoom.out_start + 1e-6)


class Schema(unittest.TestCase):
    def test_the_sample_plan_still_validates(self):
        self.assertEqual(lib.validate(json.loads((REPO / "samples/plan/demo.json").read_text()), "demo"), [])


if __name__ == "__main__":
    unittest.main()
