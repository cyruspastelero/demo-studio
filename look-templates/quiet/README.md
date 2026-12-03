# Quiet

Built-in look template `quiet`, copied by eye from a short reference video (a launcher extension
demo). Only its pace and framing were kept; its wallpaper, product, words and logo were not.
Silent and to the point: one continuous take, no titles, no voice, no end card.

- Frame: a 920x582 window centred at (500, 262), about half the frame wide, on a dark graphite
  field with soft grey glows; 18 px corners, a deep shadow and a hairline edge
- Motion: the window is there on frame 0 (no rise-in). The content zooms 1.5x inside the
  window in 0.9 s with a smooth in-out ease, onto what the cursor is doing, then back out
- Callouts: `keys` pills only, a dark keycap under the window (centred at y 995, 72 px tall, 18 px
  corners, 40 px glyphs) shown for about a second while a shortcut is pressed: `"⌥ ⌘ ↑"`
- Highlights: a thin light outline, no fill or halo (the reference has none; use few)
- Titles: Geist, used only if a demo adds a card (the reference has none)
- Ending: `none`, the take just stops. Audio: none; leave `voice` out of demo.json

How to cut a demo like the reference (about 20 s):

1. One task, recorded as 2 to 4 scenes that continue each other; no title or end cards in `sequence`
2. A zoom on each thing the cursor opens (menus, a picked item), 2.4 to 4.5 s each
3. A `keys` callout each time a shortcut is pressed: `{"at": 1.2, "dur": 1.1, "kind": "keys", "text": "⌘ K"}`
4. No `voiceover`, no `voice` block, no music

Filled by eye (the copier's numbers were off: no scene cuts, no title, no end card, no sound):

- [x] Window rect and corners from the rest frame
- [x] Zoom scale, length and ease from the frames around the first zoom
- [x] Pill: keycap position, height, corners and glyph size
- [x] Background: our own graphite field, not the reference's wallpaper
- [x] Shadow, ending, name, description, best_for

Use it: `"template": "quiet"` in demo.json.

Previews (`preview/01..06.png`): the todo sample cut in this look with keycaps and no cards:
first frame, typing with the ↩ keycap, a zoom, a zoomed list, a filter, the last frame.
