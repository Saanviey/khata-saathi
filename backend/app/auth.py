"""Operator sign-in: a name and a PIN, then a cookie. (A prototype's front door, not a bank's.)"""

import hashlib
import hmac
import secrets
import time
from datetime import timedelta, timezone
from pathlib import Path

import yaml
from sqlmodel import Session

from app.models import SignIn, now

OPERATORS_FILE = Path(__file__).resolve().parent.parent / "config" / "operators.yaml"
COOKIE = "khata_session"
HOURS = 12
MAX_WRONG, LOCK_SECONDS = 5, 60
_wrong: dict[str, list[float]] = {}


class Locked(Exception):
    pass


def operators() -> dict[str, dict]:
    return yaml.safe_load(OPERATORS_FILE.read_text(encoding="utf-8"))


def hash_pin(pin: str, salt: str) -> str:
    return hashlib.scrypt(pin.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(db: Session, operator_id: str, pin: str) -> str | None:
    """A cookie value, or None if the name or PIN is wrong."""
    recent = [t for t in _wrong.get(operator_id, []) if time.monotonic() - t < LOCK_SECONDS]
    if len(recent) >= MAX_WRONG:
        raise Locked
    op = operators().get(operator_id)
    salt = op["salt"] if op else "00" * 16  # same work either way, so names can't be guessed by timing
    ok = hmac.compare_digest(hash_pin(pin, salt), op["pin_hash"] if op else "0" * 128)
    if not (op and ok):
        _wrong[operator_id] = recent + [time.monotonic()]
        return None
    _wrong.pop(operator_id, None)
    token = secrets.token_urlsafe(32)
    db.add(SignIn(token_hash=_token_hash(token), operator_id=operator_id, expires_at=now() + timedelta(hours=HOURS)))
    db.commit()
    return token


def operator_for(db: Session, token: str | None) -> str | None:
    row = db.get(SignIn, _token_hash(token)) if token else None
    if row is None or row.expires_at.replace(tzinfo=timezone.utc) < now() or row.operator_id not in operators():
        return None
    return row.operator_id


def sign_out(db: Session, token: str | None) -> None:
    if token and (row := db.get(SignIn, _token_hash(token))):
        db.delete(row)
        db.commit()
