# Quality bar for finished videos

Every value here was measured from a reference cut (95.9 s, 1920x1080, 30 fps, H.264 + AAC) that the owner set as the **bare minimum** a demo-studio render has to reach. Frames were pulled with ffmpeg and measured pixel by pixel (window edges per frame, colour samples, cap heights, loudness). Where the reference's editable source was available, it was used only to confirm a measured value. Nothing in this document depends on the product shown in the reference.

All sizes are px in a 1920x1080 frame. All times are seconds. "Ease-out cubic" means `cubic-bezier(0.33, 1, 0.68, 1)`. "Ease-in-out cubic" means `cubic-bezier(0.65, 0, 0.35, 1)`. "Ease-in-out sine" means `cubic-bezier(0.37, 0, 0.63, 1)`.

---

## 1. The bar in one paragraph

A finished cut opens directly on a title, with no black frame. It sits on one flat neutral grey: no gradient, glow or vignette. The product appears in one large window that fills about 91% of the frame, with a thin even margin, and is cropped tight to the UI that matters, so app text reads at about 20 px cap height. That window rises in from below frame. It stays put while clips cut inside it, and to point at something the content inside it eases up to 1.5x toward the target while the window itself holds still, then eases back. An outline in the product's own accent colour marks the exact UI element being talked about. Short dark captions sit on the window, centred near its bottom edge: a person (avatar + "Name, role") or a statement, white on near-black. All type is one grotesk (Inter) at medium weight with tight tracking, in one colour; titles are set left and their words blur in one by one. Narration runs under about 60% of the runtime, over a music bed 12 to 14 dB below it. The cut ends on a plain, timed end card: the logo, the name and a tagline on the same grey.

The house look was redrawn on 2026-12-03 (owner: the gradient read as "AI slop", and the margins wasted space). The window, background, caption and ending rows below are the new house values; the measured reference values they replace are kept in brackets where a check still uses them. Looks may still turn the old pieces back on (glow fields, white pills, the sweep outro).

---

## 2. Spec

### 2.1 Encode

| # | Property | Bar |
|---|---|---|
| E1 | Container / codec | MP4, H.264 High, level 4.0 or 4.1 |
| E2 | Frame | 1920x1080, 30 fps constant |
| E3 | Pixel format / colour | yuv420p, **tagged** BT.709 primaries, transfer and matrix, `color_range=tv` (the reference is tagged; untagged files shift colour in some players) |
| E4 | Video bitrate | ≥ 1.0 Mbps average. The encode is two-pass at 5 Mbps; x264 spends what the picture needs, and a flat background needs far less than the old gradient (an Arkitekto cut: 3.05 Mbps flat, 4.8 with the glow; the TodoMVC sample, a near-empty page: 1.19; the reference: 3.67). Below 1.0 something is starved. Was ≥ 3.5 until the flat looks (2026-12-03) |
| E5 | GOP | Fixed 2.0 s keyframe interval (`-g 60 -keyint_min 60 -sc_threshold 0`). The reference has a keyframe at every 2.000 s |
| E6 | Audio | AAC-LC, 48 kHz, stereo, ≥ 160 kbps (reference: 179 kbps) |
| E7 | Faststart | `moov` before `mdat` (`-movflags +faststart`). The reference does **not** do this; we must beat it |

### 2.2 Background

| # | Property | Bar |
|---|---|---|
| B1 | Base fill | `#ECEDEF`, flat (reference: `#E3E3E4`) |
| B2 | Colour fields | House: none (all five fields are the base colour). A look may set glows; the reference had five radial blobs (colour at centre, fading to transparent at 68% of radius) over the base: warm white `#FAF9F7` r=1500 at (16%, 20%); cool blue-grey `#BCC6D3` @95% r=1400 at (92%, 8%); dusty pink `#E6C4C2` @95% r=1400 at (95%, 100%); warm grey `#DEDAD9` r=1200 at (5%, 98%); soft centre `#F1EFED` @85% r=1100 at (50%, 50%) |
| B3 | Measured samples (must land within ±4 per channel) | House: `#ECEDEF` at (40,40), (960,40), (1880,40), (40,1040), (1880,1040) and (320,240), read while the opening title shows. A look is checked against what its build drew |
| B4 | Motion | Each blob drifts on a sine with amplitude 2 to 4% of frame size and angular frequency 0.03 to 0.08 rad/s. It is near-static: corner samples move ≤ 2 levels over 84 s. It must never visibly pulse. |
| B5 | Grain / vignette | None. A flat 40x40 patch has σ = 0.56 (encode noise only). The darker corners come from the colour fields, not from a vignette. |
| B6 | Constancy | The same background runs under every title, window and end card until the outro sweep. A dark UI section does **not** change it. |

### 2.3 Window (the product frame)

| # | Property | Bar |
|---|---|---|
| W1 | Rest rectangle | x 40 to 1880, y 28 to 1052: **1840x1024** (1.80:1), centred, so the window fills 91% of the frame and the margin is a thin, even frame (the old 1728x886 left 26% as background, the reference's 1560x800 40%; both read as wasted space). Captions sit on the window, so no band is kept below it. |
| W2 | Crop | The window shows a **crop** of the recorded UI, not the whole viewport. At rest, UI content is about 1.15x its recorded CSS size (W11 caps it at 2.0x). App body text has a cap height of **≥ 14 px** at rest (reference: 20 px). Empty sidebars and blank margins are cropped away. Never crop tighter to reach the text size: an app with small text gets a wider crop and, where the narration points at something small, a zoom. |
| W3 | Corner radius | 14 px at rest, and through every zoom (an inside zoom never changes the window). In the camera and window styles it scales with the window. |
| W4 | Fill | `#FFFFFF` for light UI, `#1B1D21` for a dark UI section, with the same geometry |
| W5 | Shadow | `0 0 0 1px rgba(20,22,31,0.08), 0 2px 4px rgba(20,22,31,0.04), 0 16px 40px rgba(20,22,31,0.08)`: a hairline edge and a soft lift, no heavy drop. The window sits 28 px from the bottom edge, too close for `check-cut.py` to measure the shadow, so it reports W5 as LOOK (check by eye); a look with a lower window is measured. |
| W6 | Entry | The window rises from below frame (top edge at y≈1000) to its rest y (48) over **0.70 s, ease-out cubic**. Reference top edge (rest y 100): 6.000→860, 6.200→377, 6.300→242, 6.400→160, 6.500→118, 6.600→102, 6.667→100. The previous card fades and blurs out over the same span. |
| W7 | Continuity | Inside a sequence, clips **hard-cut inside a stationary window**. The frame never jumps or re-enters. A light-to-dark UI switch is a 3-frame cut with the same geometry. |
| W8 | Exit to a title card | The window fades out in 4 frames (about 0.13 s), then the title's first word starts. There is no dip through an empty background between two window shots. |
| W9 | Wide first | A scene with a tight crop (under 85% of the take's width) **opens on the whole page as recorded**, held about **1.2 s** once the window is at rest, so the viewer sees where they are. Then the content eases into the crop over 1.1 s (ease-in-out sine, like Z4) inside the stationary window, and stays there or cuts. A part that continues the scene right before it in the same window may open on its crop (`"wide": false`). A scene never opens straight on a tight crop. |
| W11 | Not zoomed in too far | Each scene shows enough of the page to read it in context: at rest the UI is **1.0 to 2.0x** its CSS size, so a crop in demo.json px (a 1920 wide take) is at least **1227 px** wide; at a zoom's peak the UI is at most **2.1x**. demo.json positions (crop, focus, rect) are always px of a 1920 wide take, whatever size the take was encoded at (a 2880 wide take is mapped onto them). `plan-lint.py` and `check-cut.py` fail a scene past the bar, and the build warns. |
| W12 | Hug the app | At most **30%** of the window is empty page around the app. `check-cut.py` finds the app's edges against the plain page in the raw take and fails a crop that could hug tighter, naming the crop to use. A small app that cannot fill the window without passing W11's 2.0x keeps some page around it; that passes. |
| W10 | Crop edges | No edge of a crop (as widened to the window's shape) runs through a line of text, at any moment the scene shows that crop. An edge that is also the take's own edge does not count. `check-cut.py` reads each scene's raw take and warns with the scene, edge and time. |
| W13 | No jump on the same page | The framing never snaps in one frame, which reads as a glitch. A scene that continues the one before it (`"wide": false`) on the **same take** with another crop **glides** there from the previous framing (0.8 s, eased like Z4). From **another take** it cuts, so it must keep the previous crop. To show a detail on the same page, prefer a zoom (Z1 to Z5) over a new crop. `plan-lint.py` FAILs a continuing scene from another take whose crop edges move more than 3% of the take width. |

### 2.4 Framing changes (zoom)

The house zoom happens **inside the window** (`zoom.style: "inside"`), modelled on Screen Studio-style
product videos: the window never moves or grows, and the content inside it snaps toward the target,
settles slowly and eases back. Nothing is cut off by the frame edge and the padding around the window
never changes. Two older styles still build for a template that names them: `"camera"`, where the
whole window scales up past the frame (it reads as cropped, which is why it is no longer the default),
and `"window"`, where the whole window grows to 1.15x and stays inside the frame. Z1 to Z3 give their
numbers in brackets.

| # | Property | Bar |
|---|---|---|
| Z1 | What moves | Only the **content inside the window**. The window stays at its rest rectangle for the whole zoom: same padding, corners and shadow, never past the frame, never larger. (camera: window, content and shadow scale together around the target and run past the frame. window: the whole window scales and translates.) |
| Z2 | Factor | **1.5x** by default: at the peak the window shows the scene's crop divided by the scale (same shape), so a 1320 px wide crop shows 880 px. Each frame is scaled straight from the take, so the take must hold the pixels (`OUT_SIZE=2880x1620` takes). (camera: the window grows by the scale, 1840x1024 → 3312x1843 at 1.8x. window: up to 1.15x, kept `zoom.edge` px clear of the frame.) |
| Z3 | Framing | The view centres on the target and never leaves the scene's crop: a zoom onto a corner stops at that corner, so the window never shows anything the scene did not. A highlight box must sit inside the zoomed view (the build warns when it does not). (camera: the view stays inside the rest window plus 40 px. window: ≥ 40 px clear on every side; the centre pans ≤ 70 px.) |
| Z4 | Duration / easing | **0.8 s** both in and out, **ease-out quint** `cubic-bezier(0.22, 1, 0.36, 1)`: about 90% of the move lands in the first third, then a long soft settle. The zoom-out leaves just as fast. The wide-first push into a crop (W9) moves the same way. |
| Z5 | Hold | 2.4 to 4.5 s at full zoom before easing back. |
| Z6 | Frequency | About one zoom every 11 s. Zoom only to land a point that narration is making. |
| Z7 | Callout interaction | One thing moves at a time: a callout ends before a zoom and does not return until the zoom-out has finished. (In the camera and window styles the zoomed window also covers the callout band.) |
| Z8 | Motion blur | Motion blur follows window movement. An inside zoom never moves the window, so it has **no motion blur**; that is intended. While the window pushes into a crop (W9), or zooms in the camera and window styles, each frame gets a gaussian blur in proportion to how far the window's corners (or the content under them) move that frame (sigma 0.18 per px, up to 8). Frames at rest and at full zoom stay sharp. `zoom.blur: false` turns it off. |
| Z9 | Only when it helps | A zoom must make the target easier to read. Zoom onto small targets on wide pages (dashboards, tables); never onto a tight crop or a small app that already fills the window. The build caps a zoom so the UI is at most **2.1x** its CSS size at the peak, and drops it (the window holds still) when that leaves less than **1.25x** of zoom (a smaller push is barely seen). An explicit `scale` is kept. |

### 2.5 Highlight annotations (red outline on a UI element)

| # | Property | Bar |
|---|---|---|
| H1 | Stroke | 3 px solid in **the product's brand accent** (`brand.accent`, sampled from the product's primary button or link), so the box looks native to the UI; never a fixed red or orange. No `brand.accent`: neutral ink `#171717` |
| H2 | Radius | 12 px |
| H3 | Fill + halo | Fill: the H1 colour at 7% alpha. Outer halo `0 0 0 6px` in the H1 colour at 10% alpha |
| H4 | Padding | 15 px horizontal and 9 px vertical around the element's text box, after window scale |
| H5 | Timing | It appears **0.17 s after a zoom lands**, holds through the zoom (measured 13.27 to 16.3+), and stays glued to the UI while the window zooms back out |
| H6 | Animation | In: 0.40 s ease-out cubic, opacity 0→1, scale 1.12→1. Out: 0.30 s linear opacity. |
| H7 | Count | ≤ 2 boxes on screen, and only on the element the narration names |
| H8 | Still target | The UI under the box holds still (no scroll or reflow) and is not empty for as long as the box shows, and the box leaves before its scene's clip ends. The rect is fixed in source px, so a box over moving content lands on the wrong element |

### 2.6 Callout pills (on the window)

| # | Property | Bar |
|---|---|---|
| C1 | Position | Centred at (960, **984**), on the window, 34 px above its bottom edge (1052). A pill moved in the editor (`pos`, `caption_pos`) sits where it was put and is reported as LOOK, not measured |
| C2 | Shape | Height 68 px, radius 16, `pill.style: "ink"`: fill `rgba(22,24,31,0.94)`, white text, a faint light hairline and shadow `0 12px 32px rgba(10,12,20,0.28)`, so it reads over any app. `pill.style: "light"` (a look's choice) is the reference's white pill: radius 999, fill `rgba(255,255,255,0.95)`. `check-cut.py` finds an ink pill by its dark pixels |
| C3 | Person variant ("a sales person callout") | 50 px circular avatar, padding `9px 30px 9px 9px`, gap 14. "Name," in ink `#24272B` (measured `#212123`), role in `#7A8089` (measured `#7A7C80`). Measured size 316x67. |
| C4 | Statement variant | No avatar, padding `16px 32px`. On an ink pill the text is white. On a light pill it is **the product's brand accent**, darkened in the same hue until it reads on white (≥ 4.5:1); never a fixed red or orange. No `brand.accent`: neutral ink `#171717`. ≤ 6 words. Measured 453x67 for a 28-character line. |
| C5 | Type | Inter 500, 30 px (measured cap height 22 px), letter-spacing −0.3 px |
| C6 | Entry | 0.45 s ease-out cubic: opacity 0→1, translateY +16→0, scale 0.96→1. Words stagger 0.07 s, each 0.40 s ease-out cubic with blur 8→0 px and translateX +10→0. It starts within 0.1 s of the window landing (measured: window lands 6.667, pill 6.73). |
| C7 | Exit | 0.35 s: opacity→0, blur 0→6 px, translateY +8 |
| C8 | Duration | 3.0 to 5.0 s on screen (measured 4.1, 4.8, 4.2, 5.0, 3.0). One pill at a time. Never for a whole long scene. |

### 2.7 Typography

| # | Role | Font / weight / size / tracking | Measured |
|---|---|---|---|
| T1 | Family | **Inter** everywhere (glyph cap height is exactly 0.727 em at every measured size, which matches Inter and not SF Pro's 0.705). A demo of a product with its own open-licence font uses that font file instead (`brand.font: "fonts/<file>"`), so the titles match the product | |
| T2 | Hero / section title | 500, **132 px**, −4 px | "W" cap 96 px |
| T3 | Hero after settle | Same title scaled to 0.52 (≈ 69 px), moved up 70 px | "T" cap 50 px |
| T4 | Card heading | 500, 72 px, −2 px | "M" cap 53 px |
| T5 | End-card title | 500, 104 px, −3 px | "A" cap 76 px |
| T6 | Subtitle / tagline | 400, 42 px (−0.6 px) or 40 px (−0.5 px) | "A" cap 31 px |
| T7 | Person name / role (cast card) | 500 46 px −1 px / 400 30 px | caps 36 / 23 px |
| T8 | Colours | Ink `#1A1A1A`, secondary `#5E5E5E`, tertiary `#6E6E6E`, accent `#E8622A` (pills and boxes when the product sets no colour) | |
| T9 | Accent rule | Titles are one colour in the built-in looks (`title.accent_word: false`); a card's `accent` is then ignored. A look that turns it on gets exactly **one** accent word per title or subtitle: the key noun ("Meet the **team**"). Never whole lines, never two colours. | |
| T10 | Word reveal | Per word, 0.50 s ease-out cubic: opacity 0→1, blur 16→0 px, translateX +26→0. Stagger 0.13 s (titles), 0.05 s (subtitles). | |
| T11 | Settle | 0.60 s ease-in-out cubic after the title lands (scale 1→0.52, up 70 px). The subtitle starts 0.20 s after the settle begins. | |
| T13 | Alignment | Title and section cards are set left at x 160 (`title.align: "left"`); the end card stays centred under its logo. A look may centre them | |
| T12 | Card exit | 0.40 s ease-in-out cubic: opacity→0 and translateY −50 to −70 px, with blur | |

### 2.8 Cursor

| # | Property | Bar |
|---|---|---|
| K1 | Style | A synthetic cursor drawn into the footage that scales with the window, about 1.5x the system size: a black **macOS arrow** with a white outline and a soft shadow that turns into the **pointing hand** over anything clickable (`cursor: 'auto'`, the default). `'arrow'` or `'hand'` keeps one shape. |
| K2 | Never | A dot or click circle (reads as a screen recorder), or a missing cursor during clicks |
| K3 | Motion | Smooth eased travel between targets with no jitter, and the cursor rests on the element being discussed |
| K4 | Click feedback | A press (scale 0.82 in 0.09 s, springs back in 0.22 s) and a short click sound in the mix (narrate.py plays `motion/sfx-kit/click.wav` at every recorded click); no ripple ring |

### 2.9 Opening, cast card, section card

| # | Property | Bar |
|---|---|---|
| O1 | First frame | No black or blank frame. The hero title is already blurring in at frame 0 (fully in by 0.5 s). |
| O2 | Opening card | Hero 132 px holds until about 1.0 s, settles (T11), then subtitle words reveal, hold until about 3.3 s, and exit 0.4 s. Card length about 3.4 s. |
| O3 | Cast card (when people appear) | Heading 72 px at top=250. Two 230 px circular avatars at x = 960 ± 280, top 410, shadow `0 30px 70px rgba(45,40,60,0.16), 0 8px 20px rgba(45,40,60,0.08)`. Avatars reveal at +0.4 / +0.6 s (scale 0.88→1, blur 12→0); names (46 px) and roles (30 px) follow 0.2 s later. About 2.6 s, after which the window rises over it (W6). |
| O4 | First UI | ≤ 6.0 s into the cut |
| O5 | Section card | A mid-cut question title ("Who is on the team?" form), 2.2 to 2.6 s, same reveal and exit |

### 2.10 End card and outro

| # | Property | Bar |
|---|---|---|
| X1 | End card | Brand mark about 128 px wide at top=330. Title 104 px with words revealed **about 0.1 s before narration says them**, then a 40 px tagline revealed the same way. About 5 s (the reference's 7.9 s led into its sweep). |
| X2 | Sweep | Only in a look with `end.kind: "sweep-logo"` (the house ends on the end card): a brand-gradient band (`linear-gradient(100deg, #FF7A2E, #FFB48A)`), skewed −4°, sweeps up over 0.8 s ease-in-out cubic and reveals a dark field `#121212` |
| X3 | Logo outro | `sweep-logo` only: the mark animates into a centred lockup (measured 700x100 at centre) and holds ≥ 3 s. Music fades out by the last 3 s, which are silent. |
| X5 | Their own outro | A demo with its own outro video (`outro_clip`) ends on it instead of X2 and X3, and the X1 end card shows no mark. The clip plays as given: every pixel of it, fitted inside the frame, with its own sound. Nothing is drawn on it and its logo is never altered. |
| X4 | Tail | From the last UI frame to the end ≈ 13 s (reference 82.6 → 95.9) |

### 2.11 Pacing

| # | Property | Bar |
|---|---|---|
| P1 | Overall | Reference: 95.9 s for 7 beats. Opening 0 to 6.0 → UI 6.0 to 28.7 → section card 28.8 to 31.0 → UI 31.0 to 53.3 → dark UI 53.3 to 67.7 → UI 67.7 to 82.6 → end card 82.6 to 90.5 → outro 90.5 to 95.9 |
| P2 | Shot length inside the window | 2 to 6 s between cuts or framing changes. A single uninterrupted window shot never exceeds 8 s. |
| P3 | Text dwell | Callouts 3 to 5 s; titles 2.2 to 3.4 s; end-card title and tagline ≥ 5 s |
| P4 | Holds | ≥ 0.6 s of still UI after each meaningful result (for example a reply landing) before the next action |

### 2.12 Audio

| # | Property | Reference (measured) | Bar |
|---|---|---|---|
| A1 | Narration | Present for 59 of 96 s (momentary > −16 LUFS). Starts at about 3 s. | Narration on every beat except the outro; ≥ 50% of runtime |
| A2 | Integrated loudness | −12.4 LUFS | **−14 LUFS ±1** (−12 is the hot ceiling) |
| A3 | True peak | −0.2 dBTP | **≤ −1.0 dBTP** (beat the reference; −0.2 clips after platform transcode) |
| A4 | Loudness range | 15.1 LU | ≤ 15 LU |
| A5 | Speech level | Speech-section RMS −13 to −16 dBFS; momentary peaks −8 to −10 LUFS | Same, ±2 dB |
| A6 | Music bed | Music-only gaps −26 to −28 LUFS momentary (RMS −27 dBFS), so 12 to 14 dB under speech-section RMS. It drops to −35 dBFS (lows removed) under one key visual moment. Starts at t=0 (−33.5 LUFS momentary). Fades out over the last 4 s. | Bed present from frame 0, 12 to 18 dB under narration, with ≥ 1 deliberate drop on a key moment |

### 2.13 Gates for any finished cut (`scripts/video-gate.py`)

`check-cut.py` holds the keynote cut to this whole bar. `video-gate.py` needs no plan and takes any finished mp4 (promo, how-to, social cut, launch ad), so it checks only what every video shares. It reads the file, not the footage's story.

| # | Property | Bar | Result |
|---|---|---|---|
| G1 | Blank picture | No run of flat frames of 1.0 s or more, except in the first and last 0.5 s. A run of 0.5 s or more is worth a look | FAIL at 1.0 s, LOOK from 0.5 s |
| G2 | Frozen stretch | The longest stretch where the picture is effectively identical is under 6 s | LOOK at 6 s |
| G3 | Quiet stretch | The longest stretch where little changes (a cursor or a clock still counts as quiet) is under 15 s | LOOK at 15 s |
| G4 | Decodes to the end | The decoded frames match the file's duration within 0.5 s | FAIL |
| G4a | Audio stream | The file has an audio stream. A silent cut is a normal intermediate | LOOK |

The 1 s in G1 was set on demo-studio's own sample videos. The house look holds about 0.33 s of flat dark between the brand sweep and the outro words, so a shorter bar fails good cuts. The 6 s and 15 s in G2 and G3 are starting points borrowed from the film gate in the open-source huashu-art-motion project (MIT), where they were calibrated on art films. That is why they only ask for a look.

### 2.14 Plan checks (`scripts/plan-lint.py`)

These read only `demo.json`, so they run before anything is recorded. Every line is a LOOK unless the tool runs with `--strict`, which turns each LOOK into a FAIL.

| # | Property | Bar | Result |
|---|---|---|---|
| N1 | Numbers on screen | A number in a card title or subtitle, a callout or a caption is also said in the same item's voiceover ("3" matches "three", "50%" matches "fifty percent"). Items with no voiceover are skipped | LOOK |
| N2 | Monotony | Fewer than three scenes in a row that each zoom in their first second, or that repeat the same explicit callout position. A card breaks a run | LOOK |

---

## 3. Gap table: current story-mode keynote cut vs the bar

Measured the same way on an earlier sample cut (37.5 s), built by `scripts/build-keynote.py` and `scripts/mk-assets.py`.

| Area | Ours (measured) | Bar | Gap |
|---|---|---|---|
| Audio | **No audio stream at all** | Narration + bed, −14 LUFS, TP ≤ −1 | Missing entirely |
| Font | `system-ui` → SF Pro (not licensed to bundle; Linux renders a fallback). Titles 600, captions 600 | Bundled Inter, 500 titles, 400 subtitles | Wrong family and weight, not portable |
| Callouts | Bare text, SF 600 44 px `#171918`, no pill, avatar or accent. **On screen for the whole scene (8.3 s and 22.6 s).** | 68 px pill at y=962, 30 px Inter 500, 3 to 5 s, person or accent variant | No callout component |
| Highlights | None | 3 px box in the product's brand accent, radius 12, halo, eased in after a zoom | Missing |
| Zoom model | Content-only zoompan inside a fixed frame. 1.5x, smoothstep 1.6 s. It crops arbitrarily (logo cut to "rkitekto") and leaves about 30% of the frame as empty grey sidebar (t=33 s). | Zoom inside the window to 1.5x, 0.8 s ease-out quint, the view centred on the target and kept inside the scene's crop | Too slow; the view is not aimed, so it crops arbitrarily |
| Window | Fixed 1600x900 at (160,44) showing the full 16:9 viewport at 0.83x. Body text cap ≈ 13 px at rest. | 1560x800 tight crop at 1.15x, body cap ≥ 18 px | UI about 35% too small; no crop |
| Background | Flat `#F2F3F5` at every sample point | Five-field drift of warm greys (`#CFCDCA` grey, `#F3CDB4` ember, `#FBFBFA` glow) | No colour, no depth |
| Transitions | Every cut dips through an empty background (0.4 s out + 0.4 s in; frame at t=3.0 s is blank) | Window rise 0.7 s ease-out, cuts inside a persistent window, no blank frames | Dead air at every join |
| Title cards | Static PNG, SF 600 112 to 124 px, 3% push-in, no word reveal, no accent word | Inter 500 132 px, per-word blur reveal, settle, one colour | Static and generic |
| Opening | 3.0 s static card; first UI at 3.0 s after a blank dip | Animated hero + subtitle (+ cast card); first UI ≤ 6 s | No motion and no "who" |
| Outro | Static 3.6 s card with a URL | Timed end card, gradient sweep, logo animation on dark, ≈ 13 s tail | No closing beat |
| Cursor | Drawn pointing hand at 0.83x | Drawn pointing hand, scales with window, never a dot | Small at 0.83x |
| Pacing | 2 scenes of 8.3 s and 22.6 s, single shots with scroll | 2 to 6 s shots, ≤ 8 s uninterrupted, zoom about every 11 s | Far too long per shot |
| Encode | 1.79 Mbps; colour **untagged**; irregular GOP (keyframes up to 8.3 s apart); B-frames | ≥ 3.5 Mbps, BT.709 tagged, 2 s GOP | Under spec |
| Faststart | Yes (`moov` at 36) | Yes | Already beats the reference |

---

## 4. Review checklist ("done when")

Run these on any new render. Each line is pass/fail. Frame grabs: `ffmpeg -ss <t> -i cut.mp4 -frames:v 1 f.png`.

**Encode and audio**
- [ ] `ffprobe` shows h264 High, 1920x1080, 30/1, yuv420p, `color_primaries=bt709`, `color_transfer=bt709`, `color_space=bt709`, `color_range=tv`.
- [ ] Video bitrate ≥ 1.0 Mbps. Keyframes every 2.0 s (`ffprobe -show_entries packet=pts_time,flags`).
- [ ] An AAC 48 kHz stereo stream exists, ≥ 160 kbps.
- [ ] `ffmpeg -i cut.mp4 -af ebur128=peak=true -f null -` gives I = −14 ±1 LUFS, true peak ≤ −1.0 dBTP, LRA ≤ 15 LU.
- [ ] Momentary loudness in narration-free gaps is −24 to −32 LUFS (the bed is audible, not silent and not competing).
- [ ] `moov` comes before `mdat`.

**First 10 seconds**
- [ ] Frame 0 is not black or blank; title glyphs are visible by 0.5 s.
- [ ] Title words enter one at a time with blur (check frames at 0.1 s steps).
- [ ] Exactly one word per title is in the accent colour.
- [ ] Title cap heights match the size table ±3 px (132 px hero → 96 px cap).
- [ ] First product UI appears by 6.0 s.

**Every window shot**
- [ ] The rest window is 1840x1024 ±4 px at x 40, y 28 (find the window bbox: pixels ≥ 252 on > 35% of a row/column).
- [ ] Corner radius 20 to 24 px; a soft shadow darkens the background by ≥ 20 levels just under the bottom edge.
- [ ] App body text cap height ≥ 14 px at rest, reached without breaking W11.
- [ ] No empty sidebar or blank panel takes more than 15% of the window.
- [ ] Entry: window top edge goes from ≥ 852 to 48 within 0.7 s ±0.1, mostly in the first half (ease-out).
- [ ] No frame between two window shots shows only the background (except a title card).
- [ ] No uninterrupted window shot is longer than 8 s.
- [ ] Every tightly cropped scene shows the whole page first and then pushes in, unless it continues the scene before it (`check-cut.py` W9, `plan-lint.py` W9).
- [ ] No crop edge cuts through a line of text (`check-cut.py` W10).
- [ ] No scene is zoomed in too far: UI 1.0 to 2.0x its size at rest, at most 2.1x at a zoom's peak (`plan-lint.py` and `check-cut.py` W11).
- [ ] At most 30% of the window is empty page, unless the app is too small to fill it within W11 (`check-cut.py` W12).

**Every zoom**
- [ ] The window stays at its rest rectangle through the whole zoom, with its full padding, corners and shadow; only the content inside it zooms (`check-cut.py` Z1).
- [ ] At the peak (1.5x) the target is in view and sharp, and the view is inside the scene's crop.
- [ ] Move takes 0.7 to 0.9 s, most of it in the first third, then a soft settle; the zoom-out is just as quick.
- [ ] Frames at rest and at the peak are sharp. (Only the camera and window styles blur mid-move.)
- [ ] Hold at zoom is 2.4 to 4.5 s.

**Highlights and callouts**
- [ ] Each highlight is 3 px in the product's brand accent ±8 per channel (neutral ink without one), radius ≈ 12, appears 0.1 to 0.3 s after a zoom lands, and tracks the UI during zoom-out.
- [ ] The UI under each highlight holds still and is not empty while the box shows (sample the raw take at the box's start, middle and end), and the box leaves before its clip ends.
- [ ] Pills are centred at y = 984 ±3, 68 ±2 px tall, 16 px corners, near-black with white text, on the window.
- [ ] Person pills: 50 px avatar, name in ink, role in grey. Statement pills: text in the product's brand accent (readable on white), ≤ 6 words.
- [ ] Each pill is on screen 3 to 5 s, enters within 0.1 s of the window landing, and never overlaps a zoomed window.
- [ ] Pill text cap height is 22 ±2 px (30 px Inter 500).

**Cursor**
- [ ] The cursor is the drawn arrow that turns into a hand over links and buttons; no dot or click circle appears.

**Ending**
- [ ] The end card reveals title words in step with narration (each word visible ≤ 0.2 s before it is spoken).
- [ ] Looks with `end.kind: "sweep-logo"` only: the outro has an animated brand transition into a logo lockup that holds ≥ 3 s. The house ends on the plain end card.
- [ ] Music has faded by the final 3 s; the last frame is the logo, not black.

**Typography (any frame with text)**
- [ ] The painted font is the bundled Inter (check with `CSS.getPlatformFontsForNode` at render time), not a system fallback.
- [ ] Titles use weight 500, not 600 or 700. Tracking is tight (about −3% of size on titles).

---

## 5. Fonts to bundle (all SIL Open Font License 1.1)

1. **Inter (v4, variable `wght` + `opsz`)**. This is the reference's own face: cap height is 0.727 em at every measured size from 30 to 132 px. Bundling it closes the font gap exactly. It has tabular figures and a full Latin Extended set for prices, times and Filipino names. It is the default.
2. **Inter Display** (the `opsz` end of the same variable file). Use it at ≥ 40 px (titles, end card). Display spacing is tighter and the shapes sharper, so 72 to 132 px titles look crisper than the reference without hand-tuned negative tracking. This is the one place we can beat the bar at no cost.
3. **Geist (variable)**. An alternative grotesk with slightly more geometric shapes and similar metrics. Use it for products whose own UI is set in a geometric sans, where Inter would look too close to the app text. It has a matching **Geist Mono** for code-view callouts.

Avoid SF Pro / `system-ui`: Apple's licence forbids bundling it, and it renders as a fallback face on Linux render machines. That is the main reason our current titles and captions look "not even good".
