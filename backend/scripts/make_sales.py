"""Invent 36 land sales in 3 invented villages. Same seed, same file every time."""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "data"
VILLAGES = {  # name: (circle rate per ha, neighbours)
    "कल्पितपुर": (1_000_000, ["नमूनापुर"]),
    "नमूनापुर": (900_000, ["कल्पितपुर"]),
    "मिसालगंज": (1_400_000, []),
}
# Recent sales are chosen by hand so the demo matches the pitch:
# Ram Pal's village has 2 (page 8: "2 sales -> confidence Low"),
# the other has 4 in 2023-26 (page 7: "Medium, 4 sales, 2023-26, same village").
RECENT = [  # village, date, area, price per ha for an irrigated plot on a road, irrigated, road
    ("कल्पितपुर", date(2025, 2, 11), 0.5, 1_150_000, True, False),
    ("कल्पितपुर", date(2026, 4, 3), 0.7, 1_250_000, True, True),
    ("मिसालगंज", date(2023, 12, 12), 0.6, 1_300_000, False, True),
    ("मिसालगंज", date(2024, 5, 20), 0.9, 1_600_000, True, True),
    ("मिसालगंज", date(2024, 10, 8), 0.4, 1_900_000, False, False),
    ("मिसालगंज", date(2026, 3, 15), 0.8, 2_100_000, True, False),
]


def multiplier(irrigated: bool, road: bool) -> float:
    return (1.15 if irrigated else 1) * (1.10 if road else 1)


def row(village, day, area, price, irrigated, road) -> list:
    yes = {True: "yes", False: "no"}
    return [village, day.isoformat(), area, int(round(price, -3)), yes[irrigated], yes[road]]


def main() -> None:
    rng = random.Random(2026)
    DATA.mkdir(exist_ok=True)
    with (DATA / "circle_rates.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["village", "rate_per_ha", "neighbours"])
        w.writerows([v, rate, ";".join(near)] for v, (rate, near) in VILLAGES.items())
    rows = []
    for village, (rate, _) in VILLAGES.items():
        for _ in range(10):  # too old to count
            irrigated, road = rng.random() < 0.6, rng.random() < 0.5
            day = date(2020, 1, 1) + timedelta(days=rng.randrange(0, 1000))
            area = round(rng.uniform(0.2, 1.6), 2)
            rows.append(row(village, day, area, rate * rng.uniform(0.8, 1.0) * multiplier(irrigated, road) * area, irrigated, road))
    for village, day, area, per_ha, irrigated, road in RECENT:
        price = per_ha * multiplier(irrigated, road) / multiplier(True, True) * area
        rows.append(row(village, day, area, price, irrigated, road))
    with (DATA / "sales.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["village", "date", "area_ha", "price", "irrigated", "road_access"])
        w.writerows(sorted(rows, key=lambda r: (r[0], r[1])))
    print(f"{len(rows)} sales written to {DATA / 'sales.csv'}")


if __name__ == "__main__":
    main()
