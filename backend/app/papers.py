"""Supporting papers, and the six checks across them (pitch, page 5)."""

from datetime import date, datetime, timezone
from typing import Literal

from pydantic import Field
from sqlmodel import Session, select

from app import names
from app.cases import load_record
from app.models import Case, Document, Mismatch, Person, Share, State
from app.schemas import Strict, Text
from app.state_machine import MoveRefused, log, move

KINDS = ("death_cert", "family_register", "aadhaar", "dues_receipt")
HEIR_RELATIONS = {"wife", "son", "daughter", "mother", "father", "brother", "sister"}


class DeathCert(Strict):
    name: Text
    father_name: Text
    date_of_death: date


class Member(Strict):
    name: Text
    relation: str


class FamilyRegister(Strict):
    members: list[Member] = Field(min_length=1)


class Aadhaar(Strict):
    person_key: str
    name: Text
    last4: str = Field(pattern=r"^\d{4}$")  # never the full number


class DuesReceipt(Strict):
    receipt_no: Text
    paid_on: date


SHAPES = {"death_cert": DeathCert, "family_register": FamilyRegister, "aadhaar": Aadhaar, "dues_receipt": DuesReceipt}


def add_paper(db: Session, case: Case, kind: str, data: dict, actor: str) -> Document:
    if case.state not in (State.PREPARING, State.BLOCKED_MISMATCH):  # blocked is exactly when papers are needed
        raise MoveRefused(case.state, case.state, ["papers can be added only while preparing"])
    if kind not in SHAPES:
        raise ValueError(f"unknown paper: {kind}")
    clean = SHAPES[kind].model_validate(data).model_dump(mode="json")
    if kind == "aadhaar":
        keys = {p.key for p in db.exec(select(Person).where(Person.case_id == case.id))}
        if clean["person_key"] not in keys:
            raise ValueError("that person is not in the family")
    old = [d for d in _papers(db, case, kind) if kind != "aadhaar" or d.data["person_key"] == clean["person_key"]]
    for d in old:
        d.superseded = True
        db.add(d)
    doc = Document(case_id=case.id, type=kind, source="typed", data=clean)
    db.add(doc)
    case.checks_run_at = None  # papers changed: the old check result no longer counts
    db.add(case)
    log(db, case, "paper_added", actor, {"kind": kind})
    db.commit()
    return doc


def _papers(db: Session, case: Case, kind: str) -> list[Document]:
    return list(db.exec(select(Document).where(
        Document.case_id == case.id, Document.type == kind, Document.superseded == False  # noqa: E712
    )))


def _one(db, case, kind) -> dict | None:
    found = _papers(db, case, kind)
    return found[-1].data if found else None


def find_problems(db: Session, case: Case) -> list[Mismatch]:
    """Pitch, page 5: name, father's name, missing heir, heir identity, plot details, dates."""
    record = load_record(db, case)
    holder = record.owners[case.owner_index]
    people = list(db.exec(select(Person).where(Person.case_id == case.id)))
    out: list[Mismatch] = []

    def problem(type_, a, b, va, vb, fix_type, fix, note=""):
        out.append(Mismatch(case_id=case.id, type=type_, doc_a=a, doc_b=b, value_a=va, value_b=vb,
                            fix_type=fix_type, fix=fix, note=note, key=f"{type_}|{b}|{va}|{vb}"))  # b too: two missing papers are two problems

    def compare_names(type_, label, on_record, on_paper, paper):
        v = names.compare(on_record, on_paper)
        if v.kind == "same":
            return
        if v.kind == "different":
            problem(type_, "khatauni", paper, on_record, on_paper, "correction",
                    f"Get the {label} corrected at the office that issued the {paper.replace('_', ' ')}", f"score {v.score}")
        else:
            why = "extra surname on one paper" if v.kind == "surname" else f"close but not the same (score {v.score})"
            problem(type_, "khatauni", paper, on_record, on_paper, "affidavit",
                    f"Same-person affidavit: {on_record} and {on_paper} are the same person", why)

    death = _one(db, case, "death_cert")
    if death is None:
        problem("missing_paper", "checklist", "death_cert", None, None, "get_paper", "Get the death certificate from the local registrar")
    else:
        compare_names("name", "name", holder.name, death["name"], "death_cert")
        compare_names("father_name", "father's name", holder.father_name, death["father_name"], "death_cert")
        if case.holder_died_on and death["date_of_death"] != case.holder_died_on.isoformat():
            problem("date", "family", "death_cert", case.holder_died_on.isoformat(), death["date_of_death"], "correction",
                    "Check the date with the family; correct it at the registrar if the certificate is wrong")

    register = _one(db, case, "family_register")
    if register is None:
        problem("missing_paper", "checklist", "family_register", None, None, "get_paper",
                "Get a family register (parivar register) extract from the panchayat secretary")
    else:
        listed = [m for m in register["members"] if m["relation"] in HEIR_RELATIONS]
        alive = [p for p in people if p.alive and p.relation in HEIR_RELATIONS]
        unused = list(alive)
        for m in listed:  # one register line, one person, and clearly the same name (Ramesh is not Rajesh)
            match = next((p for p in unused if names.compare(m["name"], p.name_hi).kind in ("same", "surname")), None)
            if match:
                unused.remove(match)
            else:
                problem("missing_heir", "family_register", "application", m["name"], None, "correction",
                        f"{m['name']} is in the family register but not in the application: add them, or record why not",
                        f"register lists {len(listed)}, form names {len(alive)}")

    for card in _papers(db, case, "aadhaar"):
        person = next(p for p in people if p.key == card.data["person_key"])
        v = names.compare(person.name_hi, card.data["name"])
        if v.kind != "same":
            married = person.relation in {"daughter", "wife", "sister"}
            problem("heir_identity", "application", "aadhaar", person.name_hi, card.data["name"], "affidavit",
                    "Marriage certificate or affidavit for the name change" if married
                    else f"Same-person affidavit: {person.name_hi} and {card.data['name']} are the same person",
                    "name changed after marriage?" if married else f"score {v.score}")

    for p in record.problems():
        problem("plot", "khatauni", "khatauni", p, None, "correction", "Get the area corrected at the tehsil before filing")
    return out


def run_checks(db: Session, case: Case, actor: str) -> list[Mismatch]:
    if case.state not in (State.PREPARING, State.BLOCKED_MISMATCH):
        raise MoveRefused(case.state, case.state, ["checks run while preparing"])
    found = find_problems(db, case)
    old = {m.key: m for m in db.exec(select(Mismatch).where(Mismatch.case_id == case.id, Mismatch.blocking))}
    for m in old.values():
        if m.key not in {f.key for f in found} and m.status == "open":
            m.status = "gone"  # the paper that caused it was replaced
            db.add(m)
    for f in found:
        if f.key not in old:
            db.add(f)
        elif old[f.key].status == "gone":
            old[f.key].status = "open"
            db.add(old[f.key])
    case.checks_run_at = datetime.now(timezone.utc)
    db.add(case)
    log(db, case, "papers_checked", "system:checks", {"problems": [f.key for f in found]})
    db.commit()
    _settle(db, case)
    return list(db.exec(select(Mismatch).where(Mismatch.case_id == case.id, Mismatch.blocking, Mismatch.status == "open")))


def _settle(db: Session, case: Case) -> None:
    """Blocked while anything is open, back to preparing when nothing is."""
    open_ = db.exec(select(Mismatch).where(Mismatch.case_id == case.id, Mismatch.blocking, Mismatch.status == "open")).first()
    if open_ and case.state == State.PREPARING:
        move(db, case, State.BLOCKED_MISMATCH, "system:checks")
    elif not open_ and case.state == State.BLOCKED_MISMATCH:
        move(db, case, State.PREPARING, "system:checks")


def mark_fixed(db: Session, case: Case, mismatch_id: int, actor: str) -> None:
    m = db.get(Mismatch, mismatch_id)
    if m is None or m.case_id != case.id:
        raise ValueError("no such problem")
    if m.fix_type == "get_paper":
        raise ValueError("add the paper, then run the checks again")
    m.status = "fixed"
    db.add(m)
    log(db, case, "problem_fixed", actor, {"key": m.key, "fix": m.fix})
    db.commit()
    _settle(db, case)


def checklist(db: Session, case: Case) -> list[dict]:
    """Papers the tehsil needs. [TO VALIDATE] against what UP tehsils really ask for."""
    heirs = [db.get(Person, s.person_id) for s in db.exec(select(Share).where(Share.case_id == case.id)) if s.share_numerator]
    cards = {d.data["person_key"] for d in _papers(db, case, "aadhaar")}
    items = [("Khatauni", True), ("Death certificate", bool(_papers(db, case, "death_cert"))),
             ("Family register extract", bool(_papers(db, case, "family_register"))),
             ("Land revenue dues receipt (s.36(2))", bool(_papers(db, case, "dues_receipt")))]
    items += [(f"ID of {p.name_hi}", p.key in cards) for p in heirs]
    return [{"item": i, "have": h} for i, h in items]


def demo_papers(name: str) -> list[tuple[str, dict]]:
    """Ram Pal's papers as in the pitch: one name mismatch, and the family register missing."""
    if name != "ram_pal" and not name.startswith("what_if"):  # the what-ifs are Ram Pal's family too
        return []
    ids = [("shanti", "Shanti Devi", "4821"), ("mahesh", "Mahesh", "1937"), ("suresh", "Suresh", "5560"),
           ("pooja", "Pooja", "7302"), ("sunita", "Sunita", "2648")]
    return [("death_cert", {"name": "Ram Pal Singh", "father_name": "Shiv Pal", "date_of_death": "2019-03-14"}),
            ("dues_receipt", {"receipt_no": "LR/2026/0412", "paid_on": "2026-10-02"})] + \
           [("aadhaar", {"person_key": k, "name": n, "last4": d}) for k, n, d in ids]


DEMO_REGISTER = {"members": [{"name": "रामपाल", "relation": "head"}, {"name": "शान्ति देवी", "relation": "wife"},
                             {"name": "महेश", "relation": "son"}, {"name": "सुरेश", "relation": "son"},
                             {"name": "पूजा", "relation": "daughter"}, {"name": "सुनीता", "relation": "daughter"}]}
