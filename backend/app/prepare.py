"""Draft -> the family's yes -> filed. Consent is recorded by the operator until V5 gives each heir a link."""

import secrets
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

from sqlmodel import Session, select

from app import consent, photos
from app.cases import load_record
from app.drafting.render import fingerprint, render
from app.models import Approval, Case, Consent, Document, Draft, Mismatch, Person, Share, State
from app.papers import _papers
from app.state_machine import MoveRefused, _latest_draft, log, move

PAPER_NAMES = {"death_cert": "death certificate", "family_register": "family register extract",
               "aadhaar": "heirs' ID", "dues_receipt": "land revenue receipt"}


def application_content(db: Session, case: Case) -> dict:
    record = load_record(db, case)
    owner = record.owners[case.owner_index]
    people = {p.id: p for p in db.exec(select(Person).where(Person.case_id == case.id))}
    shares = [s for s in db.exec(select(Share).where(Share.case_id == case.id)) if s.share_numerator]
    have = [PAPER_NAMES[k] for k in PAPER_NAMES if _papers(db, case, k)]
    return {
        "village": record.village, "khata_no": record.khata_no, "holder": owner.name, "holder_father": owner.father_name,
        "holder_share": owner.share, "died_on": case.holder_died_on.isoformat() if case.holder_died_on else "",
        "plots": [p.model_dump(mode="json") for p in record.plots], "rule": f"rules {case.rule_version}",
        "heirs": [{"name": people[s.person_id].name_hi, "relation": people[s.person_id].relation,
                   "share": str(Fraction(s.share_numerator, s.share_denominator))} for s in sorted(shares, key=lambda s: s.person_id)],
        "attached": ["khatauni"] + have,
        "basis": _basis(db, case),
    }


def _basis(db: Session, case: Case) -> str:
    deed = db.exec(select(Document).where(Document.case_id == case.id, Document.type == "registered_settlement")).first()
    if deed:
        return f"Registered family settlement, deed {deed.data['deed_no']} (s.34)"
    return "Succession under s.33, default shares"


def make_draft(db: Session, case: Case, actor: str) -> Draft:
    if case.state != State.PREPARING or case.checks_run_at is None:
        raise MoveRefused(case.state, case.state, ["run the checks first, with nothing left open"])
    content = application_content(db, case)
    sha = fingerprint(content, "application")
    latest = _latest_draft(db, case, "application")
    if latest and latest.content_sha256 == sha:
        return latest  # nothing changed: same draft, consents stay valid
    pdf = render("application", content | {"fingerprint": sha}, Path(photos.folder()) / "tmp.pdf")
    name = f"draft-{sha}.enc"
    (photos.folder() / name).write_bytes(photos.seal(pdf))
    draft = Draft(case_id=case.id, kind="application", content_sha256=sha, pdf_path=name,
                  pdf_sha256=__import__("hashlib").sha256(pdf).hexdigest())
    db.add(draft)
    log(db, case, "draft_made", actor, {"fingerprint": sha})
    db.commit()
    return draft


def affidavit_pdf(db: Session, case: Case, mismatch_id: int) -> bytes:
    m = db.get(Mismatch, mismatch_id)
    if m is None or m.case_id != case.id or m.fix_type != "affidavit":
        raise ValueError("no affidavit for this")
    record = load_record(db, case)
    content = {"village": record.village, "khata_no": record.khata_no, "name_a": m.value_a, "name_b": m.value_b,
               "paper": {"death_cert": "death certificate", "aadhaar": "Aadhaar card"}.get(m.doc_b, m.doc_b)}
    return render("affidavit", content, Path(photos.folder()) / "tmp-affidavit.pdf")


def ask_family(db: Session, case: Case, actor: str) -> None:
    make_draft(db, case, actor)
    consent.send_links(db, case, "application", actor)
    db.commit()
    move(db, case, State.CONSENT_PENDING, actor)


def record_answer(db: Session, case: Case, person_key: str, answer: str, actor: str) -> None:
    """For an heir without a phone: the operator records their answer."""
    consent.record(db, case, person_key, answer, None, actor)


def approve(db: Session, case: Case, person_key: str, actor: str) -> None:
    if case.state != State.AWAITING_APPROVAL:
        raise MoveRefused(case.state, case.state, ["nothing is waiting for approval"])
    person = db.exec(select(Person).where(Person.case_id == case.id, Person.key == person_key)).first()
    share = db.get(Share, (case.id, person.id)) if person else None
    if share is None or not share.share_numerator:
        raise ValueError("approval must come from an heir with a share")
    draft = _latest_draft(db, case, "application")
    db.add(Approval(case_id=case.id, doc_sha256=draft.content_sha256, person_id=person.id, recorded_by=actor))
    log(db, case, "family_approved", actor, {"person": person_key})
    db.commit()


def file(db: Session, case: Case, channel: str, actor: str) -> str:
    """SIMULATED: there is no open connection to the tehsil's system."""
    if channel not in ("online", "tehsil"):
        raise ValueError("file online or at the tehsil")
    move(db, case, State.FILED, actor)
    case.filing_channel, case.filed_at = channel, datetime.now(timezone.utc)
    case.application_no = f"MUT/{datetime.now().year}/{case.id:05d}"
    db.add(case)
    log(db, case, "filed", actor, {"application_no": case.application_no, "channel": channel, "simulated": True})
    db.commit()
    return case.application_no
