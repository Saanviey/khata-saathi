"""HTML -> PDF -> picture, always with the Devanagari font shipped in the project."""

from pathlib import Path

from app.native_libs import add_homebrew_libs

add_homebrew_libs()

import pypdfium2 as pdfium  # noqa: E402
from PIL import Image  # noqa: E402
from weasyprint import CSS, HTML  # noqa: E402
from weasyprint.text.fonts import FontConfiguration  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"
FONT_FILE = ASSETS / "fonts" / "NotoSansDevanagari.ttf"
# A name no computer has installed, so a system font can't quietly stand in for ours.
FONT_FAMILY = "KhataSaathiDevanagari"


def html_to_pdf(html: str, out: Path, css: str = "") -> Path:
    if not FONT_FILE.is_file():
        raise FileNotFoundError(f"Devanagari font missing: {FONT_FILE}")
    fonts = FontConfiguration()
    base = f"""
        @font-face {{ font-family: {FONT_FAMILY}; src: url('{FONT_FILE.as_uri()}'); }}
        * {{ font-family: {FONT_FAMILY}; }}
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html).write_pdf(
        out, stylesheets=[CSS(string=base + css, font_config=fonts)], font_config=fonts
    )
    return out


def pdf_to_image(pdf: Path, dpi: int = 200) -> Image.Image:
    doc = pdfium.PdfDocument(pdf)
    try:
        return doc[0].render(scale=dpi / 72).to_pil().convert("RGB")
    finally:
        doc.close()
