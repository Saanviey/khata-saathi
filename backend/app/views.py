"""Everything a screen needs to know about a case, in one plain dictionary."""

from datetime import date

from sqlmodel import Session, select

from app.case_manager import blocked_by, next_step
from app.cases import estimate_value, load_record
from app.reading import review_view
from app import bank, papers as paper_rules, settlement, tracking
from app.models import ValuationRow
from app.state_machine import _latest_draft
from app.models import Approval, Consent, Document
from app.models import Case, Event, Mismatch, Person, Relation, Share, TriageAnswer
from app.schemas import LandIn
from app.shares import load_rules
from app.state_machine import MOVES, options
from app.triage import TIER_NAMES


def _rows(db: Session, table, case: Case) -> list:
    return list(db.exec(select(table).where(table.case_id == case.id)))


def summary(case: Case) -> dict:
    step = next_step(case)
    return {
        "id": case.id, "title": case.title, "state": case.state, "tier": case.tier,
        "tier_name": TIER_NAMES.get(case.tier), "next": step.action, "waits_for": step.waits_for,
    }


def people_view(db: Session, case: Case) -> list[dict]:
    people = _rows(db, Person, case)
    key_of = {p.id: p.key for p in people}
    of = {r.child_id: key_of[r.parent_id] for r in db.exec(select(Relation).where(Relation.child_id.in_(key_of)))}
    return [p.model_dump(exclude={"id", "case_id"}) | {"of": of.get(p.id)} for p in people]


def shares_view(db: Session, case: Case) -> dict | None:
    if case.share_status is None:
        return None
    rules = load_rules(case.rule_version)
    people = {p.id: p for p in _rows(db, Person, case)}
    lines = [
        {
            "key": people[s.person_id].key, "name_hi": people[s.person_id].name_hi,
            "name_en": people[s.person_id].name_en, "relation": people[s.person_id].relation,
            "lives_in": people[s.person_id].lives_in,
            "share": f"{s.share_numerator}/{s.share_denominator}" if s.share_numerator and s.share_denominator != 1
            else str(s.share_numerator),
            "percent": 100 * s.share_numerator / s.share_denominator,
            "label": f"Default under {rules.law}, {s.section}, not a ruling",
            "reason": s.reason, "flags": s.flags, "must_inform": s.must_inform,
        }
        for s in sorted(_rows(db, Share, case), key=lambda s: s.person_id)
    ]
    return {
        "status": case.share_status, "problems": case.share_problems, "lines": lines, "disclaimer": rules.disclaimer,
        "rule_version": rules.version, "lawyer_checked": rules.lawyer_checked,
    }


def value_view(db: Session, case: Case, record) -> dict:
    missing = []
    if record is None:
        missing.append("the land record")
    if case.land_json is None:
        missing.append("the plot details (water, road)")
    if missing:
        return {"missing": missing}
    try:
        v = estimate_value(
            db, record, case.owner_index, LandIn.model_validate(case.land_json), case.value_as_of or date.today(),
            mutation_complete=case.state in ("MUTATED", "VALUED", "DOSSIER_READY"),
        )
    except ValueError as e:
        return {"missing": [str(e)]}
    return vars(v) | {"missing": [], "synthetic": True}


def prepare_view(db: Session, case: Case) -> dict | None:
    if case.state in ("CREATED", "DOCS_UPLOADED", "EXTRACTED", "REVIEWED", "TRIAGED") or case.share_status is None:
        return None
    people = {p.id: p for p in _rows(db, Person, case)}
    shares = {s.person_id: s for s in _rows(db, Share, case)}
    kind = "settlement" if case.state in ("SETTLEMENT_OPTIONS", "SETTLEMENT_DRAFT", "SETTLEMENT_CONSENT", "REGISTRATION") else "application"
    draft = _latest_draft(db, case, "application")
    asked = _latest_draft(db, case, kind)
    latest, links = {}, {}
    for c in sorted(_rows(db, Consent, case), key=lambda c: c.id):
        if asked and c.doc_sha256 == asked.content_sha256 and c.draft_kind == kind:
            latest[c.person_id] = c.status
            links.setdefault(c.person_id, c.token)
    approvals = [a for a in _rows(db, Approval, case) if draft and a.doc_sha256 == draft.content_sha256]
    return {
        "papers": [{"kind": d.type, "data": d.data} for d in _rows(db, Document, case) if d.data and not d.superseded],
        "checklist": paper_rules.checklist(db, case) if case.share_status == "ok" else [],
        "checked": case.checks_run_at is not None,
        "problems": [
            {"id": m.id, "type": m.type, "a": m.value_a, "b": m.value_b, "fix": m.fix, "fix_type": m.fix_type,
             "note": m.note, "status": m.status, "papers": [m.doc_a, m.doc_b]}
            for m in _rows(db, Mismatch, case) if m.blocking and m.status != "gone"
        ],
        "draft": {"fingerprint": draft.content_sha256, "made": draft.created_at.isoformat()} if draft else None,
        "heirs": [
            {"key": p.key, "name": p.name_hi, "share": shares[p.id].share_numerator > 0,
             "answer": latest.get(p.id, "pending"), "link": links.get(p.id), "phone": p.phone}
            for pid, p in people.items() if pid in shares and (shares[pid].share_numerator or shares[pid].must_inform)
        ],
        "approved_by": [people[a.person_id].name_hi for a in approvals],
        "application_no": case.application_no, "filing_channel": case.filing_channel,
        "demo": case.scenario is not None, "asking_about": kind if asked else None,
        "settlement": {"option": case.settlement_option, "plan": case.settlement_plan,
                       "options": settlement.OPTIONS, "costs": {k: settlement.COSTS[k] for k in ("stamp_duty_rupees", "registration_fee_rupees", "stamp_duty_note")},
                       "drafted": _latest_draft(db, case, "settlement") is not None},
        "legal_aid": settlement.COSTS["legal_aid"],
    }


def bank_view(db: Session, case: Case) -> dict | None:
    if case.state not in ("MUTATED", "VALUED", "DOSSIER_READY"):
        return None
    v = db.exec(select(ValuationRow).where(ValuationRow.case_id == case.id).order_by(ValuationRow.id.desc())).first()
    return {"checklist": bank.checklist(db, case), "valued": v is not None, "dossier": _latest_draft(db, case, "dossier") is not None,
            "reference": case.bank_reference, "disclaimer": bank.DISCLAIMER}


def case_view(db: Session, case: Case) -> dict:
    record = load_record(db, case)
    step = next_step(case)
    moves_left = any(src == case.state for src, _ in MOVES)
    return summary(case) | {
        "bank": bank_view(db, case), "tracking": tracking.view(db, case), "prepare": prepare_view(db, case), "review": review_view(db, case), "can_fill_family": case.scenario is not None and case.state == "REVIEWED",
        "story": case.story, "demo": case.value_as_of is not None, "hint_yes": case.hint_yes, "triage_flags": case.triage_flags,
        "filing_type": case.filing_type, "mediation_outcome": case.mediation_outcome,
        "record": record.model_dump(mode="json") if record else None,
        "record_problems": record.problems() if record else [],
        "holder": {
            "name_hi": case.holder_name_hi, "gender": case.holder_gender, "owner_index": case.owner_index,
            "died_on": case.holder_died_on.isoformat() if case.holder_died_on else None,
        } if case.holder_name_hi else None,
        "people": people_view(db, case),
        "shares": shares_view(db, case),
        "answers": {a.question_key: a.answer for a in _rows(db, TriageAnswer, case)},
        "land": case.land_json,
        "value": value_view(db, case, record),
        "referrals": [m.fix for m in _rows(db, Mismatch, case) if not m.blocking and m.status == "open"],
        "step": vars(step), "blocked_by": blocked_by(db, case), "finished": not moves_left,
        "actions": [{"to": o.to, "allowed": o.allowed, "reasons": o.reasons} for o in options(db, case)],
        "events": [
            {"id": e.id, "type": e.type, "actor": e.actor, "at": e.at.isoformat(), "payload": e.payload_json}
            for e in sorted(_rows(db, Event, case), key=lambda e: e.id)
        ],
    }
