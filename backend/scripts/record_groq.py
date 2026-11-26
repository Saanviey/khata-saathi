"""Read every sample with Groq, slowly enough for the free limit, and keep the answers as recordings.

uv run python -m scripts.record_groq        (about 10 minutes)
"""

import json
import time
from datetime import date
from pathlib import Path

from PIL import Image

from app.extract.vision_reader import RECORDED, GroqReader, ReaderUnavailable, picture_id

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"


def main() -> None:
    reader = GroqReader()
    pictures = sorted(SAMPLES.glob("ram_pal_*.png")) + sorted((SAMPLES / "labelled").glob("*.png"))
    for png in pictures:
        out = RECORDED / f"{picture_id(Image.open(png))}.json"
        if out.is_file():
            continue
        for attempt in range(4):
            try:
                r = reader.read(Image.open(png))
                break
            except ReaderUnavailable as e:
                print(f"{png.name}: {e}, waiting", flush=True)
                time.sleep(30)
        else:
            print(f"{png.name}: gave up", flush=True)
            continue
        out.write_text(json.dumps({
            "reader": f"{r.detail}, live", "date": date.today().isoformat(), "picture": str(png.relative_to(SAMPLES)),
            "blind": True, "reading": r.khatauni.model_dump(),
        }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"{png.name}: read", flush=True)
        time.sleep(16)  # about 2,000 tokens a picture, 8,000 a minute allowed


if __name__ == "__main__":
    main()
