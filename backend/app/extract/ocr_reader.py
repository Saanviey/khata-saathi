"""Reader B: Tesseract. Finds the table's cells, then reads each with the model that suits its column.

Words use the Hindi model, numbers the English one: the Hindi model loses the digit 1 (bug B2).
"""

import re
from dataclasses import dataclass

import cv2
import numpy as np
import pytesseract
from PIL import Image

from app.extract.schema import EMPTY, ReadKhatauni, ReadOwner, ReadPlot
from app.image_cleanup import enlarge, even_light, straighten
from app.ocr import TESSDATA

DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
KHASRA = re.compile(r"\d+(/\d+)*")
AREA = re.compile(r"\d+\.\d+")


@dataclass(frozen=True)
class Cell:
    x: int
    y: int
    w: int
    h: int


def find_cells(gray: np.ndarray) -> list[Cell]:
    """The empty boxes between a table's lines."""
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    h, w = gray.shape
    across = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, w // 25), np.uint8))
    down = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(40, h // 45), 1), np.uint8))
    grid = cv2.dilate(across | down, np.ones((7, 7), np.uint8))
    contours, tree = cv2.findContours(255 - grid, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    cells = []
    for c, (_, _, _, parent) in zip(contours, tree[0] if tree is not None else []):
        x, y, cw, ch = cv2.boundingRect(c)
        if parent == -1 and 60 < cw < w * 0.9 and 30 < ch < h * 0.7:
            cells.append(Cell(x, y, cw, ch))
    return cells


def _read(img: np.ndarray, lang: str, psm: int, only: str = "") -> str:
    padded = cv2.copyMakeBorder(img, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    config = f'--tessdata-dir "{TESSDATA}" --psm {psm}'
    if only:
        config += f" -c tessedit_char_whitelist={only}"
    return pytesseract.image_to_string(Image.fromarray(padded), lang=lang, config=config).strip()


def _words(text: str) -> str | None:
    cleaned = " ".join(re.sub(r"[^ऀ-ॣ\s]", " ", text).split())
    return cleaned or None


def _number(text: str, pattern: re.Pattern) -> str | None:
    found = pattern.fullmatch(text.translate(DIGITS).replace(" ", "").strip("."))
    return found.group() if found else None


def columns(cells: list[Cell]) -> list[list[Cell]] | None:
    """The five columns of the table body, left to right, or None if this isn't that table."""
    if not cells:
        return None
    edges: list[list[Cell]] = []
    for cell in sorted(cells, key=lambda c: c.x):
        if edges and abs(edges[-1][0].x - cell.x) < 25:
            edges[-1].append(cell)
        else:
            edges.append([cell])
    edges = [sorted(e, key=lambda c: c.y) for e in edges]
    return edges if len(edges) == 5 else None


class OcrReader:
    name = "Tesseract"

    def read(self, image: Image.Image) -> ReadKhatauni:
        gray = straighten(even_light(enlarge(np.array(image.convert("L")))))
        cols = columns(find_cells(gray))
        if cols is None:
            return EMPTY

        def crop(c: Cell) -> np.ndarray:
            return gray[c.y + 4 : c.y + c.h - 4, c.x + 4 : c.x + c.w - 4]

        khata_col, owner_col, khasra_col, area_col, remark_col = cols
        header_bottom = min(c.y + c.h for c in khasra_col)
        body = lambda col: [c for c in col if c.y >= header_bottom - 15]  # noqa: E731
        plots = []
        area_cells = body(area_col)
        for k in body(khasra_col):
            same_row = [a for a in area_cells if abs(a.y - k.y) < 25]
            plots.append(ReadPlot(
                khasra_no=_number(_read(crop(k), "eng", 7, "0123456789/"), KHASRA),
                area_ha=_number(_read(crop(same_row[0]), "eng", 7, "0123456789."), AREA) if same_row else None,
            ))
        last_plot_y = max((c.y for c in body(khasra_col)), default=0)
        totals = [a for a in area_cells if a.y > last_plot_y + 25]
        total = _number(_read(crop(totals[0]), "eng", 7, "0123456789."), AREA) if totals else None
        khata_cells, owner_cells, remark_cells = body(khata_col), body(owner_col), body(remark_col)
        return ReadKhatauni(
            village=self._village(gray, khasra_col[0].y),  # not cols[0]: the SAMPLE banner is a box too
            khata_no=_number(_read(crop(khata_cells[0]), "eng", 6, "0123456789"), re.compile(r"\d+")) if khata_cells else None,
            owners=self._owners(crop(owner_cells[0])) if owner_cells else [],
            plots=plots, total_area_ha=total,
            remarks=_words(_read(crop(remark_cells[0]), "hin", 6)) if remark_cells else None,
        )

    def _village(self, gray: np.ndarray, table_top: int) -> str | None:
        # Not erase_lines(): the bar on top of Hindi words is a long line too, and would be erased (B23).
        above = gray[max(0, table_top - 110) : max(1, table_top - 6)]
        m = re.search(r"ग्राम\s*[:：ः.]?\s*([ऀ-ॣ]+)", _read(above, "hin", 6))
        return m.group(1) if m else None

    def _owners(self, cell: np.ndarray) -> list[ReadOwner]:
        hindi = [x for x in _read(cell, "hin", 6).splitlines() if x.strip()]
        shares = re.findall(r"\d+/\d+", _read(cell, "eng", 6))
        owners = []
        for text in hindi:
            if m := re.match(r"(.+?)\s+(?:पुत्री|पुत्र|पत्नी)\s+(.+)", text):
                owners.append((_words(m[1]), _words(m[2])))
        same = len(shares) == len(owners)  # otherwise we can't tell which share is whose
        return [ReadOwner(name=n, father_name=f, share=shares[i] if same else None) for i, (n, f) in enumerate(owners)]
