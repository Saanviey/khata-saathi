import itertools
from datetime import datetime, timezone

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError
from sqlmodel import Session, select

from app import state_machine as sm
from app.case_manager import PLAN, blocked_by, next_step
from app.cases import record_mediation, refer_map_difference, run_family
from app.db import open_db
from app.models import (
    Approval, Case, Consent, Document, Draft, Event, Extraction, Mismatch, Person, Share, Stage, State as S, ValuationRow,
)
from app.schemas import FamilyFile
from app.state_machine import MOVES, TERMINAL, MoveRefused, move, options

OP = "operator:test"


@pytest.fixture
def ram_pal(db, family):
    case, *_ = run_family(db, FamilyFile.model_validate(family()))
    return case


def add(db, *rows):
    db.add_all(rows)
    db.commit()


def give_consents(db, case, sha="A", skip=(), kind="application", **override):
    for share in db.exec(select(Share).where(Share.case_id == case.id)):
        p = db.get(Person, share.person_id)
        if p.key in skip:
            continue
        status = override.get(p.key, "approved" if share.share_numerator else "informed")
        add(db, Consent(case_id=case.id, person_id=p.id, draft_kind=kind, doc_sha256=sha, status=status,
                        token=f"{case.id}-{p.key}-{sha}-{kind}-{status}"))


def checks_ran(db, case):
    case.checks_run_at = datetime.now(timezone.utc)
    add(db, case)


def to_consent(db, case, sha="A"):
    checks_ran(db, case)
    add(db, Draft(case_id=case.id, kind="application", content_sha256=sha))
    move(db, case, S.CONSENT_PENDING, OP)


def to_approval(db, case):
    to_consent(db, case)
    give_consents(db, case)
    move(db, case, S.AWAITING_APPROVAL, OP)


def person(db, key):
    return db.exec(select(Person).where(Person.key == key)).one()


def approve(db, case, key="mahesh", sha="A"):
    add(db, Approval(case_id=case.id, doc_sha256=sha, person_id=person(db, key).id, recorded_by=OP))


def everything_to_file(db, case):
    to_approval(db, case)
    approve(db, case)
    add(db, Document(case_id=case.id, type="dues_receipt"))


def refused(db, case, dst, *words):
    before = case.state
    with pytest.raises(MoveRefused) as e:
        move(db, case, dst, OP)
    assert case.state == before
    for w in words:
        assert any(w in r for r in e.value.reasons), e.value.reasons


def test_every_state_can_be_reached_and_only_ends_are_dead_ends():
    sources, targets = {s for s, _ in MOVES}, {d for _, d in MOVES}
    assert targets | {S.CREATED} == set(S)
    assert set(S) - sources == TERMINAL


def test_moves_not_in_the_table_are_refused(db):
    for src, dst in itertools.product(S, S):
        if (src, dst) not in MOVES:
            case = Case(title="x", state=src)
            add(db, case)
            refused(db, case, dst, "no such move")


def test_full_path_to_dossier(db, ram_pal):
    everything_to_file(db, ram_pal)
    move(db, ram_pal, S.FILED, OP)
    refused(db, ram_pal, S.IN_PROCESS, "application number")
    ram_pal.application_no = "MUT/2026/00001"
    move(db, ram_pal, S.IN_PROCESS, "system:filing")
    stage = Stage(case_id=ram_pal.id, stage="order", expected_days=7)
    add(db, stage)
    refused(db, ram_pal, S.MUTATED, "stage not finished", "new khatauni")
    stage.completed_at, ram_pal.new_record_verified = datetime.now(timezone.utc), True
    add(db, stage, ram_pal)
    move(db, ram_pal, S.MUTATED, "system:status")
    refused(db, ram_pal, S.VALUED, "no valuation")
    add(db, ValuationRow(case_id=ram_pal.id, low=1, high=2, confidence_label="Low", confidence_points=1))
    move(db, ram_pal, S.VALUED, OP)
    add(db, Draft(case_id=ram_pal.id, kind="dossier", content_sha256="D"))
    move(db, ram_pal, S.DOSSIER_READY, OP)
    assert options(db, ram_pal) == []


@pytest.mark.parametrize("missing, words", [
    ("approval", "not been approved"), ("approval_by_heir", "not been approved"), ("dues", "36(2)"), ("consent", "must be approved"),
    ("informed", "must be informed"), ("mismatch", "open mismatch"), ("checks", "not been run"),
    ("new_draft", "not been approved"),
])
def test_filing_needs_everything(db, ram_pal, missing, words):
    to_approval(db, ram_pal)
    if missing != "approval":
        approve(db, ram_pal, "sunita" if missing == "approval_by_heir" else "mahesh")
    if missing != "dues":
        add(db, Document(case_id=ram_pal.id, type="dues_receipt"))
    if missing in ("consent", "informed"):
        key = {"consent": "suresh", "informed": "sunita"}[missing]
        add(db, Consent(case_id=ram_pal.id, person_id=person(db, key).id, draft_kind="application", doc_sha256="A",
                        token="later", status="pending"))
    if missing == "mismatch":
        add(db, Mismatch(case_id=ram_pal.id, type="name", doc_a="a", doc_b="b"))
    if missing == "checks":
        ram_pal.checks_run_at = None
        add(db, ram_pal)
    if missing == "new_draft":
        add(db, Draft(case_id=ram_pal.id, kind="application", content_sha256="B"))
    refused(db, ram_pal, S.FILED, words)


def test_consent_needs_everyone(db, ram_pal):
    to_consent(db, ram_pal)
    give_consents(db, ram_pal, skip={"mahesh"})
    refused(db, ram_pal, S.AWAITING_APPROVAL, "must be approved")


def test_approved_is_not_the_same_as_informed(db, ram_pal):
    to_consent(db, ram_pal)
    give_consents(db, ram_pal, sunita="approved")
    refused(db, ram_pal, S.AWAITING_APPROVAL, "must be informed")


def test_consent_to_an_old_draft_does_not_count(db, ram_pal):
    to_approval(db, ram_pal)
    add(db, Draft(case_id=ram_pal.id, kind="application", content_sha256="B"))
    move(db, ram_pal, S.PREPARING, OP)
    move(db, ram_pal, S.CONSENT_PENDING, OP)
    refused(db, ram_pal, S.AWAITING_APPROVAL, "pending")


def test_objection_stops_the_case(db, ram_pal):
    to_consent(db, ram_pal)
    refused(db, ram_pal, S.REFERRED_MEDIATION, "nobody has objected")
    give_consents(db, ram_pal, sunita="objected")
    move(db, ram_pal, S.REFERRED_MEDIATION, "heir:sunita")
    assert not any(o.allowed for o in options(db, ram_pal))


def test_a_new_draft_cannot_make_an_objection_disappear(db, ram_pal):
    to_consent(db, ram_pal)
    give_consents(db, ram_pal, sunita="objected")
    add(db, Draft(case_id=ram_pal.id, kind="application", content_sha256="B"))
    refused(db, ram_pal, S.PREPARING, "objected")
    give_consents(db, ram_pal, sha="B")
    refused(db, ram_pal, S.AWAITING_APPROVAL, "objected")
    move(db, ram_pal, S.REFERRED_MEDIATION, OP)


def test_a_late_objection_blocks_filing(db, ram_pal):
    everything_to_file(db, ram_pal)
    add(db, Consent(case_id=ram_pal.id, person_id=person(db, "sunita").id, draft_kind="application",
                    doc_sha256="A", token="late", status="objected"))
    refused(db, ram_pal, S.FILED, "objected")
    move(db, ram_pal, S.REFERRED_MEDIATION, OP)


def objected(db, case):
    to_consent(db, case)
    give_consents(db, case, sunita="objected")
    move(db, case, S.REFERRED_MEDIATION, OP)


def test_mediation_agreed_goes_to_tier_2(db, ram_pal):
    objected(db, ram_pal)
    assert record_mediation(db, ram_pal, True, OP) == S.SETTLEMENT_OPTIONS
    assert (ram_pal.tier, ram_pal.filing_type) == (2, "settlement")


def test_mediation_not_agreed_goes_to_tier_4(db, ram_pal):
    objected(db, ram_pal)
    assert record_mediation(db, ram_pal, False, OP) == S.REFERRED_LAWYER
    assert ram_pal.tier == 4


def test_mediation_cannot_hide_shares_that_need_a_lawyer(db, family):
    f = family()
    f["holder"]["gender"], f["triage"]["objection"] = "female", True
    case, *_ = run_family(db, FamilyFile.model_validate(f))
    assert case.state == S.REFERRED_MEDIATION
    assert record_mediation(db, case, True, OP) == S.REFERRED_LAWYER


def test_a_second_objection_needs_a_second_mediation(db, ram_pal):
    objected(db, ram_pal)
    record_mediation(db, ram_pal, True, OP)
    ram_pal.settlement_option = "equal split"
    add(db, ram_pal, Draft(case_id=ram_pal.id, kind="settlement", content_sha256="S"))
    move(db, ram_pal, S.SETTLEMENT_DRAFT, OP)
    move(db, ram_pal, S.SETTLEMENT_CONSENT, OP)
    give_consents(db, ram_pal, sha="S", kind="settlement", pooja="objected")
    refused(db, ram_pal, S.REGISTRATION, "objected")
    move(db, ram_pal, S.REFERRED_MEDIATION, OP)
    refused(db, ram_pal, S.SETTLEMENT_OPTIONS, "objected")


def test_blocked_until_mismatch_fixed(db, ram_pal):
    m = Mismatch(case_id=ram_pal.id, type="name", doc_a="a", doc_b="b")
    add(db, m)
    checks_ran(db, ram_pal)
    move(db, ram_pal, S.BLOCKED_MISMATCH, OP)
    refused(db, ram_pal, S.PREPARING, "open mismatch")
    m.status = "fixed"
    add(db, m)
    move(db, ram_pal, S.PREPARING, OP)


def test_map_difference_does_not_stop_the_case(db, ram_pal):
    refer_map_difference(db, ram_pal, OP)
    everything_to_file(db, ram_pal)
    move(db, ram_pal, S.FILED, OP)


def test_tier_2_path_consents_twice_and_registers(db, family):
    case, *_ = run_family(db, FamilyFile.model_validate(family("what_if_spoken_split")))
    assert case.state == S.SETTLEMENT_OPTIONS and case.filing_type == "settlement"
    refused(db, case, S.SETTLEMENT_DRAFT, "options and costs")
    case.settlement_option = "equal split"
    add(db, case, Draft(case_id=case.id, kind="settlement", content_sha256="S"))
    move(db, case, S.SETTLEMENT_DRAFT, OP)
    move(db, case, S.SETTLEMENT_CONSENT, OP)
    refused(db, case, S.REGISTRATION, "pending")
    give_consents(db, case, sha="S", kind="settlement")
    move(db, case, S.REGISTRATION, OP)
    refused(db, case, S.PREPARING, "not been registered")
    add(db, Document(case_id=case.id, type="registered_settlement", draft_sha256="OLD"))
    refused(db, case, S.PREPARING, "not been registered")
    add(db, Document(case_id=case.id, type="registered_settlement", draft_sha256="S"))
    move(db, case, S.PREPARING, OP)
    to_consent(db, case, sha="S")  # even with the same fingerprint
    refused(db, case, S.AWAITING_APPROVAL, "pending")


@pytest.mark.parametrize("actor", ["ai", "ai:claude", "llm", "", "Operator:x"])
def test_only_people_and_rules_can_move_a_case(db, ram_pal, actor):
    checks_ran(db, ram_pal)
    add(db, Draft(case_id=ram_pal.id, kind="application", content_sha256="A"))
    with pytest.raises(PermissionError):
        move(db, ram_pal, S.CONSENT_PENDING, actor)
    db.refresh(ram_pal)
    assert ram_pal.state == S.PREPARING


def test_every_move_writes_one_event(db, ram_pal):
    moves = [e.payload_json for e in db.exec(select(Event).where(Event.type == "state_changed"))]
    assert [m["to"] for m in moves] == ["DOCS_UPLOADED", "EXTRACTED", "REVIEWED", "TRIAGED", "PREPARING"]
    assert all(m["from"] for m in moves)


def test_no_event_means_no_move(db, ram_pal, monkeypatch):
    checks_ran(db, ram_pal)
    add(db, Draft(case_id=ram_pal.id, kind="application", content_sha256="A"))

    def broken(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(sm, "log", broken)
    with pytest.raises(RuntimeError):
        move(db, ram_pal, S.CONSENT_PENDING, OP)
    db.refresh(ram_pal)
    assert ram_pal.state == S.PREPARING


@pytest.mark.parametrize("sql", ["UPDATE events SET actor='x'", "DELETE FROM events"])
def test_events_cannot_be_rewritten(db, ram_pal, sql):
    with pytest.raises(DatabaseError, match="events cannot be"):
        db.execute(text(sql))


def test_foreign_keys_are_enforced(db):
    with pytest.raises(DatabaseError):
        add(db, Document(case_id=999, type="khatauni"))


def test_state_survives_closing_the_database(tmp_path, family):
    url = f"sqlite:///{tmp_path / 'k.db'}"
    with Session(open_db(url)) as db:
        case, *_ = run_family(db, FamilyFile.model_validate(family()))
        case_id = case.id
    with Session(open_db(url)) as db:
        assert db.get(Case, case_id).state == S.PREPARING


@pytest.mark.parametrize("tier, dst", [(1, S.PREPARING), (2, S.SETTLEMENT_OPTIONS)])
def test_shares_that_need_a_lawyer_block_tiers_1_and_2(db, tier, dst):
    case = Case(title="x", state=S.TRIAGED, tier=tier, share_status="needs_lawyer")
    add(db, case)
    refused(db, case, dst, "lawyer")
    move(db, case, S.REFERRED_LAWYER, OP)


def test_a_flagged_field_must_be_confirmed_by_a_person(db):
    case = Case(title="x", state=S.EXTRACTED)
    add(db, case)
    doc = Document(case_id=case.id, type="khatauni")
    add(db, doc)
    rest = {"village": "A", "owners[0].name": "B", "owners[0].father_name": "C", "owners[0].share": "1/1",
            "plots[0].khasra_no": "1", "plots[0].area_ha": "0.5"}
    add(db, *[Extraction(document_id=doc.id, field=k, final_value=v, confidence="high") for k, v in rest.items()])
    flagged = Extraction(document_id=doc.id, field="khata_no", final_value="147", confidence="low")
    add(db, flagged)
    refused(db, case, S.REVIEWED, "khata_no needs confirming")
    flagged.confirmed_by = OP
    add(db, flagged)
    move(db, case, S.REVIEWED, OP)


def test_case_manager_has_a_next_step_for_every_state():
    assert set(PLAN) == set(S)


def test_case_manager_says_what_it_waits_for(db, ram_pal):
    assert next_step(ram_pal).pitch_step == "Prepare"
    to_consent(db, ram_pal)
    assert next_step(ram_pal).waits_for == "heirs"
    assert any("must be approved" in r for r in blocked_by(db, ram_pal))
    give_consents(db, ram_pal)
    assert blocked_by(db, ram_pal) == []


@pytest.mark.parametrize("state", [S.AWAITING_APPROVAL, S.CONSENT_PENDING, S.SETTLEMENT_CONSENT, S.BLOCKED_MISMATCH])
def test_anything_the_family_must_agree_to_waits_for_them(state):
    assert PLAN[state].waits_for in {"family", "heirs"}


def says(db, case, key, status, token, sha="A", kind="application"):
    add(db, Consent(case_id=case.id, person_id=person(db, key).id, draft_kind=kind, doc_sha256=sha,
                    token=token, status=status))


def only_reason(db, case, dst):
    with pytest.raises(MoveRefused) as e:
        move(db, case, dst, OP)
    return e.value.reasons


def test_changing_an_objection_to_approved_does_not_unlock_filing(db, ram_pal):
    """Family pressure: only mediation can close an objection."""
    everything_to_file(db, ram_pal)
    says(db, ram_pal, "pooja", "objected", "t1")
    says(db, ram_pal, "pooja", "approved", "t2")
    assert only_reason(db, ram_pal, S.FILED) == [f"person {person(db, 'pooja').id} has objected"]


def test_same_at_approval_with_a_new_draft(db, ram_pal):
    to_approval(db, ram_pal)
    says(db, ram_pal, "pooja", "objected", "t1")
    add(db, Draft(case_id=ram_pal.id, kind="application", content_sha256="B"))
    assert only_reason(db, ram_pal, S.PREPARING) == [f"person {person(db, 'pooja').id} has objected"]


def test_same_when_starting_consent(db, ram_pal):
    checks_ran(db, ram_pal)
    add(db, Draft(case_id=ram_pal.id, kind="application", content_sha256="A"))
    says(db, ram_pal, "pooja", "objected", "t1")
    assert only_reason(db, ram_pal, S.CONSENT_PENDING) == [f"person {person(db, 'pooja').id} has objected"]


def test_same_for_a_settlement(db, family):
    case, *_ = run_family(db, FamilyFile.model_validate(family("what_if_spoken_split")))
    case.settlement_option = "equal split"
    add(db, case, Draft(case_id=case.id, kind="settlement", content_sha256="S"))
    move(db, case, S.SETTLEMENT_DRAFT, OP)
    move(db, case, S.SETTLEMENT_CONSENT, OP)
    says(db, case, "pooja", "objected", "t1", "S", "settlement")
    give_consents(db, case, sha="S", kind="settlement")
    assert only_reason(db, case, S.REGISTRATION) == [f"person {person(db, 'pooja').id} has objected"]


def test_no_way_out_of_mediation_before_it_ends(db, family):
    case, *_ = run_family(db, FamilyFile.model_validate(family("what_if_sunita_objects")))
    refused(db, case, S.SETTLEMENT_OPTIONS, "has not ended")
    refused(db, case, S.REFERRED_LAWYER, "has not ended")


def test_an_old_database_gets_the_new_columns(tmp_path):
    """B35: a khata.db made by V3 crashed V7 with a 500."""
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE cases (id INTEGER PRIMARY KEY, title VARCHAR NOT NULL, state VARCHAR NOT NULL, operator_id VARCHAR NOT NULL)")
    old.execute("INSERT INTO cases (title, state, operator_id) VALUES ('old case', 'CREATED', 'anita')")
    old.commit()
    old.close()
    with Session(open_db(f"sqlite:///{path}")) as db:
        case = db.exec(select(Case)).one()
        assert case.title == "old case" and case.archived is False and case.clock_skip_days == 0
