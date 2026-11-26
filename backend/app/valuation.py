"""Land value range with a confidence score and a printed reason for every point."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from statistics import median, median_low

import numpy as np
import yaml

CONFIG_FILE = Path(__file__).resolve().parent.parent / "config" / "valuation.yaml"


def load_config() -> dict:
    return yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Plot:
    village: str
    area_ha: float
    irrigated: bool
    road_access: bool


@dataclass(frozen=True)
class SaleRow:
    village: str
    date: date
    area_ha: float
    price: float
    irrigated: bool
    road_access: bool


@dataclass(frozen=True)
class Comparable:
    price_per_ha: float  # already adjusted to the plot
    age_years: float
    similarity: int  # 0, 1 or 2


@dataclass(frozen=True)
class ValuationResult:
    base: int
    middle_price_per_ha: int | None  # of the adjusted sales
    low: int
    high: int
    n: int
    base_only: bool  # too few sales for a range
    weight: float
    points: int
    label: str
    reasons: list[str]
    pledgeable: bool
    lendable_once_pledgeable: int
    notes: list[str]


def _multiplier(irrigated: bool, road: bool, cfg: dict) -> float:
    m = cfg["multipliers"]
    return (m["irrigated"] if irrigated else 1.0) * (m["road_access"] if road else 1.0)


def pick_comparables(
    plot: Plot, sales: list[SaleRow], neighbours: set[str], as_of: date, cfg: dict
) -> list[Comparable]:
    out = []
    for s in sales:
        age = (as_of - s.date).days / 365.25
        near = s.village == plot.village or s.village in neighbours
        if not near or not 0 <= age <= cfg["comparable_years"]:
            continue
        if s.area_ha <= 0 or s.price <= 0:
            raise ValueError(f"bad sale row: {s}")
        adjust = _multiplier(plot.irrigated, plot.road_access, cfg) / _multiplier(s.irrigated, s.road_access, cfg)
        similarity = int(s.village == plot.village) + int(s.irrigated == plot.irrigated)
        out.append(Comparable(s.price / s.area_ha * adjust, age, similarity))
    return out


RECORD_POINTS = {"conflict": 0, "minor": 1, "agree": 2}


def confidence(comps: list[Comparable], record_quality: str) -> tuple[int, list[str]]:
    n = len(comps)
    reasons, total = [], 0

    def add(points: int, text: str) -> None:
        nonlocal total
        total += points
        reasons.append(f"{points}/2  {text}")

    add(0 if n < 3 else 1 if n <= 5 else 2, f"Comparable sales: {n}")
    if n == 0:
        add(0, "Recency: no sales")
        add(0, "Spread: no sales")
        add(0, "Similarity: no sales")
    else:
        age = median(c.age_years for c in comps)
        add(2 if age < 2 else 1 if age <= 3 else 0, f"Recency: middle sale is {age:.1f} years old")
        if n == 1:
            add(0, "Spread: one sale can't show a spread")
        else:
            prices = np.array([c.price_per_ha for c in comps])
            cv = float(np.std(prices, ddof=0) / np.mean(prices))  # population std, see C7
            add(2 if cv < 0.15 else 1 if cv <= 0.30 else 0, f"Spread: prices differ by {cv:.1%}")
        similar = median_low(c.similarity for c in comps)
        add(similar, f"Similarity: {['other village and land type', 'other village or land type', 'same village and land type'][similar]}")
    words = {"conflict": "area conflict open", "minor": "minor flag", "agree": "records agree"}
    add(RECORD_POINTS[record_quality], f"Record quality: {words[record_quality]}")
    return total, reasons


def label_for(points: int) -> str:
    return "Low" if points <= 3 else "Medium" if points <= 6 else "High"


def value_land(
    area_ha: float,
    circle_rate: float,
    comps: list[Comparable],
    record_quality: str,
    mutation_complete: bool,
    cfg: dict,
) -> ValuationResult:
    if area_ha <= 0 or circle_rate <= 0:
        raise ValueError("area and circle rate must be above 0")
    n = len(comps)
    base = circle_rate * area_ha
    weight = n / (n + cfg["evidence_constant"])
    points, reasons = confidence(comps, record_quality)
    notes = []
    if n < cfg["min_comparables"]:
        low = high = base
        label = "Low"  # never "High" on two sales, whatever the points say
        notes.append("Not enough sales data: showing the circle-rate value only")
    else:
        p25, p75 = np.percentile([c.price_per_ha for c in comps], [25, 75]) * area_ha
        low = min(base, float(p25))
        high = base + weight * (float(p75) - base)
        label = label_for(points)
    if not mutation_complete:
        notes.append("Mutation pending: not pledgeable yet")
    notes.append("Helps the bank's valuer; not a certificate")
    middle = round(median(c.price_per_ha for c in comps)) if comps else None
    return ValuationResult(
        base=round(base), middle_price_per_ha=middle, low=round(low), high=round(high), n=n, base_only=n < cfg["min_comparables"], weight=weight, points=points, label=label,
        reasons=reasons, pledgeable=mutation_complete, lendable_once_pledgeable=round(low * cfg["ltv"]), notes=notes,
    )
