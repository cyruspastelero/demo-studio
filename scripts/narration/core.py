"""Shared pieces of narrate.py: constants, the error type and the small frozen records."""
from __future__ import annotations

import importlib.util
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path


def _load_demolib():
    spec = importlib.util.spec_from_file_location("demolib", Path(__file__).resolve().parent.parent / "demolib.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


lib = sys.modules.get("demolib") or _load_demolib()
SCRIPTS = Path(__file__).resolve().parent.parent
FPS = 30
DEFAULT_RATE = 165          # words per minute, for say and for estimates
DEFAULT_LEAD_IN = 0.3       # seconds into an item before its line starts
DEFAULT_CARD = 2.4          # build-keynote's default card length
MUSIC_FADE = 1.5
TARGET_LUFS = -14          # quality bar A2: -14 LUFS +-1
TARGET_TP = -2.0           # A3 asks <= -1.0 dBTP after AAC; aim lower for encoder overshoot
MUSIC_GAP_DB = 13.0        # A6: bed sits 12 to 14 dB under the narration between lines
OUTRO_FADE = 4.0           # A6: the bed fades over 4 s and is gone for the silent tail
SILENT_TAIL = 3.0          # X3: the last 3 s of an outro are silent
TRUE_PEAK_BAR = -1.0       # A3, measured after AAC
TP_HEADROOM = 1.0          # TARGET_TP sits this far under the bar


# Ranges for a look's audio targets: the same as look.audio in schemas/template.schema.json.
AUDIO_RANGES = {"lufs": (-30.0, -8.0), "true_peak": (-6.0, 0.0), "music_gap_db": (0.0, 30.0),
                "outro_silence": (0.0, 10.0)}


def use_audio(audio: dict | None) -> None:
    """A look template's audio targets (lufs, true_peak, music_gap_db, outro_silence), read from the
    build's plan.json `look.audio`. narrate.py calls it once before mixing; None keeps the bar.
    plan.json may come from someone else's demo folder and these numbers go into the ffmpeg filter
    graph, so each one must be a real number in its schema range (lib.SidecarError otherwise)."""
    global TARGET_LUFS, TARGET_TP, TRUE_PEAK_BAR, MUSIC_GAP_DB, SILENT_TAIL
    if not audio:
        return
    if not isinstance(audio, dict):
        raise lib.SidecarError("look.audio: expected an object")
    unknown = sorted(set(audio) - set(AUDIO_RANGES))
    if unknown:
        raise lib.SidecarError(f"look.audio: unknown field(s) {', '.join(map(repr, unknown))}")
    values = {key: lib.finite_number(audio[key], f"look.audio.{key}", *AUDIO_RANGES[key])
              for key in AUDIO_RANGES if key in audio}
    TARGET_LUFS = values.get("lufs", TARGET_LUFS)
    TRUE_PEAK_BAR = values.get("true_peak", TRUE_PEAK_BAR)
    TARGET_TP = TRUE_PEAK_BAR - TP_HEADROOM
    MUSIC_GAP_DB = values.get("music_gap_db", MUSIC_GAP_DB)
    SILENT_TAIL = values.get("outro_silence", SILENT_TAIL)


SAMPLE_RATE = 48000
CONTEXT_CHARS = 600   # previous_text / next_text sent to ElevenLabs, each at most this long
KEY_ENV = "ELEVENLABS_API_KEY"
KEYCHAIN_ENV = "ELEVENLABS_KEYCHAIN_SERVICE"
KEYCHAIN_EXAMPLE = "elevenlabs-api"
KEYCHAIN_TIMEOUT = 60       # seconds; macOS may ask the user to allow access the first time
SERVICE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,127}")
ELEVENLABS_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128"
# "Rachel", one of the stock premade voices every ElevenLabs account can use.
# Pick your own in the ElevenLabs voice library and set voice.elevenlabs.voice_id.
DEFAULT_ELEVENLABS_VOICE = "21m00Tcm4TlvDq8ikWAM"
DEFAULT_ELEVENLABS_MODEL = "eleven_multilingual_v2"
HTTP_TIMEOUT = 120
PROVIDERS = ("say", "elevenlabs", "files")
FILE_EXTENSIONS = (".wav", ".mp3", ".m4a")
ESTIMATE = "estimate"       # dry-run only: word-count estimates, nothing rendered
KEY_FIX = f"export {KEY_ENV}=your-key-here   (in your shell only; never save the key in a file here)"
KEYCHAIN_FIXES = (
    f"Or keep it in the macOS Keychain (it asks for the key, so it stays out of shell history):",
    f'  security add-generic-password -a "$USER" -s {KEYCHAIN_EXAMPLE} -w',
    f"  export {KEYCHAIN_ENV}={KEYCHAIN_EXAMPLE}",
)
REBUILD = "{keynote}"
VOICE_DIR = "voiceover"
MUSIC_DIR = "music"
MUSIC_TARGET = "music/bed.m4a"
EXPORT_EXT = ".mp3"


class NarrateError(Exception):
    """An operational failure. `fixes` are next steps shown to the user, one per line; they may use
    {cmd} (this script with the same config), {keynote} (the build-keynote command) and {config}."""

    def __init__(self, message: str, fixes: tuple[str, ...] = ()):
        super().__init__(message)
        self.fixes = fixes


@dataclass(frozen=True)
class Voice:
    provider: str | None
    rate_wpm: float
    say_voice: str
    lead_in: float
    music: str
    music_volume: float | None   # None: set from the narration's loudness (music_gap_db under it)
    music_fade_in: float
    music_fade_out: float
    voice_id: str
    model_id: str
    stability: float
    similarity_boost: float
    keychain_service: str
    music_gap_db: float = MUSIC_GAP_DB
    style: float | None = None              # ElevenLabs extras: sent only when set, so caches stay valid
    speed: float | None = None
    use_speaker_boost: bool | None = None
    context: bool = True                    # send previous_text / next_text with each line
    music_dips: tuple[tuple[float, float], ...] = ()
    fade_out_set: bool = False

    @classmethod
    def from_config(cls, raw: dict) -> "Voice":
        eleven = raw.get("elevenlabs", {})
        return cls(provider=raw.get("provider"), rate_wpm=raw.get("rate_wpm", DEFAULT_RATE),
                   say_voice=raw.get("say_voice", ""), lead_in=raw.get("lead_in", DEFAULT_LEAD_IN),
                   music=raw.get("music", ""), music_volume=raw.get("music_volume"),
                   music_fade_in=raw.get("music_fade_in", 0.0),
                   music_fade_out=raw.get("music_fade_out", MUSIC_FADE),
                   voice_id=eleven.get("voice_id", DEFAULT_ELEVENLABS_VOICE),
                   model_id=eleven.get("model_id", DEFAULT_ELEVENLABS_MODEL),
                   stability=eleven.get("stability", 0.5),
                   similarity_boost=eleven.get("similarity_boost", 0.75),
                   keychain_service=eleven.get("keychain_service", ""),
                   style=eleven.get("style"), speed=eleven.get("speed"),
                   use_speaker_boost=eleven.get("use_speaker_boost"), context=eleven.get("context", True),
                   music_gap_db=raw.get("music_gap_db", MUSIC_GAP_DB),
                   music_dips=tuple((float(d["at"]), float(d.get("dur", 1.5))) for d in raw.get("music_dips", [])),
                   fade_out_set="music_fade_out" in raw)


@dataclass(frozen=True)
class ItemTiming:
    key: str
    start: float
    duration: float


@dataclass(frozen=True)
class Line:
    number: int     # 1-based among voiced items; also names voiceover/<NN>.wav
    key: str        # item key: scene id or card-<name>
    text: str
    start: float    # seconds into the cut
    budget: float   # seconds until the next voiced item starts (or the end)
    before: str = ""  # ElevenLabs context: the lines before and after this one (voice.elevenlabs.context)
    after: str = ""


@dataclass(frozen=True)
class Spoken:
    line: Line
    seconds: float
    measured: bool
    audio: Path | None

    @property
    def fits(self) -> bool:
        return self.seconds <= self.line.budget

@dataclass(frozen=True)
class Context:
    provider: str
    voice: Voice
    cache_dir: Path
    files_dir: Path
    dry_run: bool
    api_key: str = field(default="", repr=False)

