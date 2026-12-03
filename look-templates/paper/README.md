# Paper

Built-in look template `paper`, made by hand for demo-studio (no reference video). Editorial and
calm: the app in a large square-cornered window on flat paper grey, Instrument Serif titles set
left that simply appear, dark square captions on the window and a plain end card.

- Frame: a 1840x1024 window at (40, 28), 4 px corners, a hairline and a soft warm shadow, on flat #EFEDE8
- Type: Instrument Serif Regular 140 px titles, -2 tracking, set left, one colour, no animation:
  they are simply there. Captions stay in Inter
- Captions: dark (`pill.style: "ink"`), 56 px tall with 4 px corners, on the window at y 984
- Motion: the house zoom inside the window (1.5x in 0.8 s, ease-out quint); the window rises in over 0.9 s
- Ending: a plain 6 s end card, no sweep
- Audio: as the house look (-14 LUFS, music 13 dB under the voice)

Instrument Serif ships in `assets/fonts/` (SIL OFL 1.1). A demo that sets its own `brand.font` or
`brand.title_font` file keeps its product font for titles, as with every look.

Use it: `"template": "paper"` in demo.json.

Previews (`preview/01..06.png`): Arkitekto (our own footage) in this look: title, wide page, the
push into the dashboard with a box, caption, end card, last frame.
