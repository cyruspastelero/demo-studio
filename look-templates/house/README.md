# House look

Built-in look template `house`: the demo-studio default, the look every demo gets without a
`template`. Its values equal `scripts/keynote/spec.py`, which is set out in
[docs/quality-bar.md](../../docs/quality-bar.md). Naming it in demo.json changes nothing
(`tests/smoke-templates.sh` checks the plan is identical).

- Window: 1840x1024 at (40, 28), so the app fills 91% of the frame with a thin, even margin; 14 px
  corners, a hairline edge and a soft lift; rises in over 0.7 s
- Background: one flat neutral grey, #ECEDEF. No gradient, glow, drift or vignette
- Zoom: the content zooms to 1.5x inside the window in 0.8 s, ease-out quint (fast off the mark, long soft settle); the window itself never moves
- Highlight boxes: 3 px stroke, 12 px corners, 15x9 px padding, 7% fill and a 6 px halo at 10%, 0.17 s after a zoom lands
- Captions: dark (`pill.style: "ink"`), white text, 68 px tall with 16 px corners, on the window and centred at y 984, 30 px Inter Medium
- Titles: Inter Display Medium 132 px, -4 tracking, set left at x 160, words blur in one by one, one colour
- Ending: a plain 5 s end card (logo, name, tagline) on the same grey. No sweep
- Audio: -14 LUFS, true peak under -1 dBTP, music 13 dB under the voice, 3 s silent tail

`brand.accent` is left out on purpose: without it, highlight boxes are neutral ink. Titles stay
one colour (`title.accent_word: false`). A demo sets its product colour in demo.json `brand.accent`;
it never tints the grey.

Previews (`preview/01..06.png`): Arkitekto's analytics page (our own footage) in this look: title,
wide page, the push into the dashboard with a box, caption, end card, last frame.
