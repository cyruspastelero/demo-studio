# Quiet

Built-in look template `quiet`, copied by eye from a short reference video (a launcher extension
demo). Only its pace was kept; its wallpaper, product, words and logo were not. Redrawn on
2026-12-03 as full bleed: the small window on a dark field wasted half the frame.
Silent and to the point: one continuous take, no titles, no voice, no end card.

- Frame: full bleed. The window is the whole 1920x1080 frame with square corners and no shadow, so
  the app fills the screen and no background ever shows
- Motion: the window is there on frame 0 (no rise-in). The content zooms 1.5x inside the
  window in 0.9 s with a smooth in-out ease, onto what the cursor is doing, then back out
- Callouts: `keys` pills only, a dark keycap over the app near the bottom (centred at y 990, 72 px tall, 18 px
  corners, 40 px glyphs) shown for about a second while a shortcut is pressed: `"⌥ ⌘ ↑"`
- Highlights: a 3 px outline in the product colour, no fill or halo (the reference has none; use few)
- Titles: Geist, used only if a demo adds a card (the reference has none)
- Ending: `none`, the take just stops. Audio: none; leave `voice` out of demo.json

How to cut a demo like the reference (about 20 s):

1. One task, recorded as 2 to 4 scenes that continue each other; no title or end cards in `sequence`
2. A zoom on each thing the cursor opens (menus, a picked item), 2.4 to 4.5 s each
3. A `keys` callout each time a shortcut is pressed: `{"at": 1.2, "dur": 1.1, "kind": "keys", "text": "⌘ K"}`
4. No `voiceover`, no `voice` block, no music

Filled by eye (the copier's numbers were off: no scene cuts, no title, no end card, no sound):

- [x] Window: full bleed (2026-12-03), not the reference's floating window
- [x] Zoom scale, length and ease from the frames around the first zoom
- [x] Pill: keycap position, height, corners and glyph size
- [x] Background: none shows (full bleed)
- [x] Shadow, ending, name, description, best_for

Use it: `"template": "quiet"` in demo.json.

Previews (`preview/01..06.png`): Arkitekto (our own footage) in this look, no cards: the
dashboard full bleed, the push in, a zoom with a box, and the last frame.
