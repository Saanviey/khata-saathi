"""How good are the two readers, and does comparing them catch the mistakes? Uses the 24 labelled records."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

from app.extract.compare import compare, tidy
from app.extract.ocr_reader import OcrReader
from app.extract.schema import EMPTY, ReadKhatauni
from app.extract.vision_reader import ReaderUnavailable, read_with_ai

LABELLED = Path(__file__).resolve().parents[2] / "data" / "samples" / "labelled"


def fields(k: ReadKhatauni) -> dict[str, str | None]:
    """Plots are named by their number, so row order doesn't matter."""
    out = {f: tidy(getattr(k, f), f) for f in ("village", "khata_no", "total_area_ha", "remarks")}
    for i, o in enumerate(k.owners):
        out |= {f"owners[{i}].{f}": tidy(getattr(o, f), f) for f in ("name", "father_name", "share")}
    for i, p in enumerate(k.plots):
        out |= {f"plots[{i}].{f}": tidy(getattr(p, f), f) for f in ("khasra_no", "area_ha")}
    return out


def score() -> dict:
    ocr = OcrReader()
    tally: dict[str, Counter] = defaultdict(Counter)
    unflagged_wrong, sources = [], Counter()
    for png in sorted(LABELLED.glob("*.png")):
        truth = fields(ReadKhatauni.model_validate_json((LABELLED / f"{png.stem}.truth.json").read_text(encoding="utf-8")))
        image = Image.open(png)
        try:
            ai = read_with_ai(image)
            sources[f"{ai.source}: {ai.detail}"] += 1
            a = ai.khatauni
        except ReaderUnavailable as e:
            sources[f"none: {e}"] += 1
            a = EMPTY
        b = ocr.read(image)
        for name, got in (("AI reader", fields(a)), ("Text scanner", fields(b))):
            for f, right in truth.items():
                tally[name]["right" if got.get(f) == right else "blank" if got.get(f) is None else "WRONG"] += 1
        results = {r.field: r for r in compare(a, b)}
        for f, right in truth.items():
            r = results.get(f)
            if r is None or r.flagged:
                tally["Both, compared"]["sent to a person"] += 1
            elif r.value == right:
                tally["Both, compared"]["filled in, right"] += 1
            else:
                tally["Both, compared"]["filled in, WRONG"] += 1
                unflagged_wrong.append(f"{png.stem} {f}: {r.value} should be {right}")
        tally["kind " + png.stem.split("_")[1]]["fields"] += len(truth)
        tally["kind " + png.stem.split("_")[1]]["sent to a person"] += sum(results[f].flagged for f in truth if f in results)
    return {"tally": {k: dict(v) for k, v in tally.items()}, "unflagged_wrong": unflagged_wrong, "sources": dict(sources)}


def main() -> None:
    s = score()
    for name, counts in s["tally"].items():
        print(f"{name:20}", ", ".join(f"{k} {v}" for k, v in counts.items()))
    print("AI answers came from:", s["sources"])
    print(f"Wrong and NOT flagged: {len(s['unflagged_wrong'])}")
    for x in s["unflagged_wrong"]:
        print("  ", x)


if __name__ == "__main__":
    main()
