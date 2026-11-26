"""Hindi text -> sound, kept so it plays again without internet.

The Mac's own Hindi voice is used first: it works offline and nothing leaves the computer.
gTTS (needs internet, sends the text to Google) is used only if KHATA_ALLOW_GTTS=1.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import InvalidToken

from app import photos

VOICE = "Lekha"


class NoVoice(Exception):
    pass


def _folder() -> Path:
    path = Path(os.environ.get("KHATA_AUDIO", Path(__file__).resolve().parent.parent / "audio"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _mac(text: str, out: Path) -> bool:
    if sys.platform != "darwin" or not shutil.which("say"):
        return False
    with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8") as f:  # never on the command line
        f.write(text)
        f.flush()
        done = subprocess.run(
            ["say", "-v", VOICE, "-r", "150", "-f", f.name, "-o", str(out), "--file-format=m4af", "--data-format=aac"],
            capture_output=True, timeout=120,
        )
    return done.returncode == 0 and out.is_file() and out.stat().st_size > 1000


def _google(text: str, out: Path) -> bool:
    if os.environ.get("KHATA_ALLOW_GTTS") != "1":
        return False
    try:
        from gtts import gTTS
        gTTS(text, lang="hi").save(str(out))
    except Exception:
        return False
    return out.is_file()


def speak(text: str) -> tuple[bytes, str]:
    """The sound and its type. Kept encrypted, because it reads out a family's record."""
    stem = _folder() / hashlib.sha256(text.encode()).hexdigest()
    for suffix, media in ((".m4a", "audio/mp4"), (".mp3", "audio/mpeg")):
        kept = stem.with_suffix(suffix + ".enc")
        if kept.is_file():
            try:
                return photos.unseal(kept.read_bytes()), media
            except InvalidToken:
                kept.unlink()  # damaged, or made with another key: make it again
    for make, suffix, media in ((_mac, ".m4a", "audio/mp4"), (_google, ".mp3", "audio/mpeg")):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / f"voice{suffix}"
            if make(text, out):
                sound = out.read_bytes()
                stem.with_suffix(suffix + ".enc").write_bytes(photos.seal(sound))
                return sound, media
    raise NoVoice("no Hindi voice on this computer")
