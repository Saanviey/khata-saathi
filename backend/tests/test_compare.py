import pytest

from app.extract.compare import compare, judge, tidy
from app.extract.schema import EMPTY, ReadKhatauni as K, ReadOwner as O, ReadPlot as P


def paper(plots=(("112", "0.3500"), ("113/2", "0.2500"), ("208", "0.2000")), owners=(("रामपाल", "शिवपाल", "1/1"),), **k):
    base = dict(village="कल्पितपुर", khata_no="00147", total_area_ha="0.8000", remarks="सिंचित भूमि")
    return K(owners=[O(name=n, father_name=f, share=s) for n, f, s in owners],
             plots=[P(khasra_no=n, area_ha=a) for n, a in plots], **(base | k))


def by_field(a, b):
    return {r.field: r for r in compare(a, b)}


def flagged(a, b):
    return {r.field for r in compare(a, b) if r.flagged}


def test_full_agreement_flags_nothing():
    r = by_field(paper(), paper())
    assert flagged(paper(), paper()) == set() and r["plots[1].khasra_no"].value == "113/2"


def test_pitch_page_8_only_the_area_is_flagged():
    other = paper(plots=(("112", "0.8500"), ("113/2", "0.2500"), ("208", "0.2000")))
    r = by_field(paper(), other)
    assert flagged(paper(), other) == {"plots[0].area_ha"}
    assert (r["plots[0].area_ha"].a, r["plots[0].area_ha"].b, r["plots[0].area_ha"].value) == ("0.3500", "0.8500", None)


def test_a_missed_row_does_not_shift_the_others():
    missing = paper(plots=(("112", "0.3500"), ("208", "0.2000")))
    assert flagged(paper(), missing) == {"plots[1].khasra_no", "plots[1].area_ha"}


def test_rows_in_another_order_still_match():
    assert flagged(paper(), paper(plots=(("208", "0.2000"), ("112", "0.3500"), ("113/2", "0.2500")))) == set()


def test_an_extra_row_is_flagged():
    extra = paper(plots=(("112", "0.3500"), ("113/2", "0.2500"), ("208", "0.2000"), ("999", "0.1000")))
    assert flagged(paper(), extra) >= {"plots[3].khasra_no", "plots[3].area_ha"}


def test_wrong_khasra_with_the_right_area_is_never_accepted():
    """112 read as 2: the two rows don't match, so a person sees both."""
    other = paper(plots=(("2", "0.3500"), ("113/2", "0.2500"), ("208", "0.2000")))
    assert {"plots[0].khasra_no", "plots[3].khasra_no"} <= flagged(paper(), other)


def test_owners_are_matched_by_name_not_position():
    a = paper(owners=(("हरिराम", "गोपाल", "1/2"), ("विजयपाल", "गोपाल", "1/2")))
    b = paper(owners=(("विजयपाल", "गोपाल", "1/2"), ("हरिराम", "गोपाल", "1/2")))
    assert flagged(a, b) == set()


@pytest.mark.parametrize("a, b", [("शिवपाल", "रिवपाल"), ("रामपाल", "राम पाल"), ("चन्द्रपाल", "चन्दरपाल")])
def test_almost_the_same_name_is_still_flagged(a, b):
    assert judge("owners[0].name", a, b).flagged


def test_one_reader_alone_is_never_enough():
    assert all(r.flagged and r.value is None for r in compare(paper(), EMPTY))
    assert all(r.flagged for r in compare(EMPTY, paper()))


def test_nothing_read_still_asks_for_the_basics():
    fields = {r.field for r in compare(EMPTY, EMPTY)}
    assert {"village", "khata_no", "owners[0].name", "plots[0].khasra_no", "plots[0].area_ha"} <= fields


AREAS = {"total_area_ha", "plots[0].area_ha", "plots[1].area_ha", "plots[2].area_ha"}


def test_when_areas_do_not_add_up_every_area_is_flagged():
    assert flagged(paper(total_area_ha="0.9000"), paper(total_area_ha="0.9000")) == AREAS


def test_both_readers_making_the_same_mistake_is_caught_by_the_total():
    """Really happened: Groq and Tesseract both read 0.3500 as 0.8500."""
    wrong = paper(plots=(("112", "0.8500"), ("113/2", "0.2500"), ("208", "0.2000")))
    r = by_field(wrong, wrong)
    assert flagged(wrong, wrong) == AREAS and r["plots[0].area_ha"].value is None


@pytest.mark.parametrize("plots", [(("112", "0.0000"),), (("112", "abc"),), (("11x", "0.3500"),)])
def test_agreed_nonsense_is_flagged(plots):
    k = paper(plots=plots, total_area_ha=None)
    assert any(f.startswith("plots[0]") for f in flagged(k, k))


def test_same_plot_number_twice_is_flagged():
    k = paper(plots=(("112", "0.3500"), ("112", "0.2500")), total_area_ha=None)
    assert {"plots[0].khasra_no", "plots[1].khasra_no"} <= flagged(k, k)


@pytest.mark.parametrize("share", ["0/1", "1/0", "half", "1"])
def test_odd_shares_are_flagged(share):
    k = paper(owners=(("रामपाल", "शिवपाल", share),))
    assert "owners[0].share" in flagged(k, k)


@pytest.mark.parametrize("field, a, b", [
    ("village", "कल्पित  पुर ", "कल्पित पुर"), ("plots[0].khasra_no", "११२", "112"), ("plots[0].area_ha", "0.35", "0.3500"),
    ("owners[0].name", "लक्ष्‍मण", "लक्ष्मण"),
])
def test_differences_that_mean_nothing(field, a, b):
    assert tidy(a, field) == tidy(b, field) and not judge(field, a, b).flagged


def test_every_field_has_a_score():
    assert all(0 <= r.score <= 100 for r in compare(paper(), EMPTY) + compare(paper(), paper()))
