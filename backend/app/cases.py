"""The steps of a case. The command line uses these now; the web API will use the same ones."""

import csv
from datetime import date
from fractions import Fraction
from pathlib import Path

from sqlmodel import Session, delete, select

from app.models import Case, Consent, Document, Extraction, Mismatch, Person, Relation, Sale, Share, State, TriageAnswer
from app.schemas import FamilyFile, HolderIn, LandIn, PersonIn, Record
from app.shares import Holder, Relative, ShareResult, compute_shares, load_rules
from app.records import rebuild
from app.state_machine import MoveRefused, khatauni_doc, log, move
from app.triage import TriageResult, triage
from app.valuation import Plot, SaleRow, ValuationResult, load_config, pick_comparables, value_land

DATA = Path(__file__).resolve().parents[2] / "data"


def create_case(db: Session, title: str, actor: str) -> Case:
    case = Case(title=title, operator_id=actor.partition(":")[2] or actor)
    db.add(case)
    db.flush()
    log(db, case, "case_created", actor)
    db.commit()
    return case


def _editable(case: Case, *states: State) -> None:
    if case.state not in states:
        raise MoveRefused(case.state, case.state, [f"can't be changed once the case is {case.state}"])


def save_typed_record(db: Session, case: Case, record: Record, actor: str) -> None:
    """A record the operator typed is stored as an already-confirmed reading."""
    _editable(case, State.CREATED)
    doc = Document(case_id=case.id, type="khatauni", source="typed")
    db.add(doc)
    db.flush()
    for field, value in record.flat().items():
        db.add(Extraction(document_id=doc.id, field=field, value_reader_a=value, final_value=value, confirmed_by=actor, score=100))
    log(db, case, "record_typed", actor, {"problems": record.problems()})
    for state in (State.DOCS_UPLOADED, State.EXTRACTED, State.REVIEWED):
        move(db, case, state, actor)


def save_family(db: Session, case: Case, holder: HolderIn, people: list[PersonIn], actor: str) -> None:
    _editable(case, State.REVIEWED)
    if len({p.key for p in people}) != len(people):
        raise ValueError("two people have the same key")
    keys = {p.key for p in people}
    for p in people:  # checked before anything is deleted
        if p.of is not None and p.of not in keys:
            raise ValueError(f"{p.key}: related through {p.of!r}, who is not in the family")
    old = [p.id for p in db.exec(select(Person).where(Person.case_id == case.id))]
    db.exec(delete(Share).where(Share.case_id == case.id))
    db.exec(delete(Relation).where(Relation.child_id.in_(old)))
    db.exec(delete(Person).where(Person.case_id == case.id))
    rows = {}
    for p in people:
        rows[p.key] = Person(case_id=case.id, **p.model_dump(exclude={"of"}))
        db.add(rows[p.key])
    db.flush()
    for p in people:
        if p.of is not None:
            db.add(Relation(parent_id=rows[p.of].id, child_id=rows[p.key].id))
    case.holder_name_hi, case.holder_gender, case.holder_died_on = holder.name_hi, holder.gender, holder.died_on
    case.share_status, case.share_problems = None, []  # old shares no longer apply
    case.tier = None
    db.exec(delete(TriageAnswer).where(TriageAnswer.case_id == case.id))
    db.add(case)
    case.owner_index = holder.owner_index
    log(db, case, "family_saved", actor, {"people": [p.key for p in people]})
    db.commit()


def preview_shares(db: Session, case: Case, actor: str, rule_version: str = "up_v1") -> ShareResult:
    _editable(case, State.REVIEWED)
    if not db.exec(select(Person).where(Person.case_id == case.id)).first():
        raise MoveRefused(case.state, case.state, ["add the family first"])
    people = list(db.exec(select(Person).where(Person.case_id == case.id)))
    key_of = {p.id: p.key for p in people}
    links = db.exec(select(Relation).where(Relation.child_id.in_(key_of)))
    of = {r.child_id: key_of[r.parent_id] for r in links}
    result = compute_shares(
        Holder(case.holder_gender),
        [Relative(p.key, p.relation, p.alive, p.predeceased, p.married, p.remarried, of.get(p.id)) for p in people],
        load_rules(rule_version),
    )
    db.exec(delete(Share).where(Share.case_id == case.id))
    by_key = {p.key: p for p in people}
    for line in result.lines:
        db.add(Share(
            case_id=case.id, person_id=by_key[line.key].id,
            share_numerator=line.share.numerator, share_denominator=line.share.denominator,
            rule_id=line.rule_id, section=line.section, reason=line.reason,
            flags=list(line.flags), must_inform=line.must_inform,
        ))
    case.share_status, case.share_problems = result.status, result.problems
    case.rule_version = result.rule_version
    db.add(case)
    log(db, case, "shares_previewed", actor, {"status": result.status, "rule_version": result.rule_version})
    db.commit()
    return result


def save_triage(db: Session, case: Case, answers: dict[str, bool], actor: str) -> TriageResult:
    _editable(case, State.REVIEWED)
    if case.share_status is None:
        raise MoveRefused(case.state, State.TRIAGED, ["share preview not shown yet"])
    result = triage(answers)
    db.exec(delete(TriageAnswer).where(TriageAnswer.case_id == case.id))
    for key, answer in answers.items():
        db.add(TriageAnswer(case_id=case.id, question_key=key, answer=answer))
    case.tier, case.triage_flags = result.tier, result.flags
    case.filing_type = "settlement" if result.tier == 2 else "succession"
    db.add(case)
    log(db, case, "triage_answered", actor, {"tier": result.tier, "reasons": result.reasons, "flags": result.flags})
    db.commit()
    move(db, case, State.TRIAGED, actor)
    return result


def load_record(db: Session, case: Case) -> Record | None:
    """Put the confirmed fields back together."""
    doc = khatauni_doc(db, case)
    if doc is None or case.state in (State.CREATED, State.DOCS_UPLOADED, State.EXTRACTED):
        return None  # not confirmed by a person yet
    return rebuild(list(db.exec(select(Extraction).where(Extraction.document_id == doc.id))))


def save_land(db: Session, case: Case, land: LandIn, actor: str) -> None:
    if case.state in (State.VALUED, State.DOSSIER_READY):
        raise MoveRefused(case.state, case.state, ["the land has already been valued"])
    was_different = bool((case.land_json or {}).get("area_differs_from_map"))
    case.land_json = land.model_dump(mode="json")
    db.add(case)
    log(db, case, "land_saved", actor, case.land_json)
    if land.area_differs_from_map and not was_different:
        refer_map_difference(db, case, actor)
    db.commit()


NEXT = {1: State.PREPARING, 2: State.SETTLEMENT_OPTIONS, 3: State.REFERRED_MEDIATION, 4: State.REFERRED_LAWYER}


def route(db: Session, case: Case, actor: str) -> State:
    """Send a triaged case where its tier (or its shares) says it must go."""
    dst = NEXT[case.tier]
    if case.tier in (1, 2) and case.share_status == "needs_lawyer":
        dst = State.REFERRED_LAWYER
    move(db, case, dst, actor)
    return dst


def record_mediation(db: Session, case: Case, agreed: bool, actor: str) -> State:
    """Agreed -> Tier 2. Not agreed -> Tier 4."""
    _editable(case, State.REFERRED_MEDIATION)
    case.mediation_outcome = "agreed" if agreed else "not_agreed"
    to_lawyer = not agreed or case.share_status == "needs_lawyer"
    case.tier = 4 if to_lawyer else 2
    if not to_lawyer:
        case.filing_type, case.settlement_option = "settlement", None
        for c in db.exec(select(Consent).where(Consent.case_id == case.id, Consent.status == "objected")):
            c.resolved = True
            db.add(c)
    db.add(case)
    log(db, case, "mediation_ended", actor, {"outcome": case.mediation_outcome})
    dst = State.REFERRED_LAWYER if to_lawyer else State.SETTLEMENT_OPTIONS
    move(db, case, dst, actor)
    return dst


def refer_map_difference(db: Session, case: Case, actor: str) -> None:
    """Pitch, page 8: area differs from map -> survey office; the names update continues."""
    if db.exec(select(Mismatch).where(Mismatch.case_id == case.id, Mismatch.type == "area_vs_map")).first():
        return
    db.add(Mismatch(
        case_id=case.id, type="area_vs_map", doc_a="khatauni", doc_b="map", blocking=False,
        fix="Refer to the survey office. The names update continues.",
    ))
    log(db, case, "referred_to_survey_office", actor)
    db.commit()


def load_sales(db: Session, path: Path = DATA / "sales.csv") -> None:
    if db.exec(select(Sale)).first():
        return
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            db.add(Sale(
                village=r["village"], date=date.fromisoformat(r["date"]), area_ha=float(r["area_ha"]),
                price=float(r["price"]), irrigated=r["irrigated"] == "yes", road_access=r["road_access"] == "yes",
            ))
    db.commit()


def circle_rates(path: Path = DATA / "circle_rates.csv") -> dict[str, tuple[float, set[str]]]:
    with path.open(encoding="utf-8", newline="") as f:
        return {
            r["village"]: (float(r["rate_per_ha"]), set(filter(None, r["neighbours"].split(";"))))
            for r in csv.DictReader(f)
        }


def estimate_value(
    db: Session, record: Record, owner_index: int, land: LandIn, as_of: date, mutation_complete: bool = False
) -> ValuationResult:
    rates = circle_rates()
    if record.village not in rates:
        raise ValueError(f"no circle rate for village {record.village}")
    rate, neighbours = rates[record.village]
    share = Fraction(record.owners[owner_index].share)
    area = float(Fraction(sum(p.area_ha for p in record.plots)) * share)
    cfg = load_config()
    sales = [SaleRow(s.village, s.date, s.area_ha, s.price, s.irrigated, s.road_access) for s in db.exec(select(Sale))]
    plot = Plot(record.village, area, land.irrigated, land.road_distance_m <= cfg["road_access_max_m"])
    quality = "conflict" if record.problems() or land.area_differs_from_map else "agree"
    comps = pick_comparables(plot, sales, neighbours, as_of, cfg)
    return value_land(area, rate, comps, quality, mutation_complete, cfg)


def run_family(db: Session, fam: FamilyFile, actor: str = "operator:anita"):
    """Everything V1 can do for one family file."""
    load_sales(db)
    case = create_case(db, fam.title, actor)
    save_typed_record(db, case, fam.record, actor)
    save_family(db, case, fam.holder, fam.people, actor)
    shares = preview_shares(db, case, actor)
    if shares.status == "incomplete":
        return case, shares, None, None
    tri = save_triage(db, case, fam.triage, actor)
    route(db, case, "system:triage")
    if fam.land.area_differs_from_map:
        refer_map_difference(db, case, actor)
    value = estimate_value(db, fam.record, fam.holder.owner_index, fam.land, fam.as_of or date.today())
    return case, shares, tri, value
