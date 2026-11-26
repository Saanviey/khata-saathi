"""Photos are checked, stripped of hidden data (like GPS), and kept encrypted."""

import hashlib
import io
import os
import threading
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from PIL import Image, ImageFile, ImageOps, UnidentifiedImageError

BACKEND = Path(__file__).resolve().parent.parent
MAX_BYTES = 12_000_000
MAX_PIXELS = 40_000_000
MIN_SIDE = 300


class BadPhoto(ValueError):
    pass


def folder() -> Path:
    path = Path(os.environ.get("KHATA_UPLOADS", BACKEND / "uploads"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def _key() -> bytes:
    """From KHATA_KEY, or a key file only this user can read. Losing the key means losing the photos."""
    if key := os.environ.get("KHATA_KEY"):
        return key.encode()
    path = folder() / ".key"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_bytes()
    with os.fdopen(fd, "wb") as f:
        key = Fernet.generate_key()
        f.write(key)
    return key


_switch = threading.Lock()


def _load_whole(img: Image.Image) -> None:
    """WeasyPrint tells Pillow, for the whole program, to accept cut-off images. Not for land records."""
    with _switch:
        before, ImageFile.LOAD_TRUNCATED_IMAGES = ImageFile.LOAD_TRUNCATED_IMAGES, False
        try:
            img.load()
        finally:
            ImageFile.LOAD_TRUNCATED_IMAGES = before


def clean(data: bytes) -> Image.Image:
    if len(data) > MAX_BYTES:
        raise BadPhoto("the photo is too big (12 MB at most)")
    try:
        img = Image.open(io.BytesIO(data), formats=["JPEG", "PNG", "WEBP"])
        if img.width * img.height > MAX_PIXELS:
            raise BadPhoto("the photo has too many pixels")
        _load_whole(img)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError) as e:
        if isinstance(e, BadPhoto):
            raise
        raise BadPhoto("this file is not a photo we can open (use JPG, PNG or WebP)")
    if min(img.size) < MIN_SIDE:
        raise BadPhoto("the photo is too small to read")
    upright = ImageOps.exif_transpose(img).convert("RGB")
    return Image.frombytes("RGB", upright.size, upright.tobytes())  # pixels only, nothing hidden


def store(img: Image.Image) -> tuple[str, str]:
    """Returns the file name and the sha256 of the picture before encryption."""
    buffer = io.BytesIO()
    img.save(buffer, "PNG")
    data = buffer.getvalue()
    sha = hashlib.sha256(data).hexdigest()
    name = f"{sha}.enc"
    (folder() / name).write_bytes(seal(data))
    return name, sha


def seal(data: bytes) -> bytes:
    return Fernet(_key()).encrypt(data)


def unseal(data: bytes) -> bytes:
    return Fernet(_key()).decrypt(data)


def load_bytes(name: str, sha: str) -> bytes:
    try:
        data = unseal((folder() / name).read_bytes())
    except (FileNotFoundError, InvalidToken):
        raise BadPhoto("the stored photo can't be opened")
    if hashlib.sha256(data).hexdigest() != sha:
        raise BadPhoto("the stored photo has been changed")
    return data


def load(name: str, sha: str) -> Image.Image:
    return Image.open(io.BytesIO(load_bytes(name, sha))).convert("RGB")
