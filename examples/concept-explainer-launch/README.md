# Concept Explainer launch film (papertrail)

A 99 s film for [Concept Explainer](https://github.com/cyruspastelero/concept-explainer), an
open-source agent skill that turns a repo, a PR or a concept into one interactive page. It is the
`papertrail` template's longer sample, and the one to start from for an agent or developer tool. It
uses every scene type made for that template:

- `agentWindow`: a chat app window. The prompt is typed into the composer, the camera pushes onto it,
  the message is sent, and status rows tick in one by one (scenes 3 and 4).
- `pageGlide`: a tall page screenshot that scrolls, zooms onto a part and highlights rows, under a
  typed caption (scenes 5, 6, 8 and 11).
- `versionStory`: prompt cards for version 1 and version 2, each with the page it built (scene 10).
- `cardWall`: a pull-back from one card to a wall of projects, then the title (scene 12).

Render it from the plugin root:

```bash
node motion/render-motion.mjs examples/concept-explainer-launch/storyboard.json --check
node motion/render-motion.mjs examples/concept-explainer-launch/storyboard.json --size 16x9 --out /tmp/concept-explainer-16x9.mp4
```

Expected: `{"ok":true,"style":"papertrail","duration":99.1,"bpm":null,"scenes":13,...}`. About 5
minutes per size. Delete `examples/concept-explainer-launch/.motion-cache/` afterwards.

`media/`: screenshots of real Concept Explainer pages, built by its CLI from the `taskflow` sample
repo and its PR 512 (`pr-quiz-v1-tall.png` and `pr-quiz-v2-tall.png` are the quiz before and after
one data edit and rebuild), the library hub and its search, and covers of the other sample pages.
The cost rows in scene 3 are what `concept-explainer estimate` printed for that PR. `logo.svg` is
Concept Explainer's mark. Sound: all from the `papertrail` template; the storyboard sets no music.
