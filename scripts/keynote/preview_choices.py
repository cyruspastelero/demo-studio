"""What the user can pick on the preview page (scripts/storyboard.py): the look template, the colour
tone and the vibe, each with "You decide" first, which hands the choice to the agent.

The page saves a pick as `choice-look`, `choice-colours` and `choice-vibe` in storyboard/comments.json,
next to the comments and the `decision` (approved | changes). apply_choices() writes the parts that
are plain data (template, background colours) into a demo.json dict; the vibe changes pacing, music
and voice, which the agent applies by hand from VIBES[...]["agent"]."""
from __future__ import annotations

import copy

AUTO = "auto"  # "You decide": the agent picks and says why
DECISIONS = ("approved", "changes")
CHOICE_KEYS = ("choice-look", "choice-colours", "choice-vibe")

# Colour tones: brand.background as demo.json takes it (base + five soft fields: top left, top right,
# bottom right, bottom left, centre), plus title colours where the tone needs them to stay readable.
TONES: dict[str, dict] = {
    "product": {"name": "From the product", "says": "The backdrop takes a soft tint of the product's own colour.",
                "brand": {}},
    "warm": {"name": "Warm", "says": "Cream and soft peach, like paper.",
             "brand": {"background": {"base": "#EEE7DD", "fields": ["#FBF8F3", "#EBDCC8F2", "#F3CDB4E6", "#E6D9CB", "#F6F0E7D9"]}}},
    "cool": {"name": "Cool", "says": "Pale blue greys, crisp and technical.",
             "brand": {"background": {"base": "#E1E6EC", "fields": ["#F8FAFC", "#C9D6E6F2", "#B9CFE8E6", "#D3DAE3", "#EEF2F6D9"]}}},
    "neutral": {"name": "Neutral", "says": "Plain light grey with no colour cast.",
                "brand": {"background": {"base": "#E6E6E6", "fields": ["#FAFAFA", "#D4D4D4F2", "#DCDCDCE6", "#D8D8D8", "#F2F2F2D9"]}}},
    "dark": {"name": "Dark", "says": "A near-black stage with light titles.",
             "brand": {"background": {"base": "#101114", "fields": ["#1B1D22", "#15171BF2", "#22252CE6", "#0C0D0F", "#17191DD9"]},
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
    """{look, colours, vibe} from a comments.json dict; a missing or empty pick is AUTO."""
    return {key.removeprefix("choice-"): str(saved.get(key) or AUTO) for key in CHOICE_KEYS}


def apply_choices(cfg: dict, choices: dict[str, str], looks: set[str]) -> tuple[dict, list[str]]:
    """A new demo.json dict with the picked look and colour tone written in, and one line per pick
    saying what was done or what is left to the agent. Unknown picks change nothing and say so."""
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
    return out, notes
