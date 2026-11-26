"""Picture -> text with Tesseract, using the Hindi data shipped in the project."""

from pathlib import Path

import pytesseract
from PIL import Image

TESSDATA = Path(__file__).resolve().parent.parent / "assets" / "tessdata"


def read_text(img: Image.Image, lang: str = "hin", psm: int = 6) -> str:
    if not (TESSDATA / f"{lang.split('+')[0]}.traineddata").is_file():
        raise FileNotFoundError(f"Tesseract data for {lang!r} missing in {TESSDATA}")
    config = f'--tessdata-dir "{TESSDATA}" --psm {psm}'
    return pytesseract.image_to_string(img, lang=lang, config=config)
