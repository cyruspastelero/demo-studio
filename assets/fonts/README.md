# Bundled fonts

Every word the keynote engine renders (titles, callout pills, end card) is set in one of these
files, loaded into headless Chrome with `@font-face` from a `data:` URI. No system font is used, so a
cut renders the same on macOS and Linux. Pick the family with `brand.font` in demo.json.

| brand.font | Files | Use |
| --- | --- | --- |
| `inter` (default) | `InterVariable.woff2` (text, `wght` + `opsz` axes), `InterDisplay-Regular.woff2`, `InterDisplay-Medium.woff2` | Inter Display for titles, subtitles and the end card (40 px and up), Inter for pills |
| `geist` | `GeistVariable.woff2` (`wght` axis), `GeistMonoVariable.woff2` | Products whose own UI is set in a geometric sans |
| `geist-mono` | `GeistMonoVariable.woff2` (`wght` axis) | Titles and pills of the `mono` look |
| `instrument-serif` | `InstrumentSerif-Regular.woff2` (400 only, latin subset) | Titles of the `paper` look (`title.font`) |

`FigtreeVariable.woff2` (`wght` axis, latin subset) is used by the `daylight` motion template, not by
the keynote engine. `DejaVuSansMono.ttf` and `DejaVuSansMono-Bold.ttf` (static regular and bold) are
used by the `papertrail` motion template: a wide monospace with the same design and widths as Menlo.

All five families (Inter, Inter Display, Geist, Geist Mono, Figtree) are also the built-in choices in
the studio editor's Font menu for on-screen text and caption pills (`scripts/fonts.mjs`). A demo can
add its own font files in its `fonts/` folder.

All are SIL Open Font License 1.1 (`OFL.txt` for Inter, `OFL-Geist.txt` for Geist, `OFL-Figtree.txt`
for Figtree, `OFL-InstrumentSerif.txt` for Instrument Serif), credited in the repo `NOTICE`,
except DejaVu Sans Mono: Bitstream Vera licence with DejaVu changes in the public domain
(`LICENSE-DejaVu.txt`, which must ship with the files).

## Where they came from

| File | Release | Archive SHA-256 |
| --- | --- | --- |
| Inter files | [rsms/inter v4.1](https://github.com/rsms/inter/releases/tag/v4.1), `Inter-4.1.zip` (33,707,794 bytes, published 2024-11-16), `web/` folder | `9883fdd4a49d4fb66bd8177ba6625ef9a64aa45899767dde3d36aa425756b11e` |
| Geist files | [vercel/geist-font v1.9.0](https://github.com/vercel/geist-font/releases/tag/v1.9.0), `geist-font-v1.9.0.zip` (published 2026-10-30), `Geist/webfonts/Geist[wght].woff2` and `GeistMono/webfonts/GeistMono[wght].woff2`, renamed | `1f2dd9ea90e68d0358a1d234a5f156807b2c3e0e295d78d87980a6dbad1fa58c` (matches the digest GitHub publishes for the asset) |
| DejaVu Sans Mono | [dejavu-fonts version_2_37](https://github.com/dejavu-fonts/dejavu-fonts/releases/tag/version_2_37), `dejavu-fonts-ttf-2.37.zip` (downloaded 2026-11-29), `ttf/DejaVuSansMono.ttf` and `ttf/DejaVuSansMono-Bold.ttf`, and `LICENSE` as `LICENSE-DejaVu.txt` | `7576310b219e04159d35ff61dd4a4ec4cdba4f35c00e002a136f00e96a908b0a` |
| Figtree | npm `@fontsource-variable/figtree` 5.3.0, `files/figtree-latin-wght-normal.woff2`, renamed (downloaded 2026-11-23 from cdn.jsdelivr.net); licence from github.com/erikdkennedy/figtree | n/a |
| Instrument Serif | npm `@fontsource/instrument-serif` 5.2.8, `files/instrument-serif-latin-400-normal.woff2`, renamed (downloaded 2026-11-28 from cdn.jsdelivr.net); licence from github.com/Instrument/instrument-serif | n/a |

File SHA-256:

```
693b77d4f32ee9b8bfc995589b5fad5e99adf2832738661f5402f9978429a8e3  InterVariable.woff2
3a9463a58c3e7ba1e3cd65b5dbff91a35c508ff78a104cd1121feff83efeb787  InterDisplay-Regular.woff2
f1227907684853882ad00d7f97ce9f64bc17b89a2a291a7d4ec84fccfa442934  InterDisplay-Medium.woff2
5c5588027e59e74e205b9d6c7fd877b261091cee367f6bb3a8d505da14cae512  GeistVariable.woff2
cf5bf55f69e043b1ecf04b0719119b7298e94add67ebcaa709a925b945b46b25  GeistMonoVariable.woff2
4ba7d3d096695818fe0686be4f1e82c6b05134e18a22260336130335027462dd  FigtreeVariable.woff2
5eb09b5ac0e28b67c2f041c8ba6d244604ca0c0980d65912ab2d47fed84ddc31  InstrumentSerif-Regular.woff2
b4a6c3e4faab8773f4ff761d56451646409f29abedd68f05d38c2df667d3c582  DejaVuSansMono.ttf
bce60f1b4421acd9ea51ba6623d7024ecbe6817a953e3654df62a5e6bdf8f769  DejaVuSansMono-Bold.ttf
```
