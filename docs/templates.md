# Look templates

[Back to the README](../README.md)

A look template is a reusable look for the keynote cut: where the floating window sits and how round
its corners are, how far and how fast the zooms go, what the pills and highlight boxes look like,
the title type and how it reveals, the background colours, the ending, the loudness. A demo picks
one with a single line in demo.json:

```json
{ "title": "Acme invoices", "template": "house", "sequence": [ ... ] }
```

Without `template`, a demo gets the house look ([quality bar](quality-bar.md)), which is also the
built-in template `house`. demo.json's own `brand` (accent, font, logo, colours) always wins over the
template's, so one template serves many products.

## What a template is

A folder named after its id:

```
<id>/
  template.json      the look: schemas/template.schema.json
  README.md          what it is, how it was measured, what was filled by eye
  source.json        provenance of a copied look: file name, duration, sha256, size, date
  preview/01.png..06.png   1280x720 frames of real footage drawn in this look
```

- **id**: 3 to 64 lowercase letters, digits and dashes (`^[a-z0-9][a-z0-9-]{2,63}$`). Copied looks
  are named `<slug>-<6 hex>`, the hex being the start of the source file's sha256.
- **template.json**: `id`, `name` and `look` are required; every look value is optional and falls
  back to the house look. Colours are `#hex` only. There are no file paths in it, so a template
  cannot point at anything outside its folder.
- **previews** are found by convention (`preview/01.png` title, `02` window at rest, `03` zoom with a
  highlight, `04` pill, `05` end card, `06` outro on dark). A copied look shows the todo sample, never
  the reference video; the built-in looks show demo-studio's own footage (Arkitekto and the studio).

The `look` groups:

| Group | Fields | Drives |
| --- | --- | --- |
| `brand` | `font` (`inter`, `geist`, `geist-mono`, `instrument-serif`), `accent`, `ink`, `secondary`, `background {base, fields[5], tint}`, `sweep[2]`, `dark`, `highlight` | Colours and type family (`background.tint: "accent"`: one flat, deep shade of the demo's accent), under demo.json's `brand` |
| `window` | `rect [x, y, w, h]`, `radius`, `shadow` | The window at rest (W1, W3, W5); its aspect sets how crops are fitted |
| `zoom` | `style`, `scale`, `dur`, `ease [x1, y1, x2, y2]`, `blur`, `edge` | `style`: `inside` (default: the window stays at rest and the content inside it zooms), `camera` (the whole window scales up and may run past the frame) or `window` (the whole window grows and stays inside the frame) (Z1 to Z4); `dur` also paces the wide-first push into a crop (W9); `blur` turns motion blur on or off (Z8, default on; an inside zoom has none); `edge` is the px a `window` zoom keeps clear (Z3, default 40, 0 = may fill the frame) |
| `highlight` | `stroke`, `radius`, `pad [x, y]`, `delay`, `fill_alpha`, `halo_alpha` | Highlight boxes (H1 to H5) |
| `pill` | `center_y`, `height`, `radius`, `font_size`, `kinds`, `style` | Callout pills (C1, C2, C5); `style`: `ink` (dark, white text, for captions on the app) or `light` (white); a callout kind not in `kinds` is a plan warning |
| `title` | `font` (same choices; `instrument-serif` is 400 only), `size`, `weight`, `tracking`, `reveal` (`word-blur`, `fade`, `none`), `accent_word`, `align` (`left`, `center`) | Title cards (T2, T9, T10); section and end titles scale with `size` |
| `transitions` | `window_in` (seconds of the rise, 0 = in place), `cut` (`inside-window`, `fade`, `cut`) | W6; `cut` other than `inside-window` is recorded and warned about, not drawn yet |
| `end` | `kind` (`sweep-logo`, `card`, `none`), `seconds` | The ending: sweep and logo outro, a plain end card, or nothing required |
| `pacing` | `shot_max`, `zoom_every` | Plan warnings (P2) and a warning for runs that go too long without a zoom |
| `audio` | `lufs`, `true_peak`, `music_gap_db`, `outro_silence` | narrate.py's mix targets and check-cut.py's A2, A3, A6, X3 |

`check-cut.py` reads the look the cut was built with (it is written into `plan.json`), so a copied
look is checked against its own numbers, not the house ones. The window is looked for at the look's
`rect`, pills in its pill band and against its own field, the shadow against what `window.shadow`
draws on that field, title ink in the `ink` colour against the background (light on dark works too),
and the rise against `window_in`. The title's cap height (T2) is measured in Chrome at build time.

## Built-in templates

| id | Look |
| --- | --- |
| `house` | The default: the app in a 1840x1024 window with 14 px corners on one flat grey (a thin, even margin), 1.5x zooms inside the window in 0.8 s (ease-out quint), product-coloured highlight boxes, dark captions on the window, left-set Inter titles that blur in word by word, a plain logo end card, -14 LUFS |
| `midnight` | Bold and ad-like: the app in a large window on one flat, deep shade of the product's own colour (`background.tint: "accent"`), dark captions on the window, big left-set Geist titles in white, a 0.9 s rise-in and a plain end card. Tags: dark ui, developer tool, ai, premium, cinematic |
| `paper` | Editorial and calm: the app in a large square-cornered window on flat paper grey, Instrument Serif titles set left that simply appear, dark square captions on the window and a plain end card. Tags: light ui, friendly, consumer, education, creative, docs |
| `quiet` | Full bleed and silent: the app fills the whole frame (no window, no background), smooth 1.5x zooms onto what the cursor does, dark keycap pills over the app for shortcuts (`kind: "keys"`), no titles, voice or end card. Tags: dark ui, developer tool, launcher, productivity, extension, minimal |
| `mono` | Flat and technical: one even grey, a large square hairline window with a thin margin, Geist Mono titles set left and dark square captions on the window, titles that fade in and a short end card. Tags: light ui, fintech, b2b, dashboard, dense ui, minimal |

## Where templates live

Searched in this order; the first folder with the id wins:

1. Workspace templates, `<demos root>/_templates/<id>/`. There is one demos root: `$DEMO_ROOT` when
   it is set; else, for a build, the demos workspace that holds the demo (its parent folder, when
   that folder has the starter kit's `check.py` and `AGENTS.md`); else `./demos`, or the current
   folder when it is a workspace. The studio lists templates from the same root and passes it to
   the builds it runs.
2. Built-ins, `<plugin>/look-templates/<id>/`.

So a workspace template with the same id as a built-in overrides it. A `_templates` folder next to
a demo that sits anywhere else (an unzipped share in Downloads, say) is never searched, and the
build prints the `template.json` it used. A symlinked template folder,
or a symlinked template.json, is refused. `check.py` in a demos folder skips folders starting with
`_`, so `_templates` is never reported as a demo.

```bash
python3 -I scripts/templates.py list            # id, where, name and description of every template
python3 -I scripts/templates.py show <id>       # its folder and the look merged over the house look
python3 -I scripts/templates.py validate <id>   # schema, README, source.json, six 1280x720 previews
```

## Copying the look of a video

Ask Claude "copy the look of <video>" (skill `demo-template`). It runs three steps, the same way
[the quality bar](quality-bar.md) was made:

1. **Measure.** `scripts/template-from-video.py <video or link> --out <demos>/_templates --work <scratch>`
   takes a file or an http(s) link. A link (YouTube, or any site yt-dlp supports) is downloaded with
   `yt-dlp` into the scratch folder first: one video, best mp4 up to 1080p, with its sound. The
   template id and name then come from the title, and `source.json` records the link and title
   (`--anonymous` writes "reference video" instead). Then it probes the video, finds scene changes, pulls frames into the scratch folder (every 0.5 s for the
   first 20 s, every scene change, and frames either side of each) with 4x4 contact sheets, and
   measures what a machine can: the encode, loudness (EBU R128) and the silent tail, background
   colours at the corners and edges, the most common accent colours, the window's rest rectangle and
   corner radius, the zooms (count, scale, and duration and easing fitted from per-frame window
   width), the window's rise-in time, the pill position, shot lengths and the ending. It writes a
   draft `template.json` (measured values only), `source.json`, a README listing what is left, and
   `measurements.json` in the scratch folder.
2. **Fill by eye.** Claude reads the sheets and frames one by one and fills the rest: the title font
   (by glyph comparison with the bundled Inter and Geist), title size, weight, tracking and reveal,
   pill and highlight styles, text and outro colours, shadow, ending.
3. **Validate.** `scripts/template-validate.py <id> --reference <video> --measurements ... --check`
   renders the todo sample in the template into the scratch folder, pulls six matching moments from
   the reference and from our render, and tiles them side by side (reference left). Claude compares,
   adjusts template.json and runs it again until the pairs match, then saves the previews from that
   render with `--save-previews`.

The reference's frames stay in the scratch folder; delete it when done.

## Using a template

Set `"template": "<id>"` in demo.json and build as usual. The build prints
`template: <id> (workspace|built-in, <folder>)`. If the id is not found, the error lists the ids it
did find and the command to list them.

### Picking one automatically

When the user names no template, skill `demo-plan` picks one from the "Look traits" line of the
demo's BRIEF.md (UI tone, kind of product, audience) and tells the user which one and why. The pick
comes from each template's `best_for` tags:

```bash
python3 -I scripts/templates.py suggest --demo-dir demos/acme --traits "dark ui, fintech, for finance teams"
```

```
  night-look-1a2b3c            workspace matched: dark ui, fintech
  house                        built-in  matched: -
pick night-look-1a2b3c (workspace): matched dark ui, fintech
tell the user: Look: Night look (night-look-1a2b3c), picked because the product is: dark ui, fintech. To change it, say "use template <id>" (others: house).
```

A tag matches when all its words are in the traits (a plural `s` is ignored). The template with the
most matching tags wins; on a tie a workspace template beats a built-in, then the default. Nothing
matched: `house`. The skill sends the `tell the user:` line as a notice and keeps going; it never
asks. `--json` prints the same as JSON. `--kind motion` does the same for launch-ad styles.

Give a template 3 to 8 `best_for` tags: the UI tone (`light ui`, `dark ui`), kinds of product
(`fintech`, `developer tool`, `productivity`, `ai`), the feel (`premium`, `friendly`). Lowercase,
up to 40 characters each, never a product or company name.

## Sharing a template

A template is a plain folder with no media from the reference. Zip `<demos>/_templates/<id>/` and
send it. The receiver unzips it into their own `<demos>/_templates/`, runs
`python3 -I scripts/templates.py validate <id>`, and sets the id in a demo.json. To ship one with the
plugin, put it in `look-templates/<id>/` with its previews and add a row to the built-in table above.

## Motion templates for launch ads

Look templates style the walkthrough cuts. Launch ads made by skill `demo-motion` use their own
motion templates in `motion-templates/` (`plain`, `airy`, `daylight`, `midnight-ad`, `nocturne`, `papertrail`, `showroom`). They carry
`best_for` tags too, and `templates.py suggest --kind motion` picks one the same way (`plain` when
nothing matches). See [motion.md](motion.md#styles).

## Copyright

A template captures **measurements of a style** (sizes, timings, colours, loudness), not content. It
never holds the reference video, its frames, logos, words, voice or music, and its previews show the
todo sample. Even so, only copy looks you are allowed to reference: your own videos, your company's,
or ones whose owner lets you. A link is no different: being able to watch a video online does not
mean you may copy its look. Do not use a copied look to pass your video off as someone else's.
