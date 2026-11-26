import json

import pytest
from pydantic import ValidationError
from sqlmodel import select

from app.cases import create_case, preview_shares, run_family, save_family, save_triage, save_typed_record
from app.cli import main, rupees
from app.models import Document, Extraction, Mismatch, Person, State as S, TriageAnswer
from app.schemas import FamilyFile
from app.state_machine import MoveRefused

OP = "operator:test"


def run(db, data):
    return run_family(db, FamilyFile.model_validate(data))


@pytest.mark.parametrize("name, tier, state", [
    ("ram_pal", 1, S.PREPARING), ("what_if_spoken_split", 2, S.SETTLEMENT_OPTIONS),
    ("what_if_sunita_objects", 3, S.REFERRED_MEDIATION), ("what_if_will_appears", 4, S.REFERRED_LAWYER),
    ("what_if_area_differs_from_map", 1, S.PREPARING), ("married_daughter_only", 1, S.PREPARING),
])
def test_each_family_goes_to_its_place(db, family, name, tier, state):
    case, shares, tri, value = run(db, family(name))
    assert (tri.tier, case.state, shares.status) == (tier, state, "ok") and value.low <= value.high


def test_woman_holder_goes_to_a_lawyer_even_when_all_answers_are_no(db, family):
    f = family()
    f["holder"]["gender"] = "female"
    case, shares, *_ = run(db, f)
    assert shares.lines == [] and case.state == S.REFERRED_LAWYER


def test_missing_fact_stops_before_triage(db, family):
    f = family()
    del f["people"][4]["married"]
    case, shares, tri, _ = run(db, f)
    assert shares.status == "incomplete" and tri is None and case.state == S.REVIEWED


def test_triage_refused_before_share_preview(db, family):
    f = FamilyFile.model_validate(family())
    case = create_case(db, "x", OP)
    save_typed_record(db, case, f.record, OP)
    save_family(db, case, f.holder, f.people, OP)
    with pytest.raises(MoveRefused, match="share preview"):
        save_triage(db, case, f.triage, OP)
    assert db.exec(select(TriageAnswer)).all() == []


def test_changing_the_family_throws_away_old_shares(db, family):
    f = FamilyFile.model_validate(family())
    case = create_case(db, "x", OP)
    save_typed_record(db, case, f.record, OP)
    save_family(db, case, f.holder, f.people, OP)
    preview_shares(db, case, OP)
    save_family(db, case, f.holder, f.people[:2], OP)
    assert case.share_status is None
    assert len(preview_shares(db, case, OP).lines) == 2


def test_a_bad_family_leaves_the_old_one_untouched(db, family):
    f = FamilyFile.model_validate(family())
    case = create_case(db, "x", OP)
    save_typed_record(db, case, f.record, OP)
    save_family(db, case, f.holder, f.people, OP)
    bad = [p.model_copy(update={"of": "ghost"}) for p in f.people[:2]]
    with pytest.raises(ValueError):
        save_family(db, case, f.holder, bad, OP)
    db.commit()
    assert len(db.exec(select(Person)).all()) == 5


def test_family_is_locked_after_triage(db, family):
    f = FamilyFile.model_validate(family())
    case, *_ = run(db, family())
    with pytest.raises(MoveRefused):
        save_family(db, case, f.holder, f.people, OP)


def test_typed_record_is_stored_as_confirmed(db, family):
    run(db, family())
    rows = {e.field: e for e in db.exec(select(Extraction))}
    assert rows["plots[1].khasra_no"].final_value == "113/2"
    assert all(e.confirmed_by for e in rows.values())


def test_area_that_does_not_add_up_lowers_confidence(db, family):
    f = family()
    good = run(db, f)[3].points
    f["record"]["total_area_ha"] = "0.9000"
    assert run(db, f)[3].points == good - 2


def set_path(data, path, value):
    *head, last = path
    for k in head:
        data = data[k]
    data[last] = value


@pytest.mark.parametrize("path, value", [
    (("holder", "gender"), "man"),
    (("holder", "gender"), "Female"),
    (("holder", "owner_index"), 5),
    (("holder", "owner_index"), -1),
    (("record", "owners", 0, "share"), "1/0"),
    (("record", "owners", 0, "share"), "half"),
    (("record", "owners", 0, "share"), "3/2"),
    (("record", "owners", 0, "name"), ""),
    (("record", "owners", 0, "name"), "   "),
    (("record", "khata_no"), ""),
    (("record", "plots", 0, "area_ha"), "0"),
    (("record", "plots", 0, "area_ha"), "NaN"),
    (("record", "plots", 0, "khasra_no"), "11 2"),
    (("people", 0, "relation"), "cousin"),
    (("people", 0, "name_hi"), ""),
    (("people", 0, "remaried"), True),
    (("triage", "will"), "no"),
    (("triage", "will"), 0),
    (("triage", "wil"), False),
    (("record", "plots", 1, "khasra_no"), "112"),
])
def test_mistakes_in_the_file_are_refused(family, path, value):
    f = family()
    set_path(f, path, value)
    with pytest.raises(ValidationError):
        FamilyFile.model_validate(f)


def test_cli_prints_the_answer(tmp_path, family, capsys):
    p = tmp_path / "f.json"
    p.write_text(json.dumps(family()), encoding="utf-8")
    assert main(["run-case", str(p)]) == 0
    out = capsys.readouterr().out
    for piece in ("Tier 1", "1/4", "Default under UP Revenue Code, 2006, s.108(2)(a), not a ruling", "legal aid", "outdated", "Surat", "Not enough sales data", "NEXT"):
        assert piece in out


@pytest.mark.parametrize("change", [
    lambda f: f["triage"].pop("will"),
    lambda f: f["record"].update(village="nowhere"),
    lambda f: f["people"].append(f["people"][0]),
    lambda f: f["holder"].update(gender="man"),
])
def test_cli_explains_mistakes_without_a_traceback(tmp_path, family, capsys, change):
    f = family()
    change(f)
    p = tmp_path / "f.json"
    p.write_text(json.dumps(f), encoding="utf-8")
    assert main(["run-case", str(p)]) in (1, 2)
    captured = capsys.readouterr()
    assert captured.err.strip() and captured.out == ""


def test_cli_missing_or_broken_file(tmp_path, capsys):
    assert main(["run-case", str(tmp_path / "nope.json")]) == 2
    (tmp_path / "b.json").write_text("{")
    assert main(["run-case", str(tmp_path / "b.json")]) == 2


@pytest.mark.parametrize("n, text", [(0, "₹0"), (999, "₹999"), (1000, "₹1,000"), (100000, "₹1,00,000"), (12345678, "₹1,23,45,678")])
def test_rupees(n, text):
    assert rupees(n) == text


def test_record_is_locked_after_it_is_saved(db, family):
    case, *_ = run(db, family())
    with pytest.raises(MoveRefused):
        save_typed_record(db, case, FamilyFile.model_validate(family()).record, OP)
    assert len(db.exec(select(Document)).all()) == 1


def test_only_the_holders_part_of_the_land_is_valued(db, family):
    f = family()
    whole = run(db, f)[3].base
    f["record"]["owners"][0]["share"] = "1/2"
    f["record"]["owners"].append({"name": "रामलाल", "father_name": "शिवपाल", "share": "1/2"})
    assert run(db, f)[3].base == whole / 2


def test_pitch_page_8_ram_pal(db, family):
    """The family, shares, tier and value exactly as the pitch tells the story."""
    case, shares, tri, value = run(db, family())
    assert {x.key: str(x.share) for x in shares.lines} == {
        "shanti": "1/4", "mahesh": "1/4", "suresh": "1/4", "pooja": "1/4", "sunita": "0"}
    assert tri.tier == 1 and case.holder_died_on.year == 2019
    assert (value.n, value.label, value.low, value.high) == (2, "Low", 800_000, 800_000)
    assert not value.pledgeable


def test_pitch_page_7_example(db, family):
    f = family("married_daughter_only")
    assert (f["land"]["irrigated"], f["land"]["road_distance_m"]) == (True, 200)
    value = run(db, f)[3]
    assert (value.n, value.label) == (4, "Medium") and value.low < value.high


def test_pitch_page_4_five_questions_and_any_yes_leaves_tier_1(db, family):
    from app.triage import ALL_QUESTIONS, QUESTIONS, triage
    assert list(QUESTIONS) == ["will", "second_marriage_or_adoption", "informal_sale", "objection", "informal_split"]
    no = dict.fromkeys(ALL_QUESTIONS, False)
    assert all(triage(no | {q: True}).tier > 1 for q in ALL_QUESTIONS)


def test_pitch_page_8_map_difference_continues(db, family):
    case, *_ = run(db, family("what_if_area_differs_from_map"))
    note = db.exec(select(Mismatch).where(Mismatch.case_id == case.id)).one()
    assert "survey office" in note.fix and not note.blocking and case.state == S.PREPARING


def test_locals_prices_are_shown_but_never_used(db, family):
    f = family("married_daughter_only")
    before = run(db, f)[3]
    f["land"]["local_prices_per_ha"] = [99_000_000]
    assert run(db, f)[3] == before


def test_map_difference_lowers_record_quality(db, family):
    f = family("what_if_area_differs_from_map")
    doubtful = run(db, f)[3].points
    f["land"]["area_differs_from_map"] = False
    assert run(db, f)[3].points == doubtful + 2


def test_far_from_the_road_is_worth_less(db, family):
    f = family("married_daughter_only")
    near = run(db, f)[3].high
    f["land"]["road_distance_m"] = 501
    assert run(db, f)[3].high < near
    f["land"]["road_distance_m"] = 500
    assert run(db, f)[3].high == near
