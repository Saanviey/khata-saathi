"""Tier 2: options and costs -> settlement draft -> every heir agrees -> registration -> joins Tier 1 (pitch, page 6).
Tier 3 and 4: a neutral summary of facts for mediation, or an organised file for a lawyer."""

from fractions import Fraction
from pathlib import Path

import yaml
from sqlmodel import Session, select

from app import consent, photos
from app.cases import load_record
from app.drafting.render import fingerprint, render
from app.models import Case, Consent, Document, Draft, Event, Person, Share, State, TriageAnswer
from app.state_machine import MoveRefused, _latest_draft, log, move
from app.triage import ALL_QUESTIONS

COSTS = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "settlement.yaml").read_text())
OPTIONS = {
    "default": "Keep the default shares, written down and registered as a family settlement",
    "plots": "Each heir takes whole plots (as the family already farms them)",
}


def _heirs(db: Session, case: Case) -> list[tuple[Person, Fraction]]:
    shares = db.exec(select(Share).where(Share.case_id == case.id))
    return [(db.get(Person, s.person_id), Fraction(s.share_numerator, s.share_denominator)) for s in shares if s.share_numerator]


def choose(db: Session, case: Case, option: str, plan: dict[str, str] | None, actor: str) -> None:
    if case.state != State.SETTLEMENT_OPTIONS:
        raise MoveRefused(case.state, case.state, ["options are chosen at the start of a settlement"])
    if option not in OPTIONS:
        raise ValueError("choose one of the options")
    if option == "plots":
        plots = {p.khasra_no for p in load_record(db, case).plots}
        heirs = {p.key for p, _ in _heirs(db, case)}
        if not plan or set(plan) != plots or not set(plan.values()) <= heirs:
            raise ValueError("give every plot to one heir with a share")
    case.settlement_option, case.settlement_plan = option, plan if option == "plots" else None
    db.add(case)
    log(db, case, "settlement_option_chosen", actor, {"option": option, "plan": plan})
    db.commit()
    move(db, case, State.SETTLEMENT_DRAFT, actor)


def settlement_content(db: Session, case: Case) -> dict:
    record = load_record(db, case)
    names = {p.key: p.name_hi for p, _ in _heirs(db, case)}
    if case.settlement_option == "plots":
        rows = [{"who": names[case.settlement_plan[p.khasra_no]], "what": f"plot {p.khasra_no}, {p.area_ha} ha"} for p in record.plots]
    else:
        rows = [{"who": p.name_hi, "what": f"{s} share of every plot"} for p, s in _heirs(db, case)]
    return {"village": record.village, "khata_no": record.khata_no, "holder": record.owners[case.owner_index].name,
            "option": OPTIONS[case.settlement_option], "rows": rows,
            "stamp_duty": COSTS["stamp_duty_rupees"], "registration_fee": COSTS["registration_fee_rupees"]}


def draft_and_ask(db: Session, case: Case, actor: str) -> None:
    if case.state != State.SETTLEMENT_DRAFT:
        raise MoveRefused(case.state, case.state, ["choose an option first"])
    content = settlement_content(db, case)
    sha = fingerprint(content, "settlement")
    pdf = render("settlement", content, photos.folder() / "tmp-settlement.pdf")
    name = f"settlement-{sha}.enc"
    (photos.folder() / name).write_bytes(photos.seal(pdf))
    db.add(Draft(case_id=case.id, kind="settlement", content_sha256=sha, pdf_path=name))
    log(db, case, "draft_made", actor, {"kind": "settlement", "fingerprint": sha})
    db.commit()
    consent.send_links(db, case, "settlement", actor)
    db.commit()
    move(db, case, State.SETTLEMENT_CONSENT, actor)


def record_registration(db: Session, case: Case, deed_no: str, actor: str) -> None:
    """SIMULATED: the operator writes down the deed number from the sub-registrar."""
    if case.state != State.REGISTRATION or not deed_no.strip():
        raise MoveRefused(case.state, case.state, ["write the registration number"])
    draft = _latest_draft(db, case, "settlement")
    db.add(Document(case_id=case.id, type="registered_settlement", source="typed", draft_sha256=draft.content_sha256,
                    data={"deed_no": deed_no.strip()}))
    log(db, case, "settlement_registered", actor, {"deed_no": deed_no.strip(), "simulated": True})
    db.commit()
    move(db, case, State.PREPARING, actor)


def referral_pdf(db: Session, case: Case) -> bytes:
    """Neutral facts only: no opinion on who is right."""
    if case.state not in (State.REFERRED_MEDIATION, State.REFERRED_LAWYER):
        raise MoveRefused(case.state, case.state, ["only for cases sent to mediation or a lawyer"])
    record = load_record(db, case)
    people = list(db.exec(select(Person).where(Person.case_id == case.id)))
    shares = {s.person_id: s for s in db.exec(select(Share).where(Share.case_id == case.id))}
    answers = {a.question_key: a.answer for a in db.exec(select(TriageAnswer).where(TriageAnswer.case_id == case.id))}
    objections = [(db.get(Person, c.person_id).name_hi, c.reason or "no reason given")
                  for c in db.exec(select(Consent).where(Consent.case_id == case.id, Consent.status == "objected"))]
    content = {
        "lawyer": case.state == State.REFERRED_LAWYER, "case_id": case.id, "title": case.title,
        "record": record.model_dump(mode="json") if record else None,
        "holder": case.holder_name_hi, "died_on": case.holder_died_on.isoformat() if case.holder_died_on else "",
        "people": [{"name": p.name_hi, "relation": p.relation, "alive": p.alive,
                    "share": (str(Fraction(shares[p.id].share_numerator, shares[p.id].share_denominator)) if p.id in shares else "")}
                   for p in people],
        "answers": [{"q": ALL_QUESTIONS[k], "yes": v} for k, v in answers.items()], "objections": objections,
        "events": [{"at": e.at.date().isoformat(), "what": e.type.replace("_", " "), "who": e.actor}
                   for e in db.exec(select(Event).where(Event.case_id == case.id).order_by(Event.id))],
        "legal_aid": COSTS["legal_aid"],
    }
    return render("referral", content, photos.folder() / "tmp-referral.pdf")
