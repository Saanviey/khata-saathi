from dataclasses import replace
from datetime import date

import pytest

from app.valuation import Comparable, Plot, SaleRow, confidence, label_for, load_config, pick_comparables, value_land

CFG = load_config()
NOW = date(2026, 11, 25)


def comps(*lakh_per_ha, age=1.0, similarity=2):
    return [Comparable(x * 100_000, age, similarity) for x in lakh_per_ha]


def test_worked_example():
    v = value_land(0.8, 1_000_000, comps(11.0, 12.5, 13.0, 14.0), "minor", False, CFG)
    assert v.base == 800_000
    assert v.weight == pytest.approx(4 / 9)
    assert v.low == 800_000
    assert v.high == 915_556  # 9.16 lakh
    assert (v.points, v.label) == (8, "High")
    assert "8.6%" in " ".join(v.reasons)  # population std, not sample (9.9%)
    assert not v.pledgeable and "Mutation pending: not pledgeable yet" in v.notes
    assert v.lendable_once_pledgeable == 480_000


def test_low_never_above_high():
    for prices in [(1, 2, 3), (9, 10, 11), (30, 40, 50), (1, 1, 100), (5, 10, 15, 20, 25, 30)]:
        v = value_land(0.8, 1_000_000, comps(*prices), "agree", True, CFG)
        assert v.low <= v.high


def test_cheap_sales_pull_the_low_end_down():
    assert value_land(1, 1_000_000, comps(6, 7, 8), "agree", True, CFG).low == 650_000


@pytest.mark.parametrize("n", [0, 1, 2])
def test_thin_data_shows_base_only_and_is_never_high(n):
    v = value_land(1, 1_000_000, comps(*[20] * n), "agree", True, CFG)
    assert v.low == v.high == v.base and v.label == "Low"
    assert any("Not enough sales data" in x for x in v.notes)


def test_more_sales_move_the_high_end_further():
    highs = [value_land(1, 1_000_000, comps(*[20] * n), "agree", True, CFG).high for n in (3, 5, 10, 20)]
    assert highs == sorted(highs) and highs[-1] < 2_000_000


@pytest.mark.parametrize("n, pts", [(2, 0), (3, 1), (5, 1), (6, 2)])
def test_count_points(n, pts):
    assert confidence(comps(*[10] * n), "agree")[1][0].startswith(f"{pts}/2")


@pytest.mark.parametrize("age, pts", [(1.9, 2), (2.0, 1), (3.0, 1), (3.1, 0)])
def test_recency_points(age, pts):
    assert confidence(comps(10, 10, 10, age=age), "agree")[1][1].startswith(f"{pts}/2")


@pytest.mark.parametrize("prices, pts", [((10, 10, 10), 2), ((8, 10, 12.5), 1), ((4, 10, 16), 0)])
def test_spread_points(prices, pts):
    assert confidence(comps(*prices), "agree")[1][2].startswith(f"{pts}/2")


@pytest.mark.parametrize("points, label", [(0, "Low"), (3, "Low"), (4, "Medium"), (6, "Medium"), (7, "High"), (10, "High")])
def test_labels(points, label):
    assert label_for(points) == label


PLOT = Plot("A", 0.8, irrigated=True, road_access=True)
SALE = SaleRow("A", date(2026, 1, 1), 1.0, 1_000_000, irrigated=True, road_access=True)


def picked(*sales):
    return pick_comparables(PLOT, list(sales), {"B"}, NOW, CFG)


def test_picks_only_near_and_recent_sales():
    assert len(picked(SALE, replace(SALE, village="B"))) == 2
    assert picked(replace(SALE, village="C")) == []
    assert picked(replace(SALE, date=date(2023, 11, 1))) == []
    assert picked(replace(SALE, date=date(2027, 1, 1))) == []  # in the future


def test_adjusts_towards_the_plot():
    assert picked(SALE)[0].price_per_ha == pytest.approx(1_000_000)
    assert picked(replace(SALE, irrigated=False))[0].price_per_ha == pytest.approx(1_150_000)
    assert picked(replace(SALE, road_access=False))[0].price_per_ha == pytest.approx(1_100_000)


def test_similarity():
    assert picked(SALE)[0].similarity == 2
    assert picked(replace(SALE, village="B"))[0].similarity == 1
    assert picked(replace(SALE, village="B", irrigated=False))[0].similarity == 0


@pytest.mark.parametrize("area, rate", [(0, 1), (-1, 1), (1, 0)])
def test_bad_numbers_are_refused(area, rate):
    with pytest.raises(ValueError):
        value_land(area, rate, [], "agree", True, CFG)


def test_zero_area_sale_is_refused():
    with pytest.raises(ValueError):
        picked(replace(SALE, area_ha=0))


@pytest.mark.parametrize("n, base_only", [(0, True), (2, True), (3, False)])
def test_base_only_under_three_sales(n, base_only):
    assert value_land(1, 1_000_000, comps(*[20] * n), "agree", True, CFG).base_only is base_only
