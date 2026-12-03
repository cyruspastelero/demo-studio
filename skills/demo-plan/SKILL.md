---
name: demo-plan
description: Plan a product demo video from a goal or a client brief. Scaffolds the demo folder and writes the story arc, BRIEF, RUN-SHEET, SHOT-LIST, VOICEOVER draft, PREP checklist, THROWAWAYS and demo.json from templates, then runs the prep and test sweep. Use at the start of a demo, when a brief arrives, or when the story, scenes or voiceover need rework before recording.
---

# Demo plan

Write everything down before touching the browser. A good plan makes recording mechanical.

Do not ask the user anything here. Make each choice yourself and note it in the demo's README.md
under "Decisions". The only stops are the ones in skill `demo-studio` (a login or 2FA code;
something that cannot be deleted; something that costs money; deleting data you did not create).

Start every shell command with this line (it finds the plugin folder):

```bash
P="${CLAUDE_PLUGIN_ROOT:-$(d=$PWD; while [ "$d" != / ] && [ ! -f "$d/.claude-plugin/plugin.json" ]; do d=$(dirname "$d"); done; [ -f "$d/.claude-plugin/plugin.json" ] && echo "$d" || ls -d ~/.claude/plugins/cache/*/demo-studio/*/ | tail -1)}"
```

**Before you write anything, open the sample plan** at `$P/samples/plan/` (BRIEF.md, SHOT-LIST.md,
RUN-SHEET.md, VOICEOVER.md, demo.json). Match its level of detail. The look and copy rules are in
`$P/references/style-guide.md`. The finished cut must pass `$P/docs/quality-bar.md`; this plan is
where its callouts, highlights, zooms, crops, title accents, voice and music are decided.

## Step 1: scaffold

```bash
DEMO_ROOT="${DEMO_ROOT:-./demos}" bash "$P/scripts/new-demo.sh" <name>      # <name> is lowercase-with-dashes
```

Expected: `scaffolded ./demos/<name>` and `OUTPUT ./demos/<name>`.

| If you see | Do this |
| --- | --- |
| `already exists` | Read its README.md. Same goal: resume it from its Status. Different goal: use `<name>-2` and say so in the final report. Do not ask |
| `usage` or a name error | Use only lowercase letters, digits and dashes |

It creates `README.md, BRIEF.md, RUN-SHEET.md, SHOT-LIST.md, VOICEOVER.md, PREP.md, THROWAWAYS.md,
demo.json, handoff.json, tools/, assets/, recordings/{raw,frames,scenes,exports}/, recordings/takes.csv`.
If `./demos/README.md` (the index) exists, add a row: `| <name> | <one line> | Planning <date> | none yet |`.

## Step 2: BRIEF.md

| Situation | What to write |
| --- | --- |
| Someone sent a brief | Paste it word for word under "Their brief". Never change their wording, in any file. Our notes go under "Our reading" |
| No brief | Write "none: internal demo" under "Their brief", then fill every line of "Our reading" from the goal |

Then add a **Claims list** table (claim, proved by scene), as in `$P/samples/plan/BRIEF.md`.
A claim with no scene that proves it is cut from the script.

First learn the product from its own public pages (site, docs or README, pricing, changelog): what
it does, who uses it, and the one job the video must show. Write that in "Our reading", then name the
videos it calls for, with one reason each: a launch ad (skill `demo-motion`) for a launch or social
post, a narrated keynote cut for a homepage or README, a how-to for docs and support. The user's
own request always wins.

Fill the **Look traits** line in "Our reading" from what you can see of the product: UI tone
(`light ui` or `dark ui`, from the logged-in app), what kind of product it is (`fintech`,
`developer tool`, `productivity`, `ai`, `mobile app`...), and who watches. Use plain words, comma
separated, no product or company names. Step 7 picks the look template from this line.

## Step 3: story arc

Use this order unless the brief says otherwise:

**why** (the pain) -> **set it up** (install, each credential with least privilege) -> **use it**
(the hero flow) -> **proof** (the result in the system of record) -> **edge case** (it handles an
error or asks instead of guessing) -> **close** (the payoff and where to get it).

- One world: one workspace, one customer, one set of numbers across every scene.
- Fictional people with a name and role ("Riley Chen, growth lead"). Never real customers.

## Step 4: SHOT-LIST.md

One row per scene: number, part, stem, what is on screen, caption, length, depends on, recipe.

- Stems are `NN-kebab-name` (`03-add-key`); `03b` for an insert.
- Each scene is 10 to 40 seconds and does one thing.
- "Depends on" names the scenes that show the same data, so a re-seed re-shoots all of them.
- "Recipe" names the file in `$P/samples/scenes/` the scene body will start from:

| The scene shows | Recipe |
| --- | --- |
| A form, with an error then success | `form-validation.body.js` |
| A long page or dashboard | `dashboard-tour.body.js` |
| Creating an API key or token | `secret-reveal.body.js` |
| An AI or bot reply | `ai-chat-reply.body.js` |
| A dialog (invite, share, confirm) | `modal-dialog.body.js` |
| A setting with a visible effect | `settings-toggle.body.js` |
| Finding a record in a list | `table-search-filter.body.js` |
| Two people in two windows | `two-person-handoff-a.body.js` and `-b` |
| None of these | the skeleton in `$P/references/scene-patterns.md` |

Captions: one short sentence, sentence case, ending in a period, under about eight words.

Then fill the **Edit plan** table under the scenes (copy its shape from the sample). For every
scene decide, in this order:

**Is a zoom needed? (Z9)** Zoom only when the thing the narration points at is hard to read in the
window at rest. Check each scene with these questions; a zoom needs a yes to the first and second:

1. Is the target small on screen at rest: under about a fifth of the window's width, or body text that
   reads small? Wide pages (dashboards, tables, admin screens, analytics) usually say yes.
2. Is there a point to land: a number, a status change, a result the voiceover names at that moment?
3. Is the crop already tight (a small app, one card, a form, a modal that fills the window)? Then
   **no zoom**: it is already large and clear, and pushing in looks odd. The crop does the framing.

Typical answers: a wide dashboard or a long table, zoom onto the figure. A small to-do app, a login
form, a single card, a chat bubble that fills the window: no zoom. The build enforces the same rule:
a zoom without a `scale` is cut down so the UI never exceeds 2.4x its CSS size, and dropped (the window
holds still, with a `Z9` warning) when the crop already shows the UI that large.
A scene that keeps a zoom needs a sharp source: note `OUT_SIZE=2880x1620` for its take in the plan.

| Column | Rule (quality bar id) | Example |
| --- | --- | --- |
| Window region (becomes `crop`) | The part of the UI the scene is about, hugged tight: no empty sidebars or blank page (W12, at most 30%). Never narrower than 1152 px of the 1920 take, or the video looks zoomed in (W11) | "Assistant panel and its reply" |
| Callout pill | 3 to 5 s, one at a time, never during a zoom (C8, Z7). `person` for "who": name + role + photo. `statement` for the point: at most 6 words, sentence case (C4) | person: Riley Chen, growth lead |
| Zoom target | First ask **is a zoom needed?** (Z9, see below). If yes: when (the moment the voiceover makes the point) and what. About one per 11 s of footage, held 2.4 to 4.5 s (Z5, Z6). If no, write `none` and why | "As the reply lands: the 471 figure" / "none: the form already fills the window" |
| Highlight | The one element the narration names, as a selector the record step can measure (`getByRole`, `data-testid`, text). At most 2 on screen (H7) | `[data-testid=answer-figure]` |
| Music | Bed from frame 0; one deliberate dip on the key moment (A6) | "dip as the answer lands" |

And the **cards** table: intro `hero` (title + subtitle), mid-cut `section` cards as a question
("Where did signups come from?"), last item `end` (title, tagline, logo; then a brand sweep and logo
outro). Every title and subtitle gets exactly **one accent word**, the key noun (T9). Plan the
first product UI by 6 s (O4) and about 13 s from the last UI frame to the end (X4).

## Step 5: RUN-SHEET.md

For each beat: where, the pointer action, the exact text typed on camera, the expected result and
how long it takes, a voiceover draft, and an **Edit plan** line (window region, pill, zoom,
highlight selector), as in the sample. Typed text reads like a real person with a goal.

## Step 6: VOICEOVER.md

Rules (full guide `$P/references/voiceover.md`):

- Spoken English, present tense, second person. Point at what is on screen and say why.
- About 2.5 words per second of the time the line plays over. Write the word count after each line.
- Narration covers at least half the runtime (A1): a voiced card or scene every 6 to 10 s, nothing
  over the outro. The end card's line says the end-card title words, in order, so they can be
  revealed as they are spoken (X1).
- No em dashes, parentheses or symbols. Spell out URLs ("acme dot com slash billing") and amounts
  ("twelve hundred dollars").
- Claim only what the footage will show.

## Step 7: PREP.md and demo.json

Tick each PREP.md box as you do it: sandbox accounts, a dedicated demo user with seeded data, seed
and reset scripts in `tools/`, timezone and locale, clutter list, secret patterns, one instance of
every service, a smoke run.

Then fill:

- `demo.json` `sequence`: the scenes and title cards in story order, straight from the Edit plan:
  cards with `kind` and `accent`; each scene with `crop`, `callouts`, and `zooms`/`highlights`
  where planned (leave `focus` and `rect` as your best estimate from a screenshot; the record step's
  scout replaces them with measured values); `voiceover` on the items that speak; `voice.music`
  (`music/bed.m4a`) and one `voice.music_dips` entry. Shape: `$P/schemas/demo.schema.json`.
  Example: `$P/samples/plan/demo.json`. Add `brand` (`font`, `accent`, `logo_on_dark`), `browser.timezone` if the UI shows times, and `windows` for a
  two-person demo. Old `caption` and `zoom` fields still build but do not reach the bar.
- `template`: the look of the cut. Work down this table; the first row that applies wins.

  | Situation | Do this |
  | --- | --- |
  | The user asked to copy a video's look | Open skill `demo-template` first, then use the id it made |
  | The user named a template ("use template <id>", "in the look of <id>") | Check it: `python3 -I "$P/scripts/templates.py" show <id> --demo-dir <demo>` (expected first line: `<id> (built-in) <folder>`, or `(workspace)`). Found: use it. Not found: go to the next row and say so in the note below |
  | Anything else | Let the script pick from BRIEF.md's "Look traits" line (below) |

  ```bash
  python3 -I "$P/scripts/templates.py" suggest --demo-dir <demo> --traits "<the Look traits line>"
  ```

  Expected: one line per template with what it matched, then
  `pick <id> (workspace|built-in): matched <tags>` and `tell the user: Look: ...`. Set
  `"template": "<id>"` at the top of demo.json (next to `title`). Write the `tell the user:` sentence
  under "Decisions" in README.md, and put it in the Step 10 progress note word for word. It is a
  notice, not a question: keep going. If the user then says "use template <other>", change
  demo.json and rebuild; nothing else changes.
  demo.json's own `brand` still wins over the template's, so keep setting `brand.accent` below.
- `brand.accent`: **always set it from the product itself**, since highlight boxes and statement
  pills take this colour (quality bar H1, C4) and must look native to the UI. Read the primary
  button's (or primary link's) colour from the live page, for example in a scout run
  (`$P/references/scene-patterns.md`, "Scout run") or a `run.mjs` body:
  `return getComputedStyle(document.querySelector('<primary button selector>')).backgroundColor;`
  (also try the page's CSS custom properties such as `--primary`). Convert `rgb(r, g, b)` to
  `#RRGGBB`. No live page: sample the button in a screenshot. Never leave the red default for a
  product that is not red; without a value the boxes and pills fall back to neutral ink. The outro
  sweep and the look's coloured glow follow `brand.accent`, so never copy a look's own ember or pink.
  A product with no colour of its own (a grey or black UI): pick one that suits what it does and
  who it is for, and write the reason under "Decisions".
- **Font and logo from the product.** Get the product's real font: `getComputedStyle(document.body).fontFamily`
  for body text and `getComputedStyle(document.querySelector('h1')).fontFamily` for headings. If it is
  an open-licence font (Google Fonts are OFL), download its `.woff2` into the demo's `fonts/` folder
  with its licence file (`fonts/OFL.txt`) and set `brand.font: "fonts/<file>.woff2"`, plus
  `brand.title_font` when headings use another face. Titles, pills, captions and the end card then
  use it. Only when the licence does not allow it, set `brand.font` to the closest bundled font
  (`geist` for geometric sans, else `inter`) and write why under "Decisions". For a launch ad, put
  the same files in `brand.fonts`. Save the product's own logo: the header's inline `<svg>` or its
  image file, else the largest `apple-touch-icon` or favicon. Put it in `assets/` and point
  `logo` at it, plus `logo_on_dark` when the product ships a light version. Never redraw a logo.
- **Their own outro.** Ask once whether the product has its own outro (a logo reveal or end screen,
  already recorded or exported as a video). If the user hands one over, it is the ending, exactly as
  given:
  1. Copy the file, unchanged, to `<demo>/assets/outro/`. Do not re-export or convert it.
  2. Set `"outro_clip": {"file": "assets/outro/<file>"}` in demo.json. Add `"start": <seconds>` only
     to skip an empty or fully see-through lead-in.
  3. End the sequence on the end card (title and tagline, no `logo`, no `outro`) or on the last scene.

  The build then plays the clip after the last item with its own sound, fitted inside the frame,
  and draws no sweep, no lockup and no logo of its own, so their logo is seen only the way they
  made it. **Never change their logo or their outro in any way:** no redraw, recolour, invert, crop,
  resize of the logo inside it, new animation, blur, glow, shadow, text or shape on top, speed
  change, or a pass through an image or video generator. Never rebuild it as an engine card or a
  motion scene "in their style". If the file cannot be used as it is (wrong shape for a vertical
  cut, over 60 s, will not open), stop and ask the user; do not fix it yourself.
- `recordings/scenes/_project.js`: start from `$P/samples/scenes/_project.js`:

| Setting | Default | Change when |
| --- | --- | --- |
| `cursor` | `'auto'` | Arrow that turns into a hand over clickable things. `'arrow'` or `'hand'` forces one shape. Never a dot |
| `maskPatterns` | `[]` | The product has its own token prefix (`'\\bwf_(live|test)_\\w{16,}'`) |
| `maskLabels` | `[]` | A secret sits next to a label like "Ingest key" |
| `clutter` | `[]` | Any banner or toast shows. Use its full wording, never a short word |

Check demo.json against the schema (`<demo>` is the demo folder, for example `./demos/<name>`):

```bash
python3 -I -c 'import importlib.util,json,sys; s=importlib.util.spec_from_file_location("d", sys.argv[1]+"/scripts/demolib.py"); d=importlib.util.module_from_spec(s); s.loader.exec_module(d); e=d.validate(json.load(open(sys.argv[2])),"demo"); print("\n".join(e) or "ok")' "$P" <demo>/demo.json
```

Expected: `ok`. Otherwise each line names a field (`sequence[3].callouts[0]: missing required field 'at'`); fix it.

## Step 7b: lint the plan

Once the voiceover lines and the on-screen text are written, and before the plan goes to the user:

```bash
python3 -I "$P/scripts/plan-lint.py" <demo>
```

Expected: one `PASS` or `LOOK` line per item. For each `LOOK`, either fix the plan (say the number in
the voiceover, vary the zooms and pill positions) or write one line in the plan saying why it stands.

## Step 8: claims check

Every row of the claims list in BRIEF.md names a scene in SHOT-LIST.md. If not, cut the claim.

## Step 8b: show the preview and wait for the approval

The test sweep and everything after it touch the app, so the user approves first. Follow skill
`demo-studio`, Step 4b: take the read-only screenshots, build the preview page (the plan drawn in
the final look, with the look, colours and vibe to pick), serve it, wait for the decision, apply
the picks and comments, and write the "Preview approved" and "Style" lines under "Decisions" in the
demo's README.md. Do not start Step 9 before those lines are there.

## Step 9: test sweep

From `$P/references/quality-gates.md` section 2. Off camera, from a freshly reset state:

1. Run each scene's action in order. Each ends in the expected visible state.
2. Run each edge-case scene. Each ends in a clear message, not a spinner or a raw error.
3. Run the hero flow twice in a row. The second run must pass too.
4. Check every URL in the script, captions and cards with `curl -sI <url>` (expect 200 or a redirect).

Write a table in the demo's README.md under **Test sweep**: path, how checked, `pass` or the fix.
Fix each failure, or cut the scene and its claim.

| A sweep step would | Do this |
| --- | --- |
| Create something you can delete later | Do it, add it to THROWAWAYS.md |
| Send to a real address, publish, or create something that cannot be deleted | Stop and ask (a stop case) |
| Cost money | Stop and ask (a stop case) |
| Hit a login page | Log in again with skill `demo-record` Step 0, then go on |

## Step 10: post a progress note and keep going

The preview was approved in Step 8b. Post a short note that the sweep passed (and anything it
changed), then go straight on to skill `demo-record` in the same turn. **Do not wait for a reply here.**

## Done when

- [ ] BRIEF.md has "Our reading" filled (what the product does, who it is for, which videos and why,
      Look traits) and a claims list
- [ ] `brand.accent`, `brand.font` and the logo come from the product itself
- [ ] An outro the user handed over is in `outro_clip`, the file unchanged, their logo untouched
- [ ] demo.json has `template` set, and the look line is under "Decisions" and in the progress note
- [ ] SHOT-LIST.md has every scene with caption, length, depends on and recipe
- [ ] The Edit plan table has a window region, pill, zoom target, highlight selector and music
      note for every scene, and the cards table has a kind and one accent word per title
- [ ] RUN-SHEET.md has the exact typed text for every beat
- [ ] VOICEOVER.md has every line with a word count
- [ ] demo.json validates (`ok`) with crop, callouts, zooms, highlights, accents, voice and music;
      `_project.js` has the masks, clutter and `cursor: 'auto'`
- [ ] `plan-lint.py` ran: every LOOK is fixed or explained in the plan
- [ ] The user approved the preview, and README.md has the "Preview approved" and "Style" lines (Step 8b)
- [ ] Every PREP.md box is ticked
- [ ] The test sweep table has `pass` on every row
- [ ] The sweep note was posted (not a question)
- [ ] Next: skill `demo-record`, Step 0
