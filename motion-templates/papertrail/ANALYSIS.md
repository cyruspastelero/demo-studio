# papertrail: measured style analysis (a light product explainer)

Source: a light product explainer, 1920x1080, 30 fps, 3:23, stereo. Style only: no assets, words,
marks or sounds from it are reused. Machine-readable numbers: `measurements.json`. Scripts:
`../../motion/analysis/*.mjs`.

## 1. Cuts and shots

`cuts.mjs` finds **no hard cuts** (max scene score 0.23). `events.mjs` finds 58 soft events. Frame by
frame at 30 fps they are linear opacity crossfades of 3 to 5 frames (0.10 to 0.17 s; the next
caption's first character types inside the fade), and camera pushes: 1.4 to 1.6x onto the prompt box
or the action over 0.53 to 0.77 s, cubic-bezier(0.6, 0.25, 0.4, 0.75), with the stage dimming from
`#fafaf8` to `#bdbbb7` over 15 frames; the pull-back mirrors it. Shots are long:
captions hold 3 to 6 s, windows 4 to 8 s.

## 2. Colour

`colors.mjs` at 1, 57 and 141 s: the stage is `#fafaf8` in every corner and edge (99.8% of the frame
on caption shots). Ink `#1c1c19`, muted `#6a6a68`, windows `#ffffff` with a `#e6e6e3`-ish line. One
state colour: green `#1e9d62` for a "public" switch. Accent words are blue, orange or green, one
colour per line.

## 3. Type

Captions are monospace, regular weight, centred, at most two lines: 44 px at 1080 (0.041H) with a
0.070H line pitch. Emphasis is a bold word in ink or in the accent, coloured as it types.
`font-match.mjs` rendered candidate monospace fonts over a caption line: DejaVu Sans Mono matched
the letter shapes best of the fonts we may ship. A solid block caret, one character wide, is on while
typing, blinks at about a 0.7 s period for 0.5 to 1 s after the last character, then is removed.

## 4. Typing

At 30 fps, captions type in bursts: 3 to 8 characters at one a frame, then a 3 to 8 frame pause,
longer after commas and line ends. Net 21 to 26 characters a second. `motion/engine/typing.js` is
that model (deterministic, so every render is the same).

## 5. Panels

App windows sit flat (no tilt), about 70% of the frame wide, with grey window dots, a 1 px light
border, about 20 px corners (1.5% of width) and a soft, neutral, low shadow. Captions sit above them.

## 6. Motion

Windows fade up in place over 4 frames, with no travel or blur. Holds do not move at all. List rows
arrive one every 0.5 to 0.65 s, each fading and rising slightly over 4 frames.

## 7. Sound

`sounds.mjs` (every event's kind, pitch, partials, decay and level): no music track, only a quiet
drone in D at about -31 dBFS. The key is D major. The kinds:

- bell notes (D4, F#4, B3, D4 in that order; 2nd partial -15 dB, 3rd -17 dB, about -6 dB/s) when a
  window or a result lands, 0.1 to 0.2 s after it
- short plucks (E4 then G3, 0.27 s apart, about -28 dB/s) on small items
- a swish of about 0.19 s whose brightness falls as it fades, on screen changes
- typing: a train of key sounds about 97 ms apart, about -9 dB under the loudest event
- ticks (bright, 52 ms) and clicks (a woody 46 ms tock near 1.1 kHz) on each step
- a D1 sub under a soft chord on the closing lock-up

`make-sfx.mjs` synthesises our own versions of these (nothing is sampled from the reference).

## 8. Where each `style.json` value comes from

| Value | From |
|---|---|
| `palette.light.bg` `#fafaf8`, `ink`, `muted`, `panel` | section 2 |
| `palette.light.line` `#e6e6e3`, `shadowTint` ink | section 5 (neutral shadow) |
| `fonts.*` DejaVu Sans Mono, regular and bold files, `accent: color` | section 3 (font-match, bold emphasis) |
| `type.title` and `body` 4.1, `hero` 5.6, `small` 3.4, `lineHeight` 1.7 | section 3 (0.041H captions, 0.070H pitch) |
| `text.reveal: type`, `burst` {cps 33, 4-9 chars, 50-130 ms pauses, 200 ms after punctuation}, `caret` {block, ink, blinkMs 700, holdMs 800} | sections 3 and 4 |
| `motion.transition: fade`, `exitMs` 130, linear, `exitScale` 1 | section 1 |
| `motion.drift` 0 | section 6 (holds do not move) |
| `motion.enterMs` 133, linear | section 6 (4-frame fade in place) |
| `panel.tilt` 0, `radius` 0.018, `border` 1px LINE, `chromeBar` | section 5 |
| `background.kind: flat`, `tint` 0 | section 2 |
| `sfx` (whoosh cycles the bell melody, pop the plucks), `bed` at -22 dB | section 7 |
| `doneVariant: ring`, `cursor: arrow` | the reference shows no confetti; its pointer is an arrow |
