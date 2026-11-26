"""How much of each sample can Tesseract read? Compares with the known right answers."""

import json
import re
from pathlib import Path

from PIL import Image

from app.image_cleanup import clean
from app.ocr import read_text

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def expected_values(rec: dict) -> list[tuple[str, str]]:
    out = [("village", rec["village"]), ("khata_no", rec["khata_no"])]
    for i, o in enumerate(rec["owners"], 1):
        out += [(f"owner{i}.{k}", o[k]) for k in ("name", "father_name", "share")]
    for i, p in enumerate(rec["plots"], 1):
        out += [(f"plot{i}.{k}", p[k]) for k in ("khasra_no", "area_ha")]
    return out + [("total_area_ha", rec["total_area_ha"]), ("remarks", rec["remarks"])]


def found(value: str, text: str) -> bool:
    """The value appears as whole words, in order (so '112' is not found inside '1123')."""
    words, want = text.translate(DIGITS).split(), value.split()
    words = [w.strip("|[](){},:;।'\"") for w in words]
    return any(words[i : i + len(want)] == want for i in range(len(words) - len(want) + 1))


def is_number(value: str) -> bool:
    return re.fullmatch(r"[\d./]+", value) is not None


def read_both_ways(img: Image.Image, rec: dict) -> dict[str, list[tuple[str, str, bool]]]:
    """'plain' = Hindi model on the raw picture. 'recipe' = cleaned, words in Hindi, numbers in English."""
    cleaned = clean(img)
    plain, hindi, english = read_text(img), read_text(cleaned, "hin"), read_text(cleaned, "eng")
    values = expected_values(rec)
    return {
        "plain": [(k, v, found(v, plain)) for k, v in values],
        "recipe": [(k, v, found(v, english if is_number(v) else hindi)) for k, v in values],
    }


def main() -> None:
    for png in sorted(SAMPLES.glob("*.png")):
        rec = json.loads(png.with_suffix(".truth.json").read_text(encoding="utf-8"))
        for way, rows in read_both_ways(Image.open(png), rec).items():
            misses = [f"{k} ({v})" for k, v, ok in rows if not ok]
            print(f"{png.name:20} {way:7} {len(rows) - len(misses):2}/{len(rows)}", end="")
            print(f"   missed: {', '.join(misses)}" if misses else "")


if __name__ == "__main__":
    main()
