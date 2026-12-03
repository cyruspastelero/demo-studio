"""Comments on the storyboard (scripts/storyboard.py --serve): a small server on 127.0.0.1 that shows
<demo>/storyboard/ and saves what the user types on the page to storyboard/comments.json, so the agent
can read it without the user copying anything.

GET serves only index.html, storyboard.png, frames/*.png and looks/*.png, plus GET /comments (the
saved comments), GET /music/<bed>.mp3 (a free bed from motion/music/, to listen to) and GET /music/own
(the user's own music). POST /music takes one audio file (MP3, M4A or WAV, checked by its first bytes,
at most MAX_MUSIC) and saves it as storyboard/music/own.<ext>, replacing an earlier one.
POST /comments takes a JSON object {item key or "overall": text} and writes comments.json as
{key: text, ..., "updated": iso time}. The style picks travel in it as `choice-look`,
`choice-colours`, `choice-vibe` and `choice-music`. A `decision` of "approved" or "changes" (the two buttons on the
page) is written too and then stops the server, so the agent waiting on it carries on at once. It refuses a body over MAX_BODY, anything but an object of
short keys to strings, a request whose Host is not this server (another site cannot write through a
rebound name) and one that is not application/json (a cross-site form or plain-text POST)."""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
import socketserver
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .preview_choices import BEDS, MUSIC_LIBRARY

MAX_BODY = 256 * 1024
MAX_TEXT = 8000
MAX_KEYS = 300
KEY = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
FRAME = re.compile(r"^/(frames|looks)/[A-Za-z0-9._-]+\.png$")
DECISIONS = ("approved", "changes")
TYPES = {".html": "text/html; charset=utf-8", ".png": "image/png", ".json": "application/json",
         ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".wav": "audio/wav"}
MAX_MUSIC = 40 * 1024 * 1024
AUDIO_SUFFIXES = (".mp3", ".m4a", ".wav")
# Content-Types a browser gives audio files. Anything else is refused, so a cross-site form (which can
# only send form or text types) cannot write here; the format itself is read from the first bytes.
AUDIO_TYPES = {"audio/mpeg", "audio/mp3", "audio/mp4", "audio/x-m4a", "audio/m4a", "audio/aac",
               "audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"}


def audio_suffix(head: bytes) -> str | None:
    """.mp3, .m4a or .wav from a file's first bytes, or None when it is none of them."""
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        return ".mp3"
    if head[4:8] == b"ftyp":
        return ".m4a"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return ".wav"
    return None


def own_music(folder: Path) -> Path | None:
    """The user's own music saved from the page (folder/music/own.*), if there is one."""
    music = folder / "music"
    if music.is_symlink() or not music.is_dir():
        return None
    return next((f for f in sorted(music.glob("own.*"))
                 if f.suffix in AUDIO_SUFFIXES and f.is_file() and not f.is_symlink()), None)


def save_own_music(folder: Path, body: bytes, suffix: str) -> Path:
    """Writes folder/music/own<suffix> atomically and removes an earlier own.* in another format."""
    music = folder / "music"
    if music.is_symlink():
        raise OSError(0, "storyboard/music is a symlink")
    music.mkdir(exist_ok=True)
    temp, target = music / ".own.tmp", music / f"own{suffix}"
    temp.write_bytes(body)
    os.replace(temp, target)
    for old in music.glob("own.*"):
        if old != target:
            old.unlink()
    return target


class BadComments(ValueError):
    pass


def parse_comments(body: bytes) -> dict[str, str]:
    """The comments in a POST body, without empty ones. Raises BadComments on anything else."""
    if len(body) > MAX_BODY:
        raise BadComments(f"too large (over {MAX_BODY} bytes)")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BadComments(f"not JSON: {error}") from error
    if not isinstance(data, dict):
        raise BadComments("must be a JSON object")
    data.pop("updated", None)
    if len(data) > MAX_KEYS:
        raise BadComments(f"too many entries (over {MAX_KEYS})")
    out = {}
    for key, text in data.items():
        if not KEY.match(key):
            raise BadComments(f"bad key {key[:80]!r}")
        if not isinstance(text, str):
            raise BadComments(f"{key}: the comment must be text")
        if len(text) > MAX_TEXT:
            raise BadComments(f"{key}: the comment is over {MAX_TEXT} characters")
        if text.strip():
            out[key] = text
    if "decision" in out and out["decision"] not in DECISIONS:
        raise BadComments(f"decision must be one of {', '.join(DECISIONS)}")
    return out


def write_comments(folder: Path, comments: dict[str, str]) -> Path:
    """Writes folder/comments.json atomically, with the time it was saved."""
    target = folder / "comments.json"
    temp = folder / ".comments.json.tmp"
    stamped = {**comments, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    temp.write_text(json.dumps(stamped, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temp, target)
    return target


def handler_for(folder: Path):
    folder = Path(folder).resolve()

    class Handler(BaseHTTPRequestHandler):
        server_version = "storyboard"

        def log_message(self, *args) -> None:  # quiet: the agent reads stdout for OUTPUT lines
            pass

        def send(self, status: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def error(self, status: int, message: str) -> None:
            self.send(status, json.dumps({"error": message}).encode())

        def own_host(self) -> bool:
            port = self.server.server_address[1]
            return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def do_GET(self) -> None:  # noqa: N802
            if not self.own_host():
                return self.error(403, "wrong host")
            path = self.path.split("?", 1)[0]
            if path == "/comments":
                saved = folder / "comments.json"
                return self.send(200, saved.read_bytes() if saved.is_file() else b"{}")
            if path.startswith("/music/"):
                return self.music(path.removeprefix("/music/"))
            name = {"/": "index.html", "/index.html": "index.html", "/storyboard.png": "storyboard.png"}.get(path)
            if name is None and FRAME.match(path):
                name = path.lstrip("/")
            file = folder / name if name else None
            if file is None or file.is_symlink() or not file.is_file():
                return self.error(404, "not found")
            self.send(200, file.read_bytes(), TYPES[file.suffix])

        def music(self, name: str) -> None:
            bed = next((b for b in BEDS if f"{b.id}.mp3" == name), None)
            file = MUSIC_LIBRARY / f"{bed.id}.mp3" if bed else own_music(folder) if name == "own" else None
            if file is None or not file.is_file():
                return self.error(404, "not found")
            self.send(200, file.read_bytes(), TYPES[file.suffix])

        def do_HEAD(self) -> None:  # noqa: N802
            self.do_GET()

        def body(self, limit: int) -> bytes | None:
            """The request body, or None after answering 400/413."""
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.error(400, "bad Content-Length")
                return None
            if length > limit:
                self.error(413, f"too large (over {limit} bytes)")
                return None
            return self.rfile.read(length)

        def post_music(self) -> None:
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() not in AUDIO_TYPES:
                return self.error(415, "send an MP3, M4A or WAV file")
            body = self.body(MAX_MUSIC)
            if body is None:
                return
            suffix = audio_suffix(body[:16])
            if suffix is None:
                return self.error(400, "not an MP3, M4A or WAV file")
            try:
                save_own_music(folder, body, suffix)
            except OSError as error:
                return self.error(500, f"could not save the music: {error.strerror}")
            self.send(200, json.dumps({"file": "music/own", "format": suffix[1:]}).encode())

        def do_POST(self) -> None:  # noqa: N802
            if not self.own_host():
                return self.error(403, "wrong host")
            if self.path == "/music":
                return self.post_music()
            if self.path != "/comments":
                return self.error(404, "not found")
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                return self.error(415, "send application/json")
            raw = self.body(MAX_BODY)
            if raw is None:
                return
            try:
                comments = parse_comments(raw)
            except BadComments as error:
                return self.error(400, str(error))
            try:
                write_comments(folder, comments)
            except OSError as error:
                return self.error(500, f"could not save comments.json: {error.strerror}")
            self.send(200, json.dumps({"saved": len(comments)}).encode())
            if "decision" in comments:  # the user pressed Approve or Send changes: stop waiting
                self.server.decision = comments["decision"]
                threading.Thread(target=self.server.shutdown, daemon=True).start()

    return Handler


class LocalServer(ThreadingHTTPServer):
    """ThreadingHTTPServer without the reverse DNS lookup: HTTPServer.server_bind calls
    socket.getfqdn(host), which can stall for many seconds on macOS before the url is printed."""

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name, self.server_port = host, port


def make_server(folder: Path, port: int = 0) -> ThreadingHTTPServer:
    """A server for folder on 127.0.0.1 only; port 0 picks a free one (server.server_address[1])."""
    server = LocalServer(("127.0.0.1", port), handler_for(folder))
    server.decision = None  # set by the page's Approve / Send changes buttons
    return server
