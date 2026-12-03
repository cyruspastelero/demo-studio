# Mono

Built-in look template `mono`, made by hand for demo-studio (no reference video). Flat and
technical: one even grey, a large square window with a hairline edge, Geist Mono for titles and
captions, square dark tags, titles that fade in and a short end card.

- Frame: a 1840x1024 window at (40, 28), square corners and a 1 px line instead of a shadow, on
  flat #E6E6E6 (no glow, even with a product accent)
- Type: Geist Mono Medium 120 px titles, -3 tracking, set left, fading in; captions in Geist Mono too
- Captions: square dark 52 px tags (`pill.style: "ink"`) on the window at y 984; highlight boxes 2 px, square, no fill or halo
- Motion: the house zoom inside the window (1.5x in 0.8 s, ease-out quint); the window rises in over 0.3 s
- Ending: a short 3 s plain end card, no sweep or logo outro
- Audio: as the house look (-14 LUFS, music 13 dB under the voice)

`brand.accent` is left out: a demo sets its product colour in demo.json; it colours the boxes,
never the background.

Use it: `"template": "mono"` in demo.json.

Previews (`preview/01..06.png`): Arkitekto (our own footage) in this look: title, wide page, the
push into the dashboard with a box, caption, end card, last frame.
