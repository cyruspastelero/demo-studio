"""The preview page (scripts/storyboard.py): what the video will look like, shown to the user before
anything is recorded or cut. Top to bottom: what the agent will do, the look, colours, vibe and music
to pick (each with "You decide", which hands the pick to the agent; each free music bed can be played,
and the user can add their own file), then every scene and card in cut
order with the frames the real engine drew, its length, narration and on-screen text and a comment
box, and a bar with the two ways to finish: approve, or send changes. The same page, with small
inline pictures and nothing to fill in, is screenshotted into the contact sheet. All text is escaped."""
from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Callable

from . import spec
from .model import Card, Plan, Shot
from .preview_choices import AUTO, BEDS, NO_MUSIC, OWN_MUSIC, TONES, VIBES
from .spec import Rect


@dataclass(frozen=True)
class Frame:
    item: object                   # the Shot or Card it belongs to
    kind: str                      # wide | open | zoom | crop | card | outro
    caption: str
    t: float                       # cut seconds
    png: Path
    marks: tuple[tuple[str, Rect], ...] = field(default=())  # (label, frame px) drawn over the picture


@dataclass(frozen=True)
class LookOption:
    """One look template the user can pick, with frames of their own demo drawn in it."""
    id: str
    name: str
    description: str
    pictures: tuple[Path, ...] = ()
    current: bool = False          # the look the scenes below are drawn in
    suggested: bool = False        # what the agent would pick from the product's traits


@dataclass(frozen=True)
class Options:
    """What the page offers besides the scenes. Empty: a plain storyboard with comment boxes."""
    looks: tuple[LookOption, ...] = ()
    notes: str = ""                # what the agent will do in the app (storyboard/notes.txt)
    recorded: bool = False         # the pictures are the real takes, so approving starts the cut


def push_marks(shot: Shot, focus: tuple[float, float] | None) -> tuple[tuple[str, Rect], ...]:
    """On the whole-page frame: the crop it pushes into and the first zoom's target, in frame px
    (the window at rest showing `shot.wide`). Drawn on the page only, never in the video."""
    if not shot.wide:
        return ()
    rest, wide = spec.WINDOW_REST, shot.wide
    k = rest.w / wide.w

    def place(r: Rect) -> Rect:
        return Rect(rest.x + (r.x - wide.x) * k, rest.y + (r.y - wide.y) * k, r.w * k, r.h * k)

    marks = [("crop", place(shot.crop))]
    if focus:
        sx = shot.crop.x + (focus[0] - rest.x) / shot.scale
        sy = shot.crop.y + (focus[1] - rest.y) / shot.scale
        marks.append(("target", place(Rect(sx - 12, sy - 12, 24, 24))))
    return tuple(marks)


CSS = """
:root { color-scheme: light dark; --bg: #F6F5F3; --card: #FFFFFF; --ink: #1A1A1A; --muted: #5E5E5E;
  --line: #E2E0DC; --mark: #E8622A; }
@media (prefers-color-scheme: dark) { :root { --bg: #161616; --card: #202020; --ink: #EDEDED; --muted: #A3A3A3;
  --line: #333333; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 16px/1.5 system-ui, sans-serif; }
main { max-width: 1240px; margin: 0 auto; padding: 32px 16px 64px; }
h1 { font-size: 28px; margin: 0 0 4px; } h2 { font-size: 19px; margin: 0; }
.meta, .muted { color: var(--muted); } .meta span + span::before { content: " · "; }
.swatch { display: inline-block; width: 12px; height: 12px; border-radius: 3px; vertical-align: -1px; }
.legend { margin: 12px 0 0; font-size: 14px; }
.warn { margin: 16px 0 0; padding: 12px 16px; border: 1px solid var(--line); border-radius: 10px; font-size: 14px; }
.warn ul { margin: 4px 0 0; padding-left: 20px; } .warn summary { cursor: pointer; color: var(--muted); }
section { background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 18px; margin-top: 18px; }
.head { display: flex; flex-wrap: wrap; gap: 4px 14px; align-items: baseline; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 4px 14px; margin: 10px 0 14px; font-size: 15px; }
dt { color: var(--muted); } dd { margin: 0; }
.frames { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; }
figure { margin: 0; } figcaption { font-size: 14px; color: var(--muted); margin-top: 6px; }
.shot { position: relative; aspect-ratio: 16 / 9; border-radius: 8px; overflow: hidden; border: 1px solid var(--line); }
.shot img { display: block; width: 100%; height: 100%; }
.mark { position: absolute; border: 2px dashed var(--mark); border-radius: 4px; }
.mark.target { border-style: solid; border-radius: 50%; background: rgba(232, 98, 42, 0.25); }
.intro { margin: 14px 0 0; font-size: 17px; max-width: 70ch; }
.notes { white-space: pre-wrap; margin: 8px 0 0; font-size: 15px; }
fieldset { border: 0; padding: 0; margin: 18px 0 0; min-width: 0; }
legend { font-weight: 600; padding: 0; margin-bottom: 8px; }
.options { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px; }
.options.looks { grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
.option { position: relative; display: block; padding: 12px; border: 1px solid var(--line); border-radius: 10px;
  background: var(--bg); cursor: pointer; }
.option:hover { border-color: var(--muted); }
.option input { position: absolute; opacity: 0; }
.option:has(input:checked) { border-color: var(--mark); box-shadow: 0 0 0 2px var(--mark); }
.option:has(input:focus-visible) { outline: 2px solid var(--ink); outline-offset: 2px; }
.option strong { display: block; } .option small { display: block; color: var(--muted); font-size: 13px; line-height: 1.4; }
.option .pics { display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px; margin-bottom: 10px; }
.option .pics img { display: block; width: 100%; aspect-ratio: 16 / 9; border-radius: 5px; border: 1px solid var(--line); }
.tag { display: inline-block; margin-left: 6px; padding: 0 7px; font-size: 12px; font-weight: 500; border-radius: 99px;
  border: 1px solid var(--line); color: var(--muted); vertical-align: 1px; }
.option audio { display: block; width: 100%; height: 32px; margin-bottom: 8px; }
.option input[type=file] { position: static; opacity: 1; display: block; width: 100%; margin-bottom: 8px; font-size: 13px; }
.option.offline audio, .option.offline input[type=file] { display: none; }
.tone { display: flex; height: 26px; border-radius: 5px; overflow: hidden; margin-bottom: 8px; border: 1px solid var(--line); }
.tone i { flex: 1; }
.bar { position: sticky; bottom: 0; z-index: 2; margin-top: 18px; padding: 12px 16px; background: var(--card);
  border: 1px solid var(--line); border-radius: 14px 14px 0 0; display: flex; flex-wrap: wrap; gap: 10px 14px;
  align-items: center; box-shadow: 0 -6px 24px rgba(0, 0, 0, 0.08); }
.bar #comment-status { flex: 1 1 220px; font-size: 14px; color: var(--muted); }
button.primary { background: var(--ink); color: var(--card); border-color: var(--ink); font-weight: 600; }
button:hover { border-color: var(--muted); } button:disabled { opacity: 0.5; cursor: default; }
.sent { display: none; } body.done .sent { display: block; } body.done .bar button { display: none; }
body.sheet main { max-width: 1600px; padding: 24px; }
.comment { margin-top: 14px; } .comment label { display: block; font-size: 14px; color: var(--muted); margin-bottom: 4px; }
textarea { width: 100%; min-height: 64px; padding: 8px 10px; font: inherit; font-size: 15px; color: var(--ink);
  background: var(--bg); border: 1px solid var(--line); border-radius: 8px; resize: vertical; }
textarea:focus { outline: 2px solid var(--mark); outline-offset: 1px; }
.overall textarea { min-height: 88px; }
.status { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; margin-top: 10px; font-size: 14px; }
button { font: inherit; font-size: 14px; padding: 6px 14px; color: var(--ink); background: var(--card);
  border: 1px solid var(--line); border-radius: 8px; cursor: pointer; }
.next ol { margin: 8px 0 0; padding-left: 22px; } .next li + li { margin-top: 6px; }
.next q { font-weight: 600; quotes: "\\201C" "\\201D"; }
body.sheet section { display: grid; grid-template-columns: 300px 1fr; gap: 16px; padding: 12px; margin-top: 10px; }
body.sheet dl { gap: 2px 8px; margin: 6px 0 0; font-size: 13px; }
body.sheet .frames { grid-template-columns: repeat(2, 1fr); }
"""


def seconds_of(item) -> float:
    frames = item.frames + (item.outro_frames if isinstance(item, Card) else 0)
    return frames / spec.FPS


def on_screen(entry: dict) -> list[str]:
    texts = []
    for c in entry.get("callouts", []):
        kind = c.get("kind", "statement")
        texts.append(f"{c['text']}, {c.get('role', '')}".strip(", ") if kind == "person" else c["text"])
    if "callouts" not in entry and entry.get("caption"):
        texts.append(entry["caption"])
    return texts


def figure(frame: Frame, src: Callable[[Path], str]) -> str:
    marks = "".join(
        f'<div class="mark {escape(label)}" style="left:{r.x / spec.FRAME_W:.2%};top:{r.y / spec.FRAME_H:.2%};'
        f'width:{r.w / spec.FRAME_W:.2%};height:{r.h / spec.FRAME_H:.2%}"></div>' for label, r in frame.marks)
    return (f'<figure><div class="shot"><img src="{escape(src(frame.png))}" alt="{escape(frame.caption)}">{marks}</div>'
            f"<figcaption>{escape(frame.caption)} ({frame.t:.1f} s into the cut)</figcaption></figure>")


def comment_box(key: str, label: str) -> str:
    return (f'<div class="comment"><label for="c-{escape(key)}">{escape(label)}</label>'
            f'<textarea id="c-{escape(key)}" data-comment="{escape(key)}" data-label="{escape(label)}" '
            f'placeholder="What should change here? Leave empty if it looks right."></textarea></div>')


def item_section(item, entry: dict, frames: list[Frame], source: str, src: Callable[[Path], str],
                 sheet: bool = False) -> str:
    rows = [("Length", f"{seconds_of(item):.1f} s")]
    if isinstance(item, Card):
        name = {"hero": "Title card", "section": "Section card", "end": "End card"}[item.kind]
        heading = f"{name}: {item.title}"
        if item.subtitle:
            rows.append(("Subtitle", item.subtitle))
    else:
        heading = f"Scene {item.key}"
        texts = on_screen(entry)
        rows.append(("On screen", " / ".join(texts) if texts else "no pill"))
        rows.append(("Picture", source))
        crop = ", ".join(f"{v / item.plan_scale:.0f}" for v in item.crop)  # as written in demo.json
        rows.append(("Framing", f"crop [{crop}] (demo.json px) of the {item.source_size[0]}x{item.source_size[1]} take"
                     + (", opens on the whole page first" if item.wide else "")))
    rows.insert(1, ("Narration", entry.get("voiceover", "").strip() or "none"))
    details = "".join(f"<dt>{escape(k)}</dt><dd>{escape(v)}</dd>" for k, v in rows)
    pictures = "".join(figure(f, src) for f in frames)
    comment = "" if sheet else comment_box(item.key, f"Comment on this {'card' if isinstance(item, Card) else 'scene'} ({heading})")
    return (f'<section data-item="{escape(item.key)}"><div><div class="head"><h2>{escape(heading)}</h2></div>'
            f'<dl>{details}</dl></div><div class="frames">{pictures}</div>{comment}</section>')


OVERALL = ('<section class="overall"><h2>The whole video</h2>'
           + comment_box("overall", "Anything about the whole video (pace, order, wording, music, voice)")
           + "</section>")


def option(group: str, value: str, name: str, says: str, extra: str = "", tag: str = "", checked: bool = False) -> str:
    badge = f'<span class="tag">{escape(tag)}</span>' if tag else ""
    return (f'<label class="option"><input type="radio" name="choice-{escape(group)}" value="{escape(value)}"'
            f'{" checked" if checked else ""}>{extra}<strong>{escape(name)}{badge}</strong>'
            f"<small>{escape(says)}</small></label>")


def look_picker(looks: tuple[LookOption, ...], src: Callable[[Path], str]) -> str:
    suggested = next((o.name for o in looks if o.suggested), "")
    cards = [option("look", AUTO, "You decide", f"The agent picks the look that suits the product"
                    f"{f' (it would pick {suggested})' if suggested else ''}.", checked=True)]
    for o in looks:
        pics = "".join(f'<img src="{escape(src(p))}" alt="{escape(o.name)} look" loading="lazy">' for p in o.pictures)
        tag = "shown below" if o.current else "suggested" if o.suggested else ""
        cards.append(option("look", o.id, o.name, o.description, f'<div class="pics">{pics}</div>' if pics else "", tag))
    return f'<fieldset><legend>Look</legend><div class="options looks">{"".join(cards)}</div></fieldset>'


def tone_picker() -> str:
    cards = [option("colours", AUTO, "You decide", "The agent matches the colours to the product.", checked=True)]
    for key, tone in TONES.items():
        colours = tone["brand"].get("background", {}).get("fields", [])[:4]
        strip = "".join(f'<i style="background:{escape(c[:7])}"></i>' for c in colours)
        cards.append(option("colours", key, tone["name"], tone["says"], f'<div class="tone">{strip}</div>' if strip else ""))
    return f'<fieldset><legend>Colours</legend><div class="options">{"".join(cards)}</div></fieldset>'


def vibe_picker() -> str:
    cards = [option("vibe", AUTO, "You decide", "The agent sets the pace, music and voice to fit the story.", checked=True)]
    cards += [option("vibe", key, vibe["name"], vibe["says"]) for key, vibe in VIBES.items()]
    return f'<fieldset><legend>Vibe</legend><div class="options">{"".join(cards)}</div></fieldset>'


def music_picker() -> str:
    cards = [option("music", AUTO, "You decide", "The agent picks a free bed below that fits the vibe.", checked=True)]
    for bed in BEDS:
        player = (f'<audio controls preload="none" src="music/{escape(bed.id)}.mp3" '
                  f'aria-label="Listen to {escape(bed.name)}"></audio>')
        cards.append(option("music", bed.id, bed.name, bed.says, player, "free"))
    cards.append(option("music", NO_MUSIC, "No music", "Only the voice and the clicks."))
    own = ('<input type="file" id="own-music" accept="audio/mpeg,audio/mp4,audio/x-m4a,audio/wav,.mp3,.m4a,.wav">'
           '<audio controls preload="none" id="own-player" hidden aria-label="Listen to your music"></audio>')
    cards.append(option("music", OWN_MUSIC, "Your own music",
                        "An MP3, M4A or WAV you have the rights to use. Instrumental works best.", own))
    return ('<fieldset><legend>Music</legend><p class="muted">Plays under the narration, about 13 dB below the '
            f'voice. Press play to listen.</p><div class="options music">{"".join(cards)}</div></fieldset>')


def pickers(options: Options, src: Callable[[Path], str]) -> str:
    return ('<section class="choices"><h2>Style</h2><p class="muted">Pick what you like, or leave "You decide" '
            "and the agent chooses for this product and tells you why.</p>"
            + look_picker(options.looks, src) + tone_picker() + vibe_picker() + music_picker() + "</section>")


def decision_bar(recorded: bool) -> str:
    go = "Approve and cut the video" if recorded else "Approve and record"
    return ('<div class="bar"><span id="comment-status" role="status">Not saved yet</span>'
            '<button type="button" id="copy-comments">Copy for the agent</button>'
            '<button type="button" id="send-changes" data-decision="changes">Send changes</button>'
            f'<button type="button" id="approve" class="primary" data-decision="approved">{escape(go)}</button>'
            '<p class="sent" role="status"></p></div>')


# Saves the comment boxes: to the --serve server (POST /comments) when the page came from it, and to
# this browser's localStorage either way (keyed by build, so a rebuilt storyboard starts empty).
SCRIPT = r"""
(() => {
  const boxes = [...document.querySelectorAll('textarea[data-comment]')];
  const radios = [...document.querySelectorAll('input[type=radio][name^="choice-"]')];
  const groups = [...new Set(radios.map((r) => r.name))];
  const status = document.getElementById('comment-status');
  const sent = document.querySelector('.sent');
  const served = location.protocol === 'http:';
  const key = 'storyboard-comments:' + document.body.dataset.build;
  const picked = (name) => (radios.find((r) => r.name === name && r.checked) || {}).value || 'auto';
  const collect = () => ({ ...Object.fromEntries(boxes.map((b) => [b.dataset.comment, b.value])),
    ...Object.fromEntries(groups.map((g) => [g, picked(g)])) });
  const fill = (saved) => {
    boxes.forEach((b) => { if (typeof saved[b.dataset.comment] === 'string') b.value = saved[b.dataset.comment]; });
    radios.forEach((r) => { if (saved[r.name] === r.value) r.checked = true; });
  };
  const say = (text) => { status.textContent = text; };
  const keep = () => { try { localStorage.setItem(key, JSON.stringify(collect())); return true; } catch { return false; } };
  const local = () => { try { return JSON.parse(localStorage.getItem(key) || '{}'); } catch { return {}; } };
  const asText = () => {
    const picks = groups.map((g) => g.replace('choice-', '') + ': ' + picked(g)).join('\n');
    const text = boxes.filter((b) => b.value.trim()).map((b) => b.dataset.label + ':\n' + b.value.trim()).join('\n\n');
    return 'Preview feedback\n\n' + picks + '\n\n' + (text || 'No comments.');
  };
  let timer = null;
  async function post(extra) {
    const response = await fetch('/comments', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...collect(), ...extra }) });
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(answer.error || response.statusText);
  }
  async function save() {
    const kept = keep();
    if (!served) return say(kept ? 'Saved in this browser only: use Copy for the agent' : 'Not saved: use Copy for the agent');
    try {
      await post({});
      say('Saved for the agent at ' + new Date().toLocaleTimeString());
    } catch (error) {
      say('Not saved for the agent (' + error.message + '): use Copy for the agent');
    }
  }
  const changed = () => { say('Unsaved changes...'); clearTimeout(timer); timer = setTimeout(save, 700); };
  boxes.forEach((b) => b.addEventListener('input', changed));
  radios.forEach((r) => r.addEventListener('change', changed));
  async function copy(lead) {
    try {
      await navigator.clipboard.writeText(lead + asText());
      say('Copied: paste it to the agent');
    } catch {
      say('Could not copy: select the text and copy it by hand');
    }
  }
  document.getElementById('copy-comments').addEventListener('click', () => copy(''));
  document.querySelectorAll('button[data-decision]').forEach((button) => button.addEventListener('click', async () => {
    const decision = button.dataset.decision;
    clearTimeout(timer);
    keep();
    if (!served) return copy((decision === 'approved' ? 'Approved.' : 'Please make these changes.') + '\n\n');
    try {
      await post({ decision });
      document.body.classList.add('done');
      sent.textContent = decision === 'approved'
        ? 'Approved. The agent is carrying on; you can close this page.'
        : 'Sent. The agent is working on your changes and will open a new preview. You can close this page.';
      say('');
    } catch (error) {
      say('Could not reach the agent (' + error.message + '): use Copy for the agent and paste it in the chat');
    }
  }));
  const players = [...document.querySelectorAll('audio')];
  players.forEach((a) => a.addEventListener('play', () => players.forEach((b) => { if (b !== a) b.pause(); })));
  const ownRadio = radios.find((r) => r.name === 'choice-music' && r.value === 'own');
  const ownPlayer = document.getElementById('own-player');
  const showOwn = () => { ownPlayer.src = 'music/own?' + Date.now(); ownPlayer.hidden = false; };
  const upload = document.getElementById('own-music');
  if (upload) upload.addEventListener('change', async () => {
    const file = upload.files[0];
    if (!file) return;
    if (!served) return say('Open the page from the link the agent gave you to add your own music');
    say('Adding ' + file.name + '...');
    try {
      const response = await fetch('/music', { method: 'POST', headers: { 'Content-Type': file.type || 'audio/mpeg' }, body: file });
      const answer = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(answer.error || response.statusText);
      showOwn();
      ownRadio.checked = true;
      changed();
    } catch (error) {
      say('Could not add ' + file.name + ' (' + error.message + ')');
    }
  });
  if (!served) {
    fill(local());
    players.forEach((a) => a.closest('.option')?.classList.add('offline'));
    return say('Opened as a file: use Copy for the agent when you are done');
  }
  fetch('/comments').then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.statusText))))
    .then((saved) => {
      fill(Object.keys(saved).length ? saved : local());
      if (ownRadio.checked) showOwn();
      say('Your picks and comments save for the agent as you go');
    })
    .catch(() => { fill(local()); say('Could not reach the preview server: use Copy for the agent'); });
})();
"""


def page(cfg: dict, plan: Plan, frames: list[Frame], sources: dict[str, str], look: dict,
         src: Callable[[Path], str], sheet: bool = False, options: Options | None = None) -> str:
    """The preview as one HTML page. `src` turns a picture into an img src (a relative path for
    index.html, a small data: URI for the contact sheet). `options` adds the style pickers and notes."""
    options = options or Options()
    fonts = look["font"] if look["title_font"] == look["font"] else f"{look['font']}, titles {look['title_font']}"
    meta = [f"{len([i for i in plan.items if isinstance(i, Shot)])} scenes", f"about {look['seconds']:.0f} s",
            f"look {look['template']}", f"font {fonts}"]
    if look.get("painted"):
        meta.append(f"painted {', '.join(look['painted'])}")
    swatch = f'<span><i class="swatch" style="background:{escape(look["accent"][:7])}"></i> accent {escape(look["accent"][:7])}</span>'
    warnings = "".join(f"<li>{escape(w)}</li>" for w in plan.warnings)
    body = [f"<h1>{escape(look['title'])}: preview</h1>",
            '<div class="meta">' + "".join(f"<span>{escape(m)}</span>" for m in meta) + swatch + "</div>",
            '<p class="legend muted">Every picture is drawn by the same engine as the final cut. Dashed box: '
            "the crop a scene pushes into. Dot: its zoom target. Neither is in the video.</p>"]
    if not sheet:
        body.append('<p class="intro">' + ("These frames come from the recorded takes. Nothing is cut until you approve."
                    if options.recorded else "This is the plan, drawn the way the video will look. Nothing is recorded "
                    "until you approve.") + " Pick a style, comment on any scene, then press a button at the bottom.</p>")
    if options.notes.strip() and not sheet:
        body.append(f'<section><h2>What the agent will do</h2><p class="notes">{escape(options.notes.strip())}</p></section>')
    if warnings and not sheet:
        body.append(f'<details class="warn"><summary>Notes for the agent ({len(plan.warnings)} from the plan check)'
                    f"</summary><ul>{warnings}</ul></details>")
    if not sheet:
        body.append(pickers(options, src))
    for item in plan.items:
        own = [f for f in frames if f.item is item]
        entry = cfg["sequence"][item.index]
        body.append(item_section(item, entry, own, sources.get(item.key, ""), src, sheet))
    if not sheet:
        body.append(OVERALL)
        body.append(decision_bar(options.recorded))
    script = "" if sheet else f"<script>{SCRIPT}</script>"
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{escape(look['title'])} preview</title><style>{CSS}</style></head>"
            f'<body class="{"sheet" if sheet else ""}" data-build="{escape(look.get("built", ""))}">'
            f'<main>{"".join(body)}</main>{script}</body></html>\n')
