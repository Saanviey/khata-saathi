import json

import numpy as np
import pypdfium2 as pdfium
import pytest
from PIL import Image

from app import native_libs, pdf
from app.image_cleanup import tilt
from app.ocr import read_text
from scripts.make_samples import CSS, RAM_PAL, degrade, khatauni_html
from scripts.spike_ocr import SAMPLES, found, read_both_ways


def fonts_in(path):
    page = pdfium.PdfDocument(path)[0]
    return {o.get_font().get_base_name() for o in page.get_objects() if hasattr(o, "get_font")}


def test_hindi_pdf_uses_only_our_font(tmp_path):
    fonts = fonts_in(pdf.html_to_pdf("<p>क्षेत्रफल प्रार्थना पत्र</p>", tmp_path / "a.pdf"))
    assert len(fonts) == 1 and fonts.pop().endswith(pdf.FONT_FAMILY)


def test_font_check_notices_a_stand_in(tmp_path):
    """A letter our font doesn't have must show up as some other font."""
    fonts = fonts_in(pdf.html_to_pdf("<p>क 漢</p>", tmp_path / "a.pdf"))
    assert any(not f.endswith(pdf.FONT_FAMILY) for f in fonts), fonts


def test_missing_font_is_an_error_not_a_silent_swap(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "FONT_FILE", tmp_path / "nope.ttf")
    with pytest.raises(FileNotFoundError):
        pdf.html_to_pdf("<p>क</p>", tmp_path / "a.pdf")


def test_library_path_keeps_what_the_user_set(monkeypatch):
    monkeypatch.setattr(native_libs.sys, "platform", "darwin")
    monkeypatch.setenv(native_libs.VAR, "/my/libs")
    native_libs.add_homebrew_libs()
    native_libs.add_homebrew_libs()
    folders = native_libs.os.environ[native_libs.VAR].split(":")
    assert "/my/libs" in folders and len(folders) == len(set(folders))


def test_sample_plots_add_up_to_the_total():
    total = sum(round(float(p["area_ha"]) * 10000) for p in RAM_PAL["plots"])
    assert total == round(float(RAM_PAL["total_area_ha"]) * 10000)


def test_messy_photo_keeps_the_page_shape(tmp_path):
    clean = pdf.pdf_to_image(pdf.html_to_pdf(khatauni_html(RAM_PAL), tmp_path / "k.pdf", CSS))
    messy = degrade(clean)
    turned = clean.rotate(2.5, expand=True)
    assert messy.size == (turned.width // 2, turned.height // 2)
    assert abs(tilt(np.array(messy.convert("L"))) - (-2.5)) < 0.5


def test_found_needs_whole_words():
    assert found("112", "| 112 | 0.35")
    assert found("112", "११२")
    assert not found("112", "1123")
    assert not found("112", "2")


def test_tesseract_reads_hindi():
    assert "रामपाल" in read_text(Image.open(SAMPLES / "ram_pal_clean.png"))


@pytest.mark.parametrize("name, at_least", [("ram_pal_clean", 12), ("ram_pal_messy", 9)])
def test_recipe_beats_plain(name, at_least):
    rec = json.loads((SAMPLES / f"{name}.truth.json").read_text(encoding="utf-8"))
    ways = read_both_ways(Image.open(SAMPLES / f"{name}.png"), rec)
    hits = {way: sum(ok for *_, ok in rows) for way, rows in ways.items()}
    assert hits["recipe"] >= at_least and hits["recipe"] > hits["plain"], hits
