# mindprint launch ad sample (papertrail)

A 63 s launch ad for [mindprint](https://github.com/cyruspastelero/mindprint), an open-source agent
skill that turns a person's public record into a skill your agent can think with. It shows the
`papertrail` motion template: typed mono captions with a block caret, flat app windows, a prompt box,
progress tiles, a counter, a chart, and the template's own sounds and drone bed (no music track).

Render it from the plugin root:

```bash
node motion/render-motion.mjs examples/mindprint-launch/storyboard.json --check
node motion/render-motion.mjs examples/mindprint-launch/storyboard.json --size 16x9 --out /tmp/mindprint-16x9.mp4
```

Expected: `{"ok":true,"style":"papertrail","duration":63,"bpm":null,"scenes":14,...}`. About 3 minutes
per size. Delete `examples/mindprint-launch/.motion-cache/` afterwards.

`media/`:

- `status.png`, `quotes.png`, `check.png`: real output of the mindprint CLI on its Franklin example
  (`quotes.png` drops the `SKILL.md:line` column so each line fits).
- `case-card.png`: the first case card of the Franklin skill, as written in its `SKILL.md`.
- `homepage.png`: the first screen of mindprint.pastelero.ph, from the repo's `site/`.
- `logo.svg`: mindprint's mark.
- All the PNGs come from `make-media.mjs`: `node examples/mindprint-launch/media/make-media.mjs <mindprint checkout>`.
- Sound: all from the `papertrail` template (`motion-templates/papertrail/sfx/`): its bell and pluck notes, typing,
  ticks and the looping drone bed. The storyboard sets no music.

Every number on screen is from the mindprint repo: 120 quotes found by `mindprint quotes --strict`,
and the blind task scores (8 without the skill, 18 with it, of 20) from its README and `FIDELITY.md`.
