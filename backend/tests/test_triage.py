import itertools

import pytest

from app.triage import ALL_QUESTIONS, TIER_IF_YES, triage

NO = dict.fromkeys(ALL_QUESTIONS, False)


def test_all_no_is_tier_1():
    r = triage(NO)
    assert (r.tier, r.reasons, r.flags) == (1, [], [])


@pytest.mark.parametrize("key, tier", TIER_IF_YES.items())
def test_each_yes_alone(key, tier):
    r = triage(NO | {key: True})
    assert r.tier == tier and r.reasons == [key]


def test_every_combination_takes_the_most_severe():
    for values in itertools.product([False, True], repeat=len(ALL_QUESTIONS)):
        answers = dict(zip(ALL_QUESTIONS, values))
        expected = max([TIER_IF_YES[k] for k, v in answers.items() if v], default=1)
        assert triage(answers).tier == expected


def test_flags_survive_a_more_severe_answer():
    assert triage(NO | {"will": True, "second_marriage_or_adoption": True}).flags == ["lawyer_check"]


@pytest.mark.parametrize("bad", [{}, {"will": False}, NO | {"wil": True}, NO | {"will": "no"}, NO | {"will": None}])
def test_bad_answers_are_refused(bad):
    with pytest.raises(ValueError):
        triage(bad)
