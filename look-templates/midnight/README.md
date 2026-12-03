# Midnight

Built-in look template `midnight`, made by hand for demo-studio (no reference video). Bold and
ad-like: the app in a large window on one deep, flat shade of the product's own colour, dark
captions on the window, big left-set titles in white, a plain end card on the same colour.

- Frame: a 1792x1008 window at (64, 36), 16 px corners, a hairline edge and a deep shadow
- Background: one flat colour. With a demo `brand.accent` it is that colour moved 78% of the way
  to near black (`background.tint: "accent"`), so a blue product gets deep navy; without one, #151826.
  No gradient or glow
- Motion: the house zoom inside the window (1.5x in 0.8 s, ease-out quint)
- Type: Geist SemiBold 150 px titles, -5 tracking, set left, words blur in; white on the stage colour
- Captions: dark pills (`pill.style: "ink"`), 60 px tall with 14 px corners, on the window at y 982 (a white pill vanished on light apps)
- Entrance and ending: the window rises in over 0.9 s; a plain 5 s end card, no sweep or logo outro
- Audio: as the house look (-14 LUFS, music 13 dB under the voice)

Use it: `"template": "midnight"` in demo.json.

Previews (`preview/01..06.png`): Arkitekto (our own footage) in this look: title, wide page, the
push into the dashboard with a box, caption, end card, last frame.
