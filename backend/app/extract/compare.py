"""Two readings -> one list of fields, each with a score. Agree: filled in. Anything else: a person decides.

Stricter than the spec on purpose: names must match exactly too. A 90%-similar name is still another name.
"""

import re
import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz

from app.extract.schema import ReadKhatauni

DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
REQUIRED = ["village", "khata_no", "owners[0].name", "owners[0].father_name", "owners[0].share",
            "plots[0].khasra_no", "plots[0].area_ha"]
OPTIONAL = {"total_area_ha", "remarks"}
SURE = 90  # at or above: filled in without asking


@dataclass(frozen=True)
class FieldResult:
    field: str
    a: str | None
    b: str | None
    score: int
    value: str | None  # filled in only when sure

    @property
    def flagged(self) -> bool:
        return self.score < SURE


def tidy(value: str | None, field: str) -> str | None:
    """The same text written with different spaces, digits or invisible marks becomes equal."""
    if value is None:
        return None
    value = unicodedata.normalize("NFC", value).replace("‌", "").replace("‍", "")
    value = " ".join(value.split())
    if field.endswith(("khata_no", "khasra_no", "area_ha", "share")):
        value = value.translate(DIGITS).replace(" ", "")
    if field.endswith("area_ha") and re.fullmatch(r"\d+\.\d+", value):
        value = f"{float(value):.4f}"
    return value or None


def judge(field: str, a: str | None, b: str | None) -> FieldResult:
    a, b = tidy(a, field), tidy(b, field)
    if a is None and b is None:
        return FieldResult(field, a, b, 0, None)
    if a is None or b is None:
        return FieldResult(field, a, b, 40, None)
    if a == b:
        return FieldResult(field, a, b, 95, a)
    closeness = round(fuzz.ratio(a, b))
    number = field.endswith(("khata_no", "khasra_no", "area_ha", "share"))
    return FieldResult(field, a, b, 20 if number else min(80, closeness), None)


def _pair(left: list, right: list, same) -> list[tuple]:
    """Match each left row with the best unused right row (same() > 0). Leftovers stand alone."""
    scored = sorted(
        ((same(x, y), i, j) for i, x in enumerate(left) for j, y in enumerate(right)),
        key=lambda t: (-t[0], abs(t[1] - t[2]), t[1]),
    )
    match, used = {}, set()
    for score, i, j in scored:
        if score > 0 and i not in match and j not in used:
            match[i] = j
            used.add(j)
    pairs = [(x, right[match[i]] if i in match else None) for i, x in enumerate(left)]
    return pairs + [(None, y) for j, y in enumerate(right) if j not in used]


def same_plot(x, y) -> int:
    kx, ky = tidy(x.khasra_no, "khasra_no"), tidy(y.khasra_no, "khasra_no")
    ax, ay = tidy(x.area_ha, "area_ha"), tidy(y.area_ha, "area_ha")
    if kx and kx == ky:
        return 3 if ax and ax == ay else 2
    if ax and ax == ay and not (kx and ky):  # one number unreadable, areas equal
        return 1
    return 0


def same_owner(x, y) -> int:
    if not (x.name and y.name):
        return 0
    score = round(fuzz.ratio(tidy(x.name, "name"), tidy(y.name, "name")))
    return score if score >= 60 else 0


def compare(a: ReadKhatauni, b: ReadKhatauni) -> list[FieldResult]:
    out = [judge(f, getattr(a, f), getattr(b, f)) for f in ("village", "khata_no")]
    for i, (x, y) in enumerate(_pair(a.owners, b.owners, same_owner)):
        for f in ("name", "father_name", "share"):
            out.append(judge(f"owners[{i}].{f}", getattr(x, f, None), getattr(y, f, None)))
    for i, (x, y) in enumerate(_pair(a.plots, b.plots, same_plot)):
        for f in ("khasra_no", "area_ha"):
            out.append(judge(f"plots[{i}].{f}", getattr(x, f, None), getattr(y, f, None)))
    out += [judge(f, getattr(a, f), getattr(b, f)) for f in ("total_area_ha", "remarks")]
    have = {r.field for r in out}
    out += [FieldResult(f, None, None, 0, None) for f in REQUIRED if f not in have]  # nothing found: still asked
    return _doubt_impossible_numbers(out)


def _doubt_impossible_numbers(results: list[FieldResult]) -> list[FieldResult]:
    """Agreed numbers that can't be right are flagged anyway."""
    areas = {r.field: r for r in results if re.fullmatch(r"plots\[\d+\]\.area_ha", r.field)}
    khasras = [r.value for r in results if r.field.endswith("khasra_no") and r.value]
    doubted = set()
    for r in results:
        if r.value is None:
            continue
        if r.field.endswith("area_ha") and (not re.fullmatch(r"\d+\.\d+", r.value) or float(r.value) <= 0):
            doubted.add(r.field)
        if r.field.endswith("khasra_no") and (khasras.count(r.value) > 1 or not re.fullmatch(r"\d+(/\d+)*[क-ह]?", r.value)):
            doubted.add(r.field)
        if r.field.endswith("share") and not re.fullmatch(r"[1-9]\d*/[1-9]\d*", r.value):
            doubted.add(r.field)
    total = next((r for r in results if r.field == "total_area_ha"), None)
    if total and total.value and areas and all(r.value for r in areas.values()):
        if sum(round(float(r.value) * 10000) for r in areas.values()) != round(float(total.value) * 10000):
            # Both readers can make the same mistake (Groq and Tesseract both read 0.3500 as 0.8500, B24).
            # We can't tell which number is wrong, so a person looks at all of them.
            doubted |= {"total_area_ha", *areas}
    return [FieldResult(r.field, r.a, r.b, 50, None) if r.field in doubted else r for r in results]
