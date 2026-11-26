"""Value + hand off (pitch, page 7): save the valuation, check the bank's list, make one PDF, send it (SIMULATED)."""

import hashlib
import json
from datetime import date, datetime, timezone
from fractions import Fraction
from pathlib import Path

import yaml
from sqlmodel import Session, select

from app import photos
from app.cases import estimate_value, load_record
from app.drafting.render import fingerprint, render
from app.models import Case, Consent, Document, Draft, Event, Mismatch, Person, Share, State, ValuationRow
from app.schemas import LandIn
from app.state_machine import MoveRefused, _latest_draft, log, move

CHECKLIST = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "bank_checklist.yaml").read_text())
DISCLAIMER = "Supports the lender's valuer; not a valuation certificate. The bank's own valuer and lawyer decide."


def value(db: Session, case: Case, actor: str) -> ValuationRow:
    if case.state != State.MUTATED:
        raise MoveRefused(case.state, case.state, ["the land is valued after the mutation is complete"])
    v = estimate_value(db, load_record(db, case), case.owner_index, LandIn.model_validate(case.land_json),
                       case.value_as_of or date.today(), mutation_complete=True)
    row = ValuationRow(case_id=case.id, low=v.low, high=v.high, confidence_label=v.label, confidence_points=v.points,
                       reasons_json=v.reasons + v.notes)
    db.add(row)
    log(db, case, "land_valued", actor, {"low": v.low, "high": v.high, "confidence": v.label, "sales": v.n})
    db.commit()
    move(db, case, State.VALUED, actor)
    return row


def checklist(db: Session, case: Case) -> list[dict]:
    heirs = [s for s in db.exec(select(Share).where(Share.case_id == case.id)) if s.share_numerator]
    filed = _latest_draft(db, case, "application")
    agreed = {c.person_id for c in db.exec(select(Consent).where(Consent.case_id == case.id, Consent.status == "approved"))
              if filed and c.doc_sha256 == filed.content_sha256}
    cards = {d.data["person_key"] for d in db.exec(select(Document).where(
        Document.case_id == case.id, Document.type == "aadhaar", Document.superseded == False))}  # noqa: E712
    names = {s.person_id: db.get(Person, s.person_id) for s in heirs}
    open_ = db.exec(select(Mismatch).where(Mismatch.case_id == case.id, Mismatch.status == "open", Mismatch.blocking)).all()
    objections = db.exec(select(Consent).where(Consent.case_id == case.id, Consent.status == "objected",
                                               Consent.resolved == False)).all()  # noqa: E712
    missing = {
        "new_record": [] if case.new_record_verified else ["the new khatauni hasn't been checked"],
        "consents": [names[p].name_hi for p in names if p not in agreed],
        "ids": [names[p].name_hi for p in names if names[p].key not in cards],
        "valuation": [] if db.exec(select(ValuationRow).where(ValuationRow.case_id == case.id)).first() else ["not valued yet"],
        "no_disputes": [f"{len(open_)} open mistake(s)"] * bool(open_) + [f"{len(objections)} objection(s)"] * bool(objections),
    }
    return [{"item": i["text"], "ok": not missing[i["id"]], "missing": missing[i["id"]]} for i in CHECKLIST["items"]]


def _sha(data) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def dossier_content(db: Session, case: Case) -> dict:
    record = load_record(db, case)
    shares = [s for s in db.exec(select(Share).where(Share.case_id == case.id)) if s.share_numerator]
    owners = [{"name": db.get(Person, s.person_id).name_hi, "share": str(Fraction(s.share_numerator, s.share_denominator)),
               "flag": "may pass on marriage/remarriage (s.109)" if "may_end_s109" in s.flags else ""} for s in shares]
    v = db.exec(select(ValuationRow).where(ValuationRow.case_id == case.id).order_by(ValuationRow.id.desc())).first()
    papers = []
    for d in db.exec(select(Document).where(Document.case_id == case.id, Document.superseded == False)):  # noqa: E712
        papers.append({"what": d.type.replace("_", " "), "sha": (d.sha256 or _sha(d.data or {}))[:16]})
    for d in db.exec(select(Draft).where(Draft.case_id == case.id, Draft.kind != "dossier")):
        papers.append({"what": f"{d.kind} (draft)", "sha": d.content_sha256[:16]})
    events = list(db.exec(select(Event).where(Event.case_id == case.id).order_by(Event.id)))
    minutes = (events[-1].at - events[0].at).total_seconds() / 60 if events else 0
    return {
        "case_id": case.id, "title": case.title, "application_no": case.application_no,
        "village": record.village, "khata_no": record.khata_no,
        "plots": [p.model_dump(mode="json") for p in record.plots], "total": str(record.total_area_ha or ""),
        "holder": case.holder_name_hi, "owners": owners, "papers": papers,
        "valuation": {"low": v.low, "high": v.high, "label": v.confidence_label, "points": v.confidence_points,
                      "reasons": v.reasons_json} if v else None,
        "checklist": checklist(db, case),
        "timeline": [{"at": e.at.date().isoformat(), "what": e.type.replace("_", " "), "who": e.actor} for e in events],
        "operator_actions": sum(e.actor.startswith("operator:") for e in events), "minutes": round(minutes),
        "disclaimer": DISCLAIMER,
    }


def make_dossier(db: Session, case: Case, actor: str) -> None:
    if case.state != State.VALUED:
        raise MoveRefused(case.state, case.state, ["value the land first"])
    failing = [c["item"] for c in checklist(db, case) if not c["ok"]]
    if failing:
        raise MoveRefused(case.state, State.DOSSIER_READY, [f"bank list not met: {x}" for x in failing])
    content = dossier_content(db, case)
    sha = fingerprint(content, "dossier")
    pdf = render("dossier", content, photos.folder() / "tmp-dossier.pdf")
    name = f"dossier-{sha}.enc"
    (photos.folder() / name).write_bytes(photos.seal(pdf))
    db.add(Draft(case_id=case.id, kind="dossier", content_sha256=sha, pdf_path=name, pdf_sha256=hashlib.sha256(pdf).hexdigest()))
    log(db, case, "dossier_made", actor, {"fingerprint": sha})
    db.commit()
    move(db, case, State.DOSSIER_READY, actor)


def send_to_bank(db: Session, case: Case, actor: str) -> str:
    """SIMULATED: no bank is connected. A real one would get the PDF and send back a reference."""
    if case.state != State.DOSSIER_READY:
        raise MoveRefused(case.state, case.state, ["make the bank file first"])
    if not case.bank_reference:
        case.bank_reference = f"BANK/RCVD/{datetime.now(timezone.utc):%Y%m%d}/{case.id:04d}"
        db.add(case)
        log(db, case, "sent_to_bank", actor, {"reference": case.bank_reference, "simulated": True})
        db.commit()
    return case.bank_reference
