"""What the user can pick on the preview page (scripts/storyboard.py): the look template, the colour
tone, the vibe and the music bed, each with "You decide" first, which hands the choice to the agent.

The page saves a pick as `choice-look`, `choice-colours`, `choice-vibe` and `choice-music` in
storyboard/comments.json, next to the comments and the `decision` (approved | changes). apply_choices()
writes the parts that are plain data (template, background colours, voice.music) into a demo.json dict;
the vibe changes pacing and voice, which the agent applies by hand from VIBES[...]["agent"]. The music
file itself is copied by the caller from music_source()."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path

AUTO = "auto"  # "You decide": the agent picks and says why
DECISIONS = ("approved", "changes")
CHOICE_KEYS = ("choice-look", "choice-colours", "choice-vibe", "choice-music")
NO_MUSIC, OWN_MUSIC = "none", "own"
MUSIC_LIBRARY = Path(__file__).resolve().parents[2] / "motion" / "music"
MUSIC_BED = "music/bed"  # voice.music without the extension: the picked file is copied here


@dataclass(frozen=True)
class Bed:
    """A free instrumental bed that ships in motion/music/ (see its README for the licence)."""
    id: str
    name: str
    says: str


def library_beds(folder: Path = MUSIC_LIBRARY) -> tuple[Bed, ...]:
    """The narration beds (bed-*.mp3) listed in the library's notes.json, in that order."""
    try:
        notes = json.loads((folder / "notes.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ()
    return tuple(Bed(key, key.removeprefix("bed-").rsplit("-", 1)[0].replace("-", " ").capitalize(), str(says))
                 for key, says in notes.items() if key.startswith("bed-") and (folder / f"{key}.mp3").is_file())


BEDS = library_beds()

# Colour tones: brand.background as demo.json takes it, always flat (the base colour five times: no
# gradient or glow), plus title colours where the tone needs them to stay readable.
TONES: dict[str, dict] = {
    "product": {"name": "From the product", "says": "The look's own backdrop; highlights and captions take the product's own colour.",
                "brand": {}},
    "warm": {"name": "Warm", "says": "Flat warm cream, like paper.",
             "brand": {"background": {"base": "#EEE7DD", "fields": ["#EEE7DD", "#EEE7DD", "#EEE7DD", "#EEE7DD", "#EEE7DD"]}}},
    "cool": {"name": "Cool", "says": "Flat pale blue grey, crisp and technical.",
             "brand": {"background": {"base": "#E1E6EC", "fields": ["#E1E6EC", "#E1E6EC", "#E1E6EC", "#E1E6EC", "#E1E6EC"]}}},
    "neutral": {"name": "Neutral", "says": "Plain light grey with no colour cast.",
                "brand": {"background": {"base": "#E6E6E6", "fields": ["#E6E6E6", "#E6E6E6", "#E6E6E6", "#E6E6E6", "#E6E6E6"]}}},
    "dark": {"name": "Dark", "says": "A near-black stage with light titles.",
             "brand": {"background": {"base": "#101114", "fields": ["#101114", "#101114", "#101114", "#101114", "#101114"]},
                       "ink": "#F2F2F2", "secondary": "#A8ACB3"}},
}

# Vibes: `says` is shown to the user, `agent` is what the agent changes in the plan.
VIBES: dict[str, dict] = {
    "calm": {"name": "Calm", "says": "Unhurried: longer scenes, few zooms, soft music.",
             "agent": "scenes 6 to 8 s, at most one zoom per two scenes, a soft bed, a warm even voice"},
    "punchy": {"name": "Punchy", "says": "Fast: short scenes, quick cuts, upbeat music.",
               "agent": "scenes 3 to 5 s, cut dead time hard, one zoom per scene at most, an upbeat bed, a brisk voice"},
    "cinematic": {"name": "Cinematic", "says": "Dramatic: slow pushes, big titles, a deep score.",
                  "agent": "slow pushes held 3.5 s or more, a title card per section, a deep slow bed, a low measured voice"},
    "playful": {"name": "Playful", "says": "Friendly and bright, with a light, bouncy track.",
                "agent": "friendly wording in pills and titles, a light bouncy bed, a smiling voice"},
    "minimal": {"name": "Minimal", "says": "Straight to the point: no title cards, few words, little or no music.",
                "agent": "no hero or section cards, pills only where needed, no voiceover unless asked, quiet or no music"},
}

_TONE_FIELDS = ("background", "ink", "secondary")


def read_choices(saved: dict) -> dict[str, str]:
    """{look, colours, vibe, music} from a comments.json dict; a missing or empty pick is AUTO."""
    return {key.removeprefix("choice-"): str(saved.get(key) or AUTO) for key in CHOICE_KEYS}


def music_source(pick: str, own_music: Path | None) -> Path | None:
    """The file to copy to MUSIC_BED + its suffix for a music pick, or None (no file to copy)."""
    bed = next((b for b in BEDS if b.id == pick), None)
    if bed:
        return MUSIC_LIBRARY / f"{bed.id}.mp3"
    return own_music if pick == OWN_MUSIC else None


def apply_music(out: dict, pick: str, own_music: Path | None) -> str:
    """Writes the music pick into `out` (a copy) and says what was done."""
    if pick == AUTO:
        return "music: you decide (a free bed from motion/music/ that fits the vibe, or none)"
    if pick == NO_MUSIC:
        voice = {k: v for k, v in out.get("voice", {}).items() if k != "music"}
        out["voice"] = voice
        if not voice:
            del out["voice"]
        return "music: none, voice.music removed"
    source = music_source(pick, own_music)
    if source is None:
        what = "no file was added on the page" if pick == OWN_MUSIC else f"{pick!r} is not a bed here"
        return f"music: {what}; nothing changed"
    out["voice"] = {**out.get("voice", {}), "music": MUSIC_BED + source.suffix.lower()}
    name = next((b.name for b in BEDS if b.id == pick), "your own file")
    return f"music: {name} copied to {MUSIC_BED}{source.suffix.lower()} and set as voice.music"


def apply_choices(cfg: dict, choices: dict[str, str], looks: set[str],
                  own_music: Path | None = None) -> tuple[dict, list[str]]:
    """A new demo.json dict with the picked look, colour tone and music bed written in, and one line
    per pick saying what was done or what is left to the agent. Unknown picks change nothing and say
    so. `own_music` is the file the user added on the page (storyboard/music/own.*), if any."""
    out, notes = copy.deepcopy(cfg), []
    look, tone, vibe = (choices.get(k, AUTO) for k in ("look", "colours", "vibe"))
    if look == AUTO:
        notes.append("look: you decide (keep or change `template`, and say why)")
    elif look in looks:
        out["template"] = look
        notes.append(f"look: template set to {look}")
    else:
        notes.append(f"look: {look!r} is not a template here; nothing changed")
    if tone == AUTO:
        notes.append("colours: you decide")
    elif tone in TONES:
        brand = {k: v for k, v in out.get("brand", {}).items() if k not in _TONE_FIELDS}
        out["brand"] = {**brand, **copy.deepcopy(TONES[tone]["brand"])}
        notes.append(f"colours: {TONES[tone]['name']} written to brand")
    else:
        notes.append(f"colours: {tone!r} is not a tone; nothing changed")
    if vibe == AUTO:
        notes.append("vibe: you decide")
    elif vibe in VIBES:
        notes.append(f"vibe: {VIBES[vibe]['name']}, for you to apply: {VIBES[vibe]['agent']}")
    else:
        notes.append(f"vibe: {vibe!r} is not a vibe; nothing changed")
    notes.append(apply_music(out, choices.get("music", AUTO), own_music))
    return out, notes
