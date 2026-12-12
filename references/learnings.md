# Learnings from real shoots

Hard-won gotchas. Read before the first take, and re-check when something breaks. Every line
here cost at least one re-shoot.

## Capture quality

- **Never use `page.screenshot()` loops or Playwright's video option.** Screenshots top out at
  10-24fps and look choppy; Playwright video is low bitrate and blurry. Use CDP
  `Page.startScreencast` (via `record()`), which delivers about 60fps of JPEG frames that the
  receiver caps at 30.
- **Record at DPR 2.** The MCP's default context is DPR 1, so 1920 px of UI downscaled looks soft.
  `mk-setup.sh` clones the logged-in session into a second context at 1440x810 CSS and DPR 2, giving
  2880x1620 frames that are downscaled with lanczos to 1920x1080. A 1440 CSS viewport also makes UI
  text large enough to read at 1080p. A 1920 CSS viewport made the UI too small.
- **Frames arrive with timestamps, not at a fixed rate.** Screencast only emits on repaint, so the
  encoder holds each frame until the next timestamp and holds the last one until `end.txt`.
  Frames can arrive out of order; the encoder sorts them.
- **Tab switches reset the viewport** (a take came out at 1536x857 with the side pane cut off).
  `record()` refuses to start unless the viewport is exactly 1440x810 at DPR 2, and `prep(p)` resets it.
  Always `prep(p)` right before `record()`.
- **Constantly repainting pages (terminals, consoles, video) flood the disk.** The receiver caps
  30fps and 5400 frames per take (3 min), and it refuses to start below 4 GB free. A 60s take is
  about 0.5-1 GB of JPEGs, so delete `recordings/frames/` once takes are approved.

## Secrets (the non-negotiable part)

See `secrets.md` for the full rules. In short: mask in the page, not in post; add the product's
token shapes and labels to `_project.js` before the first take; verify every frame across a
reveal; sandbox accounts only; list everything created on camera in THROWAWAYS.md.

## Playwright MCP sandbox

- The tool is `browser_run_code` in older Playwright MCP versions and `browser_run_code_unsafe` in
  newer ones. They take the same `filename`.
- `browser_run_code` only loads `filename` scripts from `<session cwd>/.playwright-mcp/`, so
  export `PLAYWRIGHT_MCP_OUT` to that path and let `mk-scene.sh` write there. Start Claude Code in
  the folder that holds your demos so the path is predictable.
- **File uploads need the media under the session cwd too.** Copy the file into the demo folder
  first; paths outside the cwd are refused.
- **The MCP intercepts file choosers.** Click the upload button in the scene, let the run end, then
  call `browser_file_upload` with the file. Do not try `setInputFiles` on a chooser the MCP owns.
- Nothing persists between run_code calls (functions, variables). That is why `mk-scene.sh` inlines
  `_project.js` + `lib.js` into every scene. Objects on `ctx` (like `ctx._demoInit`) do persist.
- **Keep run_code payloads small.** Inlining lib.js into every scene makes each call large. Install
  the helpers once per context with `mk-lib.sh` (stores them on `ctx._L`) and wrap scenes with
  `mk-scene.sh <name> --use-lib`. Re-run `_lib.run.js` after every `_setup.run.js`.
- No `require` or `import`. Talk to the local receiver with `ctx.request` (the `api` helper).
- Pages from `setContent` cannot load `file://`, so embed images as base64 data URIs.
- If `page.context().browser()` is null, the MCP runs a persistent context and a second context
  cannot be created. The user must restart the MCP (for example `--isolated` with storage state, or
  connect over CDP).
- **Put font lists in a `<style>` block with single quotes.** Double quotes inside a `style="..."`
  attribute break the font list and the page silently falls back to Times.

## Making it look human

- Always `glide()` the pointer to a target, pause about 300-600ms, then `tap()`. Never teleport-click.
- **The cursor is a big arrow that turns into a hand over clickable things** (`PROJECT.cursor = 'auto'`,
  the default; `'arrow'` or `'hand'` forces one shape). A dot or click circle reads as a screen
  recorder, not a person. The cursor is drawn into the footage and cannot be changed in the edit, so
  set it before the first take.
- **Click with `click()` or `tap()` only.** They log each press for the click sound in the mix. A
  Playwright `locator.click()` or `p.mouse.click()` on camera clicks silently and teleports the cursor.
- **Moves are eased on a slight arc** by `moveHuman` (used by `glide`, `click` and `park`). A straight
  constant-speed `p.mouse.move(..., { steps })` looks robotic, so do not call it on camera. Use
  `placeCursor(p)` to put the pointer at its resting spot before `record()` starts.
- Type with `typeHuman` (45-75ms per key). For long text (manifests, code), paste instead of typing.
  Nobody wants 40s of typing.
- **Check focus before typing in web composers.** Rich text composers (chat apps, AI chat boxes) lose
  focus after a popover or a send. Click the composer, then confirm `document.activeElement` is inside
  it before `typeHuman`, or the keystrokes go to page shortcuts.
- After an action, `park()` the pointer away from the text the viewer should read.
- Start each take with 1-1.5s of stillness and end with 2-3s of hold. Editors need handles.
- Hide clutter first: notification banners, "enable notifications", cookie bars, unread pills,
  onboarding tours (`PROJECT.clutter`). Close stray popovers before recording.
- **Clutter patterns must be specific.** Each entry is a regex tested against an element's text, so a
  short or empty one hides real UI. Use the banner's full wording.
- **Transient toasts are clutter too.** "Saved", "Syncing", "Copied" notices that flash on every
  action distract on video. Add their text to `PROJECT.clutter`.
- Wait on real UI signals (`locator.waitFor`) instead of fixed sleeps for async results (bot replies,
  API calls). Log the latency in the scene's return value. It is useful for captions and trims.

## Story, data and state

- **One consistent world.** Same workspace, channel, customer and record naming across all scenes.
  Re-shoot the whole "use" sequence in one pass so ids and numbers line up (invoice 0006 appears in
  the chat, the payment page and the dashboard).
- **Seed a dedicated demo user with realistic mock data** instead of filming a real or personal
  account. Write an idempotent seed script that touches only that user's rows, and make the numbers
  agree with the app's own formulas so the dashboard, analytics and detail pages match each other.
- **After re-seeding, re-shoot every scene that shows the changed data.** Mark scene dependencies in
  the shot list ("Depends on") so you know which ones.
- **Reset scripts between takes.** Anything a take changes (a submitted form, a started session, an
  approved request) needs a reset script so the next take starts from the same state.
- **A local helper server makes on-camera actions deterministic.** When the app picks content at
  random (quiz questions, recommendations), run a small localhost server that returns the right
  answer for what is on screen, and have the scene ask it before clicking. Bind to 127.0.0.1 only and
  keep it out of the frame.
- **Record in a timezone where time-sensitive UI looks right.** Deadlines, "only 7h left today"
  warnings, greetings and dates depend on the clock. Set `DEMO_TIMEZONE` (and `DEMO_LOCALE`) for
  `mk-setup.sh`, or `browser.timezone` in demo.json for `rec.mjs`, before the first take.
- Show the setup honestly: where the user finds it, the install, creating each credential with
  least-privilege scopes, where the secrets go, pressing Run. Viewers flagged cuts that skipped
  "how did it get there".
- Create things on camera, then delete them afterwards (THROWAWAYS.md), rather than faking the steps.
- **Run only one instance of any bot or service.** Two instances on one token caused "draft expired"
  style failures mid-take.
- Background agents (for example a hosted IDE's assistant auto-starting on import) can change code.
  Stop them and diff before continuing.
- Before the use scenes, run the full flow once off camera (a smoke take) to warm caches and catch
  data bugs. Example: a customer nickname showed a raw id on the hosted page and needed a code fix.
- **Multi-person demos need separate windows.** Open one Chrome window per person with
  `open-window.sh` (its own profile and debugging port), list them under `windows` in demo.json, and
  record with `rec.mjs <window>`. Give each window its own `rx_port` to record two at once.

## Working from a client brief

- Paste their brief verbatim into BRIEF.md and never edit their wording: scene names, on-screen text,
  voiceover lines and taglines stay exactly as sent. Put our notes and open questions beside it.
- When the footage cannot prove one of their claims, say so and propose wording; do not change it
  silently.

## Encoding and edit

- **ffmpeg: never put `apad` after an `asplit` branch.** That graph never ends and ffmpeg hangs at
  100% CPU with no error. Mix the split branches, then let the final `amix` take its length from the
  main track (`duration=first`). Found when the click sound first hung `narrate.py`.

- Encode raw at CRF 14, `-preset slow`, constant 30fps, yuv420p, faststart. Keep frames until
  the take is approved, because re-encodes are cheap and re-shoots are not.
- The keynote look is set by [`docs/quality-bar.md`](../docs/quality-bar.md), measured from a
  reference cut the owner set as the bare minimum. The old look (flat grey, a 1600x900 window
  showing the whole viewport, content-only 1.5x zooms, captions for a whole scene, dips through an
  empty background, SF Pro) was judged "very basic"; do not bring it back.
- All text is rendered in headless Chrome with the bundled Inter (`assets/fonts`), never
  `system-ui`: SF Pro cannot be bundled and falls back on Linux. build-keynote.py checks the painted
  font with CDP `CSS.getPlatformFontsForNode` and stops if it is not the bundled one.
- Chrome saves a fully opaque frame as an RGB PNG and the rest as RGBA. Fed to ffmpeg as one image
  sequence, that format change rebuilds the filter graph mid-cut and resets every trim (the cut came
  out 4 s short); `-reinit_filter 0` on those inputs fixes it. One big graph with concatenated clips
  and endless `-loop 1` stills also stalled in ffmpeg 8, so each window run is rendered on its own first.
- loudnorm's two-pass "linear" mode silently falls back to a slow AGC when its gain would clip, and
  that AGC pumps the music bed up in every pause. narrate.py measures once, applies one fixed gain,
  and limits the peaks instead.
- Caption copy: short declarative statements, sentence case, ending in a period ("Approve. The
  invoice is sent."). No em dashes.
- zsh modifiers (`$i:l`) and `$` inside ffmpeg expressions bite in inline shell. Put anything
  non-trivial in the Python scripts.
- Use `command rm` if `rm` is aliased. Ask the user before deleting frames or recordings.

## Zooms, launch ads and reference styles

- **Zoom only where it helps (Z9).** A deep zoom onto a todo app whose crop already filled the window
  "looks weird ... the zooming is unnecessary" (owner, 2026-11-29). Zooms suit wide pages
  (dashboards, tables) with a small target; a small app or a tight crop gets none. The build now
  shrinks or skips such zooms and says so with a `Z9` warning: delete that zoom from demo.json.
- **The house motion is Screen Studio-like** (from a reference the owner liked): a camera push of
  about 2x that covers most of the way in the first 0.15 s and settles over about 0.5 s, motion blur
  only while moving, a big arrow cursor, a short click on every press, no music. To study a reference,
  tile frames at 10 fps around each transition (`fps=10,tile=6x5`) and find clicks with
  `silencedetect`; measure, never copy its audio.
- A zoom needs the pixels: plan a zoom on a wide page, then encode that take with
  `OUT_SIZE=2880x1620`. At 1080p a 1.5x zoom looks soft at the peak.
- **The camera push read as cropped**: scaling the whole window to 1.8x ran it off the frame on three
  sides and chopped app text at the frame edge. The house zoom now happens inside the window
  (`zoom.style: "inside"`, 1.5x): the window keeps its padding and only its content zooms.

- A zoom is only as sharp as its source. Takes are encoded at 1920x1080 and the motion engine also
  capped clips at 1920 wide, so a `uiFocus` into half the frame doubled every pixel and the owner
  called it "so blurry". Now: `--check` warns over 1.25x, `uiFocus` clips keep up to 3840 px, and
  close-up takes are encoded with `OUT_SIZE=2880x1620`. Record close-ups (page zoomed so the card
  fills the viewport) rather than zooming in the edit.
- Copying a reference's style must not copy its marks. The `sparkle` star, big on screen, read as a
  well-known AI assistant's logo to the owner. Use plain brand shapes (`shapeSweep`).
- A reference's soundtrack is someone else's recording; never use it. Match its tempo and feel.
- Phrase `at` values count beats with a tempo. `"at": 1.1` meant 0.55 s, and the first phrase was
  never readable; renders now stop on phrases shown under 0.8 s.
- Take names: the samples use `_tmpNN`; the frame receiver used to reject a leading underscore.

## Apps inside a chat host (widgets in an AI assistant)

From a shoot of eight embedded widgets in a chat assistant's web app (2026-12-12).

- **The host is the point.** The viewer must see that the widget lives inside the chat: sidebar,
  prompt and reply in frame. A 2.2x crop and a camera push both cut the host's chrome away, and the
  owner said it "doesn't look like it's inside" anymore. Keep the whole host page in every frame and no
  zoom that drops the sidebar.
- **Get readable text from the viewport, never the crop.** Recording the host at a 1920 CSS viewport
  made the widget text too small ("I don't even see it well"); cropping in to fix it broke the point
  above. Record at 1440x810 at DPR 2 (or the host's page zoom at 125%) so the full page reads at 1080p.
- **One crop per scene.** Giving each part of a scene its own crop made the frame jump at every cut
  ("transitions so fast ... not smooth"). A scene keeps one frame; cuts skip time, not position.
  plan-lint W13 did not flag per-part `y` changes inside a scene, so check this by eye.
- **Cut the model's thinking, not the result.** Split each take into parts on the same frame: the
  prompt being typed and sent, the widget landing (hold 3 to 4 s), then the action and its result
  (hold about 1.5 s more). Speed-ups of 1.5x and 1.6 s holds were "too fast". At about 3 minutes for
  eight widgets the owner was happy.
- **Name it, then show it.** A section card before each scene ("Payment links" / "Make a link, then
  watch it turn Paid.") made the flow clear; caption pills on top were then redundant.
- **Sound: crisp UI cues, no music.** The owner turned music down twice and asked for click sounds.
  A soft click per press, typing under typed prompts, a pop when something loads, success on the final
  state, a quiet swish on each card. `narrate.py` exits when demo.json has no `voiceover`, so it mixes
  no cues on a captions-only cut; mix them with ffmpeg (`adelay` per cue, `amix normalize=0`, a limiter).
- **Natural prompts can miss the tool.** "Convert 1,000 USD to EUR" was sometimes answered by the model
  itself. Ending each prompt with the app's name ("... in <App>") made the widget open every time.

### Mechanics

- **The drawn cursor does not follow into a cross-origin iframe.** Mouse events stop at the host's
  iframe, so the overlay cursor froze at the edge. Move the cursor element yourself on every step of
  the eased path (`moveTo`), then press. Reach the widget with a frame chain:
  `frameLocator('iframe[src*="<sandbox-host>"] >> nth=-1').frameLocator('iframe').first()`.
- **Driving the user's own logged-in Chrome**: `chromium.connectOverCDP('http://localhost:<port>')`
  works when the MCP browser can't hold the login. `record()` then refuses ("bad viewport ...@1")
  until you force the size with CDP `Emulation.setDeviceMetricsOverride` (width, height,
  `deviceScaleFactor: 2`) after `prep(p)`.
- **Do off-screen actions in another browser.** Paying a checkout link in a separate headless
  browser kept the recorded tab painting while the widget polled to "Paid".
- **Scroll before an action below the fold.** A purchase clicked under the visible area left the
  result off screen; scroll the page first, then click.
- **After a native `<select>`, focus the next field explicitly** (`locator.focus()` then
  `pressSequentially`): keyboard focus stayed on the select and the typed text went nowhere.
- **Look for real personal data in seeded records.** Sandbox customers created in earlier sessions
  carried the owner's real email and showed it in a picker on camera. Check every record a widget
  will display; film with example.com data.
- **The host's connector settings page shows the full server URL, path secret included.** Never
  screenshot or film it.
- **Secret reveals inside a widget**: inject a blur style into the widget frame before clicking
  reveal, then check every frame of the reveal. `tile-frames.py` stops at 48 frames per sheet (loop
  from the last time it printed) and fails on a single frame (`xstack` needs 2 inputs).
- **find-clicks.py on small buttons**: pass `--region` around the widget and `--min-change 0.002`;
  candidates mix presses with results landing, which is useful: presses get a click, results a success.
- Some ffmpeg builds lack `drawtext`. A 1 fps `tile` sheet works as a timeline (tile N = second N).
