# Quality gates

A demo that shows something a viewer cannot repeat is worse than no demo. These gates sit between
the stages. Each one has a "done when" line; do not start the next stage until it is true.

## 1. Claims list (end of planning)

Write down every claim the video makes ("one click", "no API keys", "paid in seconds"). Each claim
needs a shot that proves it. A claim the footage cannot show is cut from the script, not softened.
The list goes in `handoff.json` `brief.claims` and is ticked against the footage before sending.

Every person on screen has a name and a role, and the script introduces each one.

Done when: every claim maps to a scene in the shot list.

## 2. Test sweep (before any take)

**Test the product**
- If you run your own copy (`app/`), its test suite passes.
- Run each scene's action off camera, in order, from a freshly reset state. Every scene ends in the
  expected visible state, waited for on a real UI signal, not a sleep.
- Run each edge-case scene too (decline, cancel, missing input, a wrong value). Each must end in a
  clear message, not a spinner, a raw error or an empty screen.
- Run the hero flow twice in a row. The second run must also pass: no "already exists", no stale
  drafts, no duplicate ids.
- Anything that cannot be undone (a sent email, a simulated deposit) is rehearsed on a separate
  account, never the one being filmed.

**Hunt dead ends** (anything that leaves the viewer stuck)
- Every link, button and menu the video shows or the voiceover mentions opens a real page: no 404,
  no "coming soon", no login wall for a public viewer, no admin-only screen shown as a normal step.
- Every URL, repo, install command and product name in the script, captions, cards and end card is
  checked: `curl -sI` returns 200 or the expected redirect, the repo is visible to the audience, the
  command runs.
- Setup is complete: every credential, scope, permission, env var and toggle the viewer needs is
  shown on camera or written in the how-to script. Nothing was set up earlier, off screen, without
  saying so.
- Fresh-account check for anything a viewer would do themselves: do it once as a brand new user.
  Onboarding tours, empty states and permission prompts that only a new user sees are handled or shown.
- The video never ends mid-air: the last scene shows proof in the system of record, and the end
  card says where to get the product.

Write the result as a table in the demo README under **Test sweep**: each path, how it was checked,
pass or the fix. A failure is fixed, or the scene is cut and its claim removed.

Done when: every scene, edge case and link in the table passes.

## 3. Take review (during the shoot)

- Mark each take `keep`, `alt` or `reject` with a reason before moving to the next scene.
- Add to THROWAWAYS.md the moment something is created on camera.
- Check every secret-bearing take frame by frame across the reveal (`tile-frames.py ... every=1`).

Done when: every scene has a `keep` take and no take is still `new`.

## 4. Cold follow-through (before sending)

Follow the how-to script literally, as a stranger, with only what it says and shows, on a fresh
test account. If you get stuck, have to guess, or need something it never mentions, that is a dead
end: add the missing step to the script and the footage list, or re-shoot. Then re-check every URL
in the final scripts and cards.

Done when: the cold run reaches the end result, the voiceover fits, and every claim is ticked.

## 4b. Quality bar (before any cut is called finished)

The bar is [`../docs/quality-bar.md`](../docs/quality-bar.md): measured from a reference cut, it is
the bare minimum. Its section 4 is the checklist; `scripts/check-cut.py` runs it.

```bash
python3 -I "$P/scripts/check-cut.py" recordings/exports/<slug>-keynote-cut-narrated.mp4 --frames recordings/exports/checklist
```

The numbers it holds a cut to (same as the bar):

| Area | Bar |
| --- | --- |
| Encode | H.264 High 4.1, 1920x1080, 30 fps CFR, yuv420p tagged BT.709/tv, >= 3.5 Mbps, keyframe every 2.0 s, `moov` before `mdat`; AAC 48 kHz stereo >= 160 kbps |
| Loudness | -14 LUFS +-1, true peak <= -1 dBTP, LRA <= 15 LU; bed between lines -24 to -32 LUFS momentary; narration >= 50% of the runtime; silent last 3 s |
| Opening | frame 0 already shows the title blurring in; words reveal one by one; one accent word; 132 px hero (96 px cap); first UI by 6 s |
| Window | rest 1728x886 at (96, 48) +-4, radius 20 to 24, shadow >= 20 levels; rises to 48 in 0.7 s; window present on both sides of every cut; no shot over 8 s |
| Zoom | camera push (house 1.8x, cut down so the UI peaks at 2.4x its size, Z9), 0.8 s moves, hold 2.4 to 4.5 s; window looks: the whole window to 1794 +-10 wide, >= 40 px clear |
| Readable, not over-zoomed (W11) | UI 1.0 to 2.0x its CSS size at rest (crop >= 1152 demo.json px wide), at most 2.4x at a zoom's peak |
| Hugs the app (W12) | <= 30% of the window is empty page, unless the app is too small to fill it within W11 |
| Everything visible (V1, V2) | every highlighted element (>= 98% of it) and every zoom target is inside the visible window while shown |
| Highlights, pills | 3 px box in the brand accent, 0.1 to 0.3 s after a zoom lands; pill centred at y 996 +-3, 68 +-2 tall, 3 to 5 s, never over a zoom, statements <= 6 words |
| Ending | brand sweep, then a logo lockup held >= 3 s, last frame the logo |
| Type | the painted font is the bundled Inter (or Geist) |

`LOOK` lines need eyes: read the frames it saved (body text size and empty panels, W2; the blue
disc cursor, K1; end-card words in step with the voice, X1).

Two more checks use the same Done-when. `scripts/video-gate.py <cut>.mp4` takes any finished mp4 with
no plan (blank picture, frozen or quiet stretch, decode, audio stream), so it covers the promo,
how-to, social and ad cuts that `check-cut.py` does not. `scripts/plan-lint.py <demo>` reads only
`demo.json` before recording (numbers on screen that the voiceover does not say, three alike scenes
in a row). A FAIL is fixed; a LOOK is fixed or explained.

**The final check (always last).** Once every video is rendered, and after any re-render, run
`python3 -I "$P/scripts/final-check.py" <demo>`. It finds every finished video in the demo, runs
`check-cut.py` on the keynote cuts and `video-gate.py` plus V3 (UI text sliced off at the picture's
edge) on the rest, and writes a contact sheet of each to `recordings/exports/checklist/`. Read every
sheet: everything the story points at must be on screen, whole and readable in every video.

Done when: `final-check.py` reports 0 fail on every video, every sheet and LOOK frame read and fine,
and anything accepted below the bar is named in the final report with its measured value.

## 4c. Cold read (after the checkers pass, before the user sees it)

The one who built a cut tends to rate it higher than a fresh viewer does. So a reviewer who did not
build it checks it for facts, not looks.

- **Who:** a fresh subagent with none of the build's context, where the agent can start one.
  Otherwise the agent re-reads only the files below, as if seeing them for the first time.
- **Given:** `BRIEF.md`, `VOICEOVER.md` and a contact sheet of the finished cut:
  `bash "$P/scripts/sheet.sh" recordings/exports/<slug>-keynote-cut-narrated.mp4 recordings/exports/cold-read.png 2`
  (or the frames `check-cut.py --frames` already saved).
- **Checks:**
  - Every number, name and claim that is said or shown matches what the footage shows.
  - The narration and the on-screen text agree with each other.
  - The cut does what the brief asked, in the brief's order.
  - Nothing on screen breaks `references/secrets.md`.
- **Outcome:** a short list of findings, each with a timestamp. Fix each one, or keep it with a
  one-line reason in the wrap-up. When the builder and the reviewer disagree, the reviewer's
  concern stands until someone checks the footage.

It checks facts and logic only. Taste stays with the user.

Done when: every finding is fixed or kept with a reason in the final report.

## 5. After the edit comes back

- Save the finished videos to `<demo>/final/` and point the index at them.
- Re-time the voiceover to the finished cut, not to the rough assembly. Editors tighten: a 1:30
  assembly can come back at 1:14, and the old timing drifts.

## 6. Close out

- Delete `recordings/frames/` once takes are encoded and the reel or handoff is built, with the
  user's go-ahead (or a standing OK written in the workspace AGENTS.md). Raw takes stay.
- After sign-off, delete the throwaways and mark each row `deleted <date>` or `kept: <reason>`.
- Rotate any credential that was pasted into chat or shown on screen, even blurred.
- Set the status and the index row, then run the workspace `check.py`. It should report nothing.
