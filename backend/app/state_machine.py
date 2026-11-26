"""Which moves are allowed, what must be true first, and a record of every move.

Only operators, heirs and fixed rules ("system") can move a case. The AI can't.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pydantic import ValidationError
from sqlmodel import Session, select

from app.models import (
    Approval, Case, Consent, Document, Draft, Event, Extraction, Mismatch, Share, Stage, State, TriageAnswer,
    ValuationRow,
)
from app.records import OPTIONAL, rebuild
from app.triage import ALL_QUESTIONS

S = State
Check = Callable[[Session, Case], list[str]]  # an empty list means allowed
ACTOR_KINDS = ("operator", "heir", "system")


class MoveRefused(Exception):
    def __init__(self, src: State, dst: State, reasons: list[str]):
        self.reasons = reasons
        super().__init__(f"{src} -> {dst} refused: {'; '.join(reasons)}")


def _all(db: Session, table, case: Case, *where) -> list:
    return list(db.exec(select(table).where(table.case_id == case.id, *where)))


def _latest_draft(db: Session, case: Case, kind: str) -> Draft | None:
    return db.exec(
        select(Draft).where(Draft.case_id == case.id, Draft.kind == kind).order_by(Draft.id.desc())
    ).first()


def has_khatauni(db, case):
    return [] if khatauni_doc(db, case) else ["no khatauni uploaded or typed"]


def khatauni_doc(db: Session, case: Case) -> Document | None:
    """The current one: photos that were replaced don't count."""
    return db.exec(select(Document).where(
        Document.case_id == case.id, Document.type == "khatauni", Document.superseded == False  # noqa: E712
    ).order_by(Document.id.desc())).first()


def _khatauni_fields(db, case) -> list[Extraction]:
    doc = khatauni_doc(db, case)
    ids = [doc.id] if doc else []
    return list(db.exec(select(Extraction).where(Extraction.document_id.in_(ids))))


def has_extraction(db, case):
    return [] if _khatauni_fields(db, case) else ["nothing has been read from the khatauni"]


def all_fields_confirmed(db, case):
    fields = _khatauni_fields(db, case)
    if not fields:
        return ["nothing has been read from the khatauni"]
    waiting = [
        f"{f.field} needs confirming" for f in fields
        if (not f.final_value and f.field not in OPTIONAL) or (f.confidence != "high" and not f.confirmed_by)
    ]
    if waiting:
        return waiting
    try:
        rebuild(fields)
    except ValueError as e:
        if not isinstance(e, ValidationError):
            return [str(e)]
        return [f"{' '.join(str(p + 1) if isinstance(p, int) else p.replace('_', ' ') for p in x['loc'])}: {x['msg']}"
                for x in e.errors()]
    return []


def photo_replaced(db, case):
    return [] if khatauni_doc(db, case) and not _khatauni_fields(db, case) else ["the photo has not been replaced"]


def triage_done(db, case):
    out = []
    if case.share_status is None:
        out.append("share preview not shown yet")
    elif case.share_status == "incomplete":
        out += case.share_problems
    answered = {a.question_key for a in _all(db, TriageAnswer, case)}
    out += [f"question not answered: {q}" for q in ALL_QUESTIONS if q not in answered]
    if case.tier is None:
        out.append("tier not set")
    return out


def tier_is(n: int) -> Check:
    def check(db, case):
        out = [] if case.tier == n else [f"case is tier {case.tier}, not {n}"]
        if n in (1, 2) and case.share_status != "ok":
            out.append("shares need a lawyer")
        return out
    return check


def needs_lawyer(db, case):
    if case.tier == 4 or case.share_status == "needs_lawyer":
        return []
    return ["neither the tier nor the shares call for a lawyer"]


def has_draft(kind: str) -> Check:
    return lambda db, case: [] if _latest_draft(db, case, kind) else [f"no {kind} draft"]


def no_open_mismatch(db, case):
    if case.checks_run_at is None:
        return ["mismatch checks have not been run"]
    return [f"open mismatch: {m.type}" for m in _blocking(db, case)]


def _blocking(db, case) -> list[Mismatch]:
    return _all(db, Mismatch, case, Mismatch.status == "open", Mismatch.blocking)


def has_open_mismatch(db, case):
    return [] if _blocking(db, case) else ["no open mismatch"]


def everyone_answered(kind: str) -> Check:
    """Every heir with a share approved THIS draft; everyone left out by the rule has been informed."""
    def check(db, case):
        draft = _latest_draft(db, case, kind)
        if draft is None:
            return [f"no {kind} draft"]
        shares = _all(db, Share, case)
        if not any(s.share_numerator > 0 for s in shares):
            return ["no heirs with a share"]
        latest = {}
        for c in sorted(_all(db, Consent, case, Consent.draft_kind == kind), key=lambda c: c.id):
            latest[c.person_id] = c
        out = []
        for s in shares:
            c = latest.get(s.person_id)
            current = c.status if c and c.doc_sha256 == draft.content_sha256 else "pending"
            wanted = "approved" if s.share_numerator > 0 else "informed" if s.must_inform else None
            if wanted and current != wanted:
                out.append(f"person {s.person_id}: {current}, must be {wanted}")
        return out
    return check


def _open_objections(db, case) -> list[Consent]:
    """Whatever the draft: a new draft must never make an objection disappear."""
    return _all(db, Consent, case, Consent.status == "objected", Consent.resolved == False)  # noqa: E712


def someone_objected(db, case):
    return [] if _open_objections(db, case) else ["nobody has objected"]


def no_objection(db, case):
    return [f"person {c.person_id} has objected" for c in _open_objections(db, case)]


def all_of(*checks: Check) -> Check:
    return lambda db, case: [reason for check in checks for reason in check(db, case)]


def mediation_agreed(db, case):
    out = no_objection(db, case)  # a second objection needs a second mediation
    if case.mediation_outcome != "agreed":
        out.append("mediation has not ended in agreement")
    if case.share_status != "ok":
        out.append("shares need a lawyer")
    return out


def mediation_to_lawyer(db, case):
    if case.mediation_outcome == "not_agreed" or case.share_status == "needs_lawyer":
        return []
    return ["mediation has not ended without agreement"]


def option_chosen(db, case):
    return [] if case.settlement_option else ["options and costs not explained and chosen yet"]


def settlement_registered(db, case):
    draft = _latest_draft(db, case, "settlement")
    papers = _all(db, Document, case, Document.type == "registered_settlement")
    if draft and any(p.draft_sha256 == draft.content_sha256 for p in papers):
        return []
    return ["this settlement has not been registered"]


def draft_changed(db, case):
    draft = _latest_draft(db, case, "application")
    consents = _all(db, Consent, case, Consent.draft_kind == "application")
    if draft and any(c.doc_sha256 != draft.content_sha256 for c in consents):
        return []
    return ["the draft has not changed"]


def ready_to_file(db, case):
    out = no_objection(db, case) + no_open_mismatch(db, case) + everyone_answered("application")(db, case)
    draft = _latest_draft(db, case, "application")
    heirs = {s.person_id for s in _all(db, Share, case) if s.share_numerator > 0}
    approved = {a.doc_sha256 for a in _all(db, Approval, case) if a.person_id in heirs}
    if draft is None or draft.content_sha256 not in approved:
        out.append("this draft has not been approved by the family")
    if not _all(db, Document, case, Document.type == "dues_receipt"):
        out.append("no land revenue dues receipt (s.36(2))")
    return out


def has_application_no(db, case):
    return [] if case.application_no else ["no application number"]


def mutation_confirmed(db, case):
    stages = _all(db, Stage, case)
    out = [] if stages else ["no stages recorded"]
    out += [f"stage not finished: {s.stage}" for s in stages if s.completed_at is None]
    if not case.new_record_verified:
        out.append("the new khatauni has not been checked against what was filed")
    return out


def has_valuation(db, case):
    return [] if _all(db, ValuationRow, case) else ["no valuation"]


MOVES: dict[tuple[State, State], Check] = {
    (S.CREATED, S.DOCS_UPLOADED): has_khatauni,
    (S.DOCS_UPLOADED, S.EXTRACTED): has_extraction,
    (S.EXTRACTED, S.REVIEWED): all_fields_confirmed,
    (S.EXTRACTED, S.DOCS_UPLOADED): photo_replaced,
    (S.REVIEWED, S.TRIAGED): triage_done,
    (S.TRIAGED, S.PREPARING): tier_is(1),
    (S.TRIAGED, S.SETTLEMENT_OPTIONS): tier_is(2),
    (S.TRIAGED, S.REFERRED_MEDIATION): tier_is(3),
    (S.TRIAGED, S.REFERRED_LAWYER): needs_lawyer,
    (S.SETTLEMENT_OPTIONS, S.SETTLEMENT_DRAFT): option_chosen,
    (S.SETTLEMENT_DRAFT, S.SETTLEMENT_CONSENT): has_draft("settlement"),
    (S.SETTLEMENT_CONSENT, S.REGISTRATION): all_of(no_objection, everyone_answered("settlement")),
    (S.REGISTRATION, S.PREPARING): settlement_registered,
    (S.REFERRED_MEDIATION, S.SETTLEMENT_OPTIONS): mediation_agreed,
    (S.REFERRED_MEDIATION, S.REFERRED_LAWYER): mediation_to_lawyer,
    (S.SETTLEMENT_CONSENT, S.REFERRED_MEDIATION): someone_objected,
    (S.PREPARING, S.BLOCKED_MISMATCH): has_open_mismatch,
    (S.BLOCKED_MISMATCH, S.PREPARING): no_open_mismatch,
    (S.PREPARING, S.CONSENT_PENDING): all_of(no_objection, no_open_mismatch, has_draft("application")),
    (S.CONSENT_PENDING, S.AWAITING_APPROVAL): all_of(no_objection, everyone_answered("application")),
    (S.CONSENT_PENDING, S.PREPARING): all_of(no_objection, draft_changed),
    (S.CONSENT_PENDING, S.REFERRED_MEDIATION): someone_objected,
    (S.AWAITING_APPROVAL, S.FILED): ready_to_file,
    (S.AWAITING_APPROVAL, S.PREPARING): all_of(no_objection, draft_changed),
    (S.AWAITING_APPROVAL, S.REFERRED_MEDIATION): someone_objected,
    (S.FILED, S.IN_PROCESS): has_application_no,
    (S.IN_PROCESS, S.MUTATED): mutation_confirmed,
    (S.MUTATED, S.VALUED): has_valuation,
    (S.VALUED, S.DOSSIER_READY): has_draft("dossier"),
}
TERMINAL = {S.REFERRED_LAWYER, S.DOSSIER_READY}


@dataclass(frozen=True)
class Option:
    to: State
    reasons: list[str]

    @property
    def allowed(self) -> bool:
        return not self.reasons


def options(db: Session, case: Case) -> list[Option]:
    """Every move out of the current state, and why it is blocked if it is."""
    return [Option(dst, check(db, case)) for (src, dst), check in MOVES.items() if src == case.state]


def log(db: Session, case: Case, type_: str, actor: str, payload: dict | None = None) -> Event:
    if actor.split(":")[0] not in ACTOR_KINDS:
        raise PermissionError(f"{actor!r} may not act on a case")
    entry = Event(case_id=case.id, type=type_, payload_json=payload or {}, actor=actor)
    db.add(entry)
    return entry


def move(db: Session, case: Case, dst: State, actor: str) -> Event:
    """Check, change the state and write the event, all or nothing."""
    src = case.state
    try:
        check = MOVES.get((src, dst))
        if check is None:
            raise MoveRefused(src, dst, ["no such move"])
        if reasons := check(db, case):
            raise MoveRefused(src, dst, reasons)
        draft = _latest_draft(db, case, "application")
        case.state = dst
        db.add(case)
        entry = log(db, case, "state_changed", actor, {
            "from": src, "to": dst, "rule_version": case.rule_version,
            "draft_sha256": draft.content_sha256 if draft else None,
        })
        db.commit()
    except Exception:
        db.rollback()
        raise
    return entry
