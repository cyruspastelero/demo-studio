# Papertrail

Motion template `papertrail`: a calm, explain-as-you-go look for developer tools, agents and CLIs.
Measured from a 3:23 light product explainer ([ANALYSIS.md](ANALYSIS.md); section 8 traces every value
in `style.json`). Style only: no footage, words, marks or sounds were taken from it.

- Stage: warm paper white (`#fafaf8`), flat, no tint, no glow
- Type: DejaVu Sans Mono (bundled, free licence; bold for accent words), matched to the reference by
  rendered shape with `motion/analysis/font-match.mjs`. Captions type in human bursts (4 to 9
  characters at 33 a second, short pauses between, a longer one after punctuation) with a block
  caret that blinks for 0.8 s after the last character, then goes
- Panels: white app windows with grey window dots, a 1 px line border, a soft neutral shadow and no
  tilt; they fade up in place (4 frames) and the camera pushes onto the action, then pulls back
- Transitions: 4-frame crossfades (130 ms), no blur, whips or drift
- Celebration: a drawn ring
- Cursor: arrow
- Sounds: its own set in `sfx/` (made by `make-sfx.mjs`), rebuilt from the numbers `sounds.mjs`
  measured: bell notes in D major that step through a melody as windows land, two-note plucks on
  small items, ticks and clicks on rows, typing under every typed line, a sub and chord on the
  lock-up, and a quiet looping drone bed (`sfx/bed.mp3`, used when the storyboard sets no music)

Use it for: explainers and launch films where the product is text, code or an agent, and the story is
"here is what happens, step by step". Set no music: the drone bed and the notes carry it, as in the
reference. Wide stills read better with large type: about 34 px on a 1600 px wide page.

Previews (`preview/01..10.jpg`): `examples/motion-gallery/storyboard.json` in this look (kinetic text,
card scatter, done ring, window panel, UI focus, phone, feature list, notifications, chart, lock-up).

Full examples in this look: `examples/mindprint-launch/` (a 63 s ad for an open-source agent skill) and
`examples/concept-explainer-launch/` (a 99 s film that uses the agentWindow, pageGlide, versionStory
and cardWall scenes made for this template).
