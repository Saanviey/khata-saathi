"""Each heir's own link: a one-time code, then only their own share and the draft, then their answer.

OTP is SIMULATED: no SMS is sent, the code is shown on the page. A real SMS service would replace send_code().
"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import yaml
from sqlmodel import Session, select

from app.models import Case, Consent, Draft, Person, Share, State
from app.state_machine import MoveRefused, _latest_draft, log, move

KIND_FOR = {State.CONSENT_PENDING: "application", State.SETTLEMENT_CONSENT: "settlement"}
NEXT = {"application": State.AWAITING_APPROVAL, "settlement": State.REGISTRATION}
MAX_WRONG = 5
LEGAL_AID = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "settlement.yaml").read_text())["legal_aid"]


class LinkProblem(Exception):
    """Shown to the heir. Never says anything about the case."""


def _h(x: str) -> str:
    return hashlib.sha256(x.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def send_links(db: Session, case: Case, kind: str, actor: str) -> None:
    """One private link per heir with a share, and per heir left out by the rule (to be told)."""
    draft = _latest_draft(db, case, kind)
    for s in db.exec(select(Share).where(Share.case_id == case.id)):
        if s.share_numerator or s.must_inform:
            person = db.get(Person, s.person_id)
            db.add(Consent(case_id=case.id, person_id=s.person_id, draft_kind=kind,
                           doc_sha256=draft.content_sha256, token=secrets.token_urlsafe(32)))
            log(db, case, "link_sent", actor, {"person": person.key, "by": "WhatsApp", "simulated": True})


def _link(db: Session, token: str) -> tuple[Consent, Case]:
    c = db.exec(select(Consent).where(Consent.token == token)).first()
    if c is None:
        raise LinkProblem("This link is not valid.")
    case = db.get(Case, c.case_id)
    draft = _latest_draft(db, case, c.draft_kind)
    if draft is None or draft.content_sha256 != c.doc_sha256:
        raise LinkProblem("This link is for an older draft. Please ask for the new link.")
    return c, case


def send_code(db: Session, token: str) -> str:
    """SIMULATED: returns the code so the page can show it. A real version sends an SMS and returns nothing."""
    c, _ = _link(db, token)
    if c.otp_wrong >= MAX_WRONG:
        raise LinkProblem("Too many wrong codes. Please ask the operator for a new link.")
    code = f"{secrets.randbelow(10**6):06d}"
    c.otp_hash, c.otp_expires_at = _h(f"{c.id}:{code}"), _now() + timedelta(minutes=10)
    db.add(c)
    db.commit()
    return code


def verify(db: Session, token: str, code: str) -> str:
    c, case = _link(db, token)
    if c.otp_wrong >= MAX_WRONG:
        raise LinkProblem("Too many wrong codes. Please ask the operator for a new link.")
    if not c.otp_hash or _aware(c.otp_expires_at) < _now():
        raise LinkProblem("The code has expired. Ask for a new one.")
    if not hmac.compare_digest(c.otp_hash, _h(f"{c.id}:{code.strip()}")):
        c.otp_wrong += 1
        db.add(c)
        db.commit()
        raise LinkProblem("Wrong code.")
    session = secrets.token_urlsafe(32)
    c.session_hash, c.otp_hash, c.otp_verified_at = _h(session), None, _now()
    db.add(c)
    log(db, case, "heir_verified", f"heir:{db.get(Person, c.person_id).key}", {"otp": "simulated"})
    db.commit()
    return session


def _session(db: Session, token: str, session: str | None) -> tuple[Consent, Case]:
    c, case = _link(db, token)
    if not session or not c.session_hash or not hmac.compare_digest(c.session_hash, _h(session)):
        raise LinkProblem("Please enter the code first.")
    return c, case


def heir_view(db: Session, token: str, session: str | None) -> dict:
    """Only this person's own facts. Nobody else's name, share or answer."""
    c, case = _session(db, token, session)
    person, share = db.get(Person, c.person_id), db.get(Share, (case.id, c.person_id))
    s = Fraction(share.share_numerator, share.share_denominator)
    return {
        "name": person.name_hi, "kind": c.draft_kind, "has_share": s > 0, "share": str(s),
        "share_words": f"{s.numerator} part out of {s.denominator}" if s else "",
        "reason": share.reason, "section": share.section, "status": c.status,
        "flags": share.flags, "legal_aid": LEGAL_AID,
        "contested": "This rule is under amendment and challenged in court. You can object, and free legal aid is available.",
        "can_answer": case.state in KIND_FOR and KIND_FOR[case.state] == c.draft_kind,
    }


def heir_draft(db: Session, token: str, session: str | None) -> Draft:
    c, case = _session(db, token, session)
    return _latest_draft(db, case, c.draft_kind)


def answer(db: Session, token: str, session: str | None, choice: str, reason: str | None) -> None:
    c, case = _session(db, token, session)
    record(db, case, db.get(Person, c.person_id).key, choice, reason, f"heir:{db.get(Person, c.person_id).key}", c)


def record(db: Session, case: Case, person_key: str, choice: str, reason: str | None, actor: str,
           link: Consent | None = None) -> None:
    """One answer, from the heir's link or recorded by the operator for someone without a phone."""
    kind = KIND_FOR.get(case.state)
    if kind is None:
        raise MoveRefused(case.state, case.state, ["the family is not being asked now"])
    person = db.exec(select(Person).where(Person.case_id == case.id, Person.key == person_key)).first()
    share = db.get(Share, (case.id, person.id)) if person else None
    if share is None:
        raise ValueError("no such heir")
    allowed = {"approved", "objected"} if share.share_numerator else {"informed", "objected"}
    if choice not in allowed:
        raise ValueError(f"the answer can be: {', '.join(sorted(allowed))}")
    draft = _latest_draft(db, case, kind)
    rows = db.exec(select(Consent).where(Consent.case_id == case.id, Consent.person_id == person.id,
                                         Consent.draft_kind == kind, Consent.doc_sha256 == draft.content_sha256)
                   .order_by(Consent.id.desc())).all()
    row = link or (rows[0] if rows else None)
    if row is None:
        row = Consent(case_id=case.id, person_id=person.id, draft_kind=kind, doc_sha256=draft.content_sha256,
                      token=secrets.token_urlsafe(32))
    if row.status != "pending" and choice != "objected":
        raise ValueError("already answered")  # an objection can still come later, nothing else changes
    if row.status != "pending":
        row = Consent(case_id=case.id, person_id=person.id, draft_kind=kind, doc_sha256=draft.content_sha256,
                      token=secrets.token_urlsafe(32))
    row.status, row.reason, row.answered_at = choice, (reason or None), _now()
    db.add(row)
    log(db, case, "heir_answered", actor, {"person": person_key, "answer": choice, "draft": kind,
                                           "from": "own link" if actor.startswith("heir:") else "operator, on their behalf"})
    db.commit()
    if choice == "objected":
        move(db, case, State.REFERRED_MEDIATION, actor)
        return
    try:
        move(db, case, NEXT[kind], "system:consent")
    except MoveRefused:
        pass  # others still to answer
