from fractions import Fraction as F

import pytest

from app.shares import Holder, Relative as R, compute_shares, load_rules

RULES = load_rules()
MAN = Holder("male")


def run(*people, holder=MAN):
    return compute_shares(holder, list(people), RULES)


def shares(*people):
    r = run(*people)
    assert r.status == "ok", r.problems
    return {line.key: line.share for line in r.lines}


def line(key, *people):
    return next(x for x in run(*people).lines if x.key == key)


widow = R("widow", "wife")
son1, son2 = R("son1", "son"), R("son2", "son")
girl = R("girl", "daughter", married=False)
bride = R("bride", "daughter", married=True)
mother, father = R("mother", "mother"), R("father", "father")
brother = R("brother", "brother")


def test_widow_only():
    assert shares(widow) == {"widow": 1}


def test_sons_only():
    assert shares(son1, son2) == {"son1": F(1, 2), "son2": F(1, 2)}


def test_mixed_family():
    assert shares(widow, son1, son2, girl, bride) == {
        "widow": F(1, 4), "son1": F(1, 4), "son2": F(1, 4), "girl": F(1, 4), "bride": 0}


def test_no_widow():
    assert shares(son1, girl) == {"son1": F(1, 2), "girl": F(1, 2)}


def test_thirds_are_exact():
    s = shares(widow, son1, son2)
    assert set(s.values()) == {F(1, 3)} and sum(s.values()) == 1


def test_married_daughter_only():
    assert shares(bride) == {"bride": 1}
    assert line("bride", bride).section == "s.108(2)(c)"


def test_parents_come_before_married_daughter():
    assert shares(mother, father, bride) == {"mother": F(1, 2), "father": F(1, 2), "bride": 0}


def test_children_come_before_parents():
    assert shares(son1, mother) == {"son1": 1, "mother": 0}


def test_brother_and_unmarried_sister():
    sister, married_sister = R("s", "sister", married=False), R("ms", "sister", married=True)
    assert shares(brother, sister, married_sister) == {"brother": F(1, 2), "s": F(1, 2), "ms": 0}


def test_two_widows_share_one_unit():
    assert shares(widow, R("widow2", "wife"), son1, son2) == {
        "widow": F(1, 6), "widow2": F(1, 6), "son1": F(1, 3), "son2": F(1, 3)}


def test_remarried_widow_gets_nothing_and_is_told_why():
    people = R("widow", "wife", remarried=True), son1, son2
    assert shares(*people) == {"widow": 0, "son1": F(1, 2), "son2": F(1, 2)}
    assert line("widow", *people).section == "s.108(1)(iv)" and line("widow", *people).must_inform


def test_one_of_two_widows_remarried():
    assert shares(widow, R("w2", "wife", remarried=True), son1) == {"widow": F(1, 2), "w2": 0, "son1": F(1, 2)}


def test_remarried_mother_is_skipped():
    assert shares(R("mother", "mother", remarried=True), bride) == {"mother": 0, "bride": 1}


def test_excluded_daughter_has_a_reason_and_must_be_informed():
    x = line("bride", son1, bride)
    assert x.share == 0 and x.must_inform and "s.108(2)(a)" in x.reason


def test_every_winner_has_rule_section_and_disclaimer():
    r = run(widow, son1, girl, bride)
    assert all(x.rule_id and x.section for x in r.lines if x.share)
    assert "not a ruling" in r.disclaimer and r.rule_version == "up_v1"


def test_s109_flag_only_for_women_who_inherit():
    r = {x.key: x.flags for x in run(widow, son1, girl, bride).lines}
    assert r["widow"] == r["girl"] == ("may_end_s109",)
    assert r["son1"] == r["bride"] == ()


def test_grandson_of_a_living_son_gets_nothing():
    assert shares(son1, R("g", "grandson", of="son1")) == {"son1": 1, "g": 0}


dead_son = R("dead", "son", alive=False, predeceased=True)


@pytest.mark.parametrize("who", ["grandson", "granddaughter", "sons_widow"])
def test_family_of_a_dead_son_needs_a_lawyer(who):
    assert run(widow, dead_son, R("x", who, of="dead")).status == "needs_lawyer"


def test_great_grandchild_through_two_dead_men_needs_a_lawyer():
    dead_grandson = R("dg", "grandson", alive=False, predeceased=True, of="dead")
    assert run(widow, dead_son, dead_grandson, R("gg", "great_grandchild", of="dg")).status == "needs_lawyer"


def test_dead_son_without_family_is_ignored():
    assert shares(widow, dead_son) == {"widow": 1}


def test_heir_who_died_after_the_holder_needs_a_lawyer():
    assert run(widow, R("s", "son", alive=False, predeceased=False)).status == "needs_lawyer"


def test_family_of_a_dead_brother_needs_a_lawyer_only_when_brothers_inherit():
    people = R("db", "brother", alive=False, predeceased=True), R("n", "brothers_son", of="db")
    assert run(brother, *people).status == "needs_lawyer"
    assert shares(son1, *people) == {"son1": 1, "n": 0}


def test_woman_holder_needs_a_lawyer():
    assert run(son1, holder=Holder("female")).status == "needs_lawyer"


def test_nobody_known_needs_a_lawyer():
    assert run(R("s", "sister", married=True)).status == "needs_lawyer"
    assert run().status == "needs_lawyer"


def test_missing_facts_are_asked_for_not_guessed():
    assert "married" in run(R("d", "daughter")).problems[0]
    assert run(R("s", "son", alive=False)).status == "incomplete"
    assert run(son1, R("g", "grandson")).status == "incomplete"
    assert run(son1, holder=Holder(None)).status == "incomplete"


@pytest.mark.parametrize("people", [
    [son1, R("son1", "son")],
    [R("x", "uncle")],
    [R("g", "grandson", of="ghost")],
    [R("a", "grandson", of="b"), R("b", "grandson", of="a")],
])
def test_impossible_families_are_errors(people):
    with pytest.raises(ValueError):
        run(*people)


def test_living_holder_is_an_error():
    with pytest.raises(ValueError):
        run(son1, holder=Holder("male", alive=True))


@pytest.mark.parametrize("gender", ["Female", "man", "", "m"])
def test_unknown_gender_is_never_treated_as_male(gender):
    with pytest.raises(ValueError):
        run(son1, holder=Holder(gender))


def test_reason_never_calls_a_dead_relative_alive():
    people = son1, R("db", "brother", alive=False, predeceased=True), R("n", "brothers_son", of="db")
    assert "alive" not in line("n", *people).reason
    assert "son1 is alive" in line("g", son1, R("g", "grandson", of="son1")).reason
