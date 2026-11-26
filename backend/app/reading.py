"""Photo -> two readings -> fields a person confirms."""

import re
from dataclasses import dataclass

from PIL import Image
from sqlmodel import Session, delete, select

from app import photos
from app.extract.compare import FieldResult, compare, tidy
from app.extract.ocr_reader import OcrReader
from app.extract.schema import EMPTY
from app.extract.vision_reader import ReaderUnavailable, picture_id, read_with_ai
from app.models import Case, Document, Extraction, State
from app.records import OPTIONAL
from app.state_machine import MoveRefused, khatauni_doc, log, move

FIELD = re.compile(r"village|khata_no|total_area_ha|remarks|owners\[\d+\]\.(name|father_name|share)|plots\[\d+\]\.(khasra_no|area_ha)")
PARTS = {"owners": ("name", "father_name", "share"), "plots": ("khasra_no", "area_ha")}


@dataclass(frozen=True)
class TwoReadings:
    fields: list[FieldResult]
    note: str  # LIVE | RECORDED | NO AI READER
    detail: str


def add_photo(db: Session, case: Case, data: bytes, actor: str) -> Document:
    """The first photo, or a better one while nothing has been confirmed for good."""
    if case.state not in (State.CREATED, State.DOCS_UPLOADED, State.EXTRACTED):
        raise MoveRefused(case.state, case.state, ["the record has already been confirmed"])
    img = photos.clean(data)
    name, sha = photos.store(img)
    old = khatauni_doc(db, case)
    if old:
        old.superseded = True
        db.add(old)
    doc = Document(case_id=case.id, type="khatauni", file_path=name, sha256=sha, picture_id=picture_id(img))
    db.add(doc)
    db.flush()
    log(db, case, "photo_replaced" if old else "photo_added", actor, {"sha256": sha})
    if case.state in (State.CREATED, State.EXTRACTED):
        move(db, case, State.DOCS_UPLOADED, actor)
    db.commit()
    return doc


def read_picture(img: Image.Image) -> TwoReadings:
    """Slow (seconds), so it is done without holding the database."""
    try:
        ai = read_with_ai(img)
        a, note, detail = ai.khatauni, ai.source, ai.detail
    except ReaderUnavailable as e:
        a, note, detail = EMPTY, "NO AI READER", str(e)
    return TwoReadings(compare(a, OcrReader().read(img)), note, detail)


def save_readings(db: Session, case: Case, doc_id: int, readings: TwoReadings, actor: str) -> None:
    doc = khatauni_doc(db, case)
    if case.state != State.DOCS_UPLOADED or doc is None or doc.id != doc_id:
        raise MoveRefused(case.state, State.EXTRACTED, ["the photo changed or was already read"])
    for r in readings.fields:
        db.add(Extraction(
            document_id=doc.id, field=r.field, value_reader_a=r.a, value_reader_b=r.b, final_value=r.value,
            confidence="low" if r.flagged else "high", score=r.score,
        ))
    doc.read_note, doc.read_detail = readings.note, readings.detail
    db.add(doc)
    flagged = [r.field for r in readings.fields if r.flagged]
    log(db, case, "photo_read", "system:readers", {"ai": readings.note, "fields": len(readings.fields), "flagged": flagged})
    move(db, case, State.EXTRACTED, actor)


def _reviewing(db: Session, case: Case) -> Document:
    doc = khatauni_doc(db, case)
    if case.state != State.EXTRACTED or doc is None:
        raise MoveRefused(case.state, case.state, ["there is nothing to review now"])
    return doc


def confirm(db: Session, case: Case, field: str, value: str, actor: str) -> None:
    """A person says what the paper says. Empty is allowed only for fields the paper may not have."""
    doc = _reviewing(db, case)
    row = db.exec(select(Extraction).where(Extraction.document_id == doc.id, Extraction.field == field)).first()
    if row is None:
        raise ValueError(f"no such field: {field}")
    clean = tidy(value, field)
    if clean is None and field not in OPTIONAL:
        raise ValueError("write what the paper says")
    before = row.final_value
    row.final_value, row.confirmed_by = clean, actor
    db.add(row)
    log(db, case, "field_confirmed", actor, {
        "field": field, "reader_a": row.value_reader_a, "reader_b": row.value_reader_b, "was": before, "value": clean})
    db.commit()


def _rows(db: Session, doc: Document, kind: str) -> dict[int, list[Extraction]]:
    out: dict[int, list[Extraction]] = {}
    for e in db.exec(select(Extraction).where(Extraction.document_id == doc.id)):
        if m := re.fullmatch(rf"{kind}\[(\d+)\]\.\w+", e.field):
            out.setdefault(int(m[1]), []).append(e)
    return out


def add_row(db: Session, case: Case, kind: str, actor: str) -> None:
    """Both readers missed a line of the paper."""
    doc = _reviewing(db, case)
    n = max(_rows(db, doc, kind), default=-1) + 1
    for part in PARTS[kind]:
        db.add(Extraction(document_id=doc.id, field=f"{kind}[{n}].{part}"))
    log(db, case, "row_added", actor, {"row": f"{kind}[{n}]"})
    db.commit()


def remove_row(db: Session, case: Case, kind: str, n: int, actor: str) -> None:
    """A reader saw a line that isn't on the paper."""
    doc = _reviewing(db, case)
    rows = _rows(db, doc, kind)
    if n not in rows:
        raise ValueError("no such row")
    if len(rows) == 1:
        raise ValueError("the record needs at least one")
    log(db, case, "row_removed", actor, {"row": f"{kind}[{n}]", "values": {e.field: e.final_value for e in rows[n]}})
    for e in rows[n]:
        db.delete(e)
    db.commit()


def finish_review(db: Session, case: Case, actor: str) -> None:
    move(db, case, State.REVIEWED, actor)


def review_view(db: Session, case: Case) -> dict | None:
    doc = khatauni_doc(db, case)
    if doc is None or doc.source != "upload":
        return None
    rows = sorted(
        db.exec(select(Extraction).where(Extraction.document_id == doc.id)),
        key=lambda e: (["village", "khata_no", "owners", "plots", "total_area_ha", "remarks"].index(e.field.split("[")[0]),
                       [int(x) for x in re.findall(r"\d+", e.field)], e.id),
    )
    return {
        "photo": True, "reader": doc.read_note, "reader_detail": doc.read_detail,
        "fields": [
            {"field": e.field, "a": e.value_reader_a, "b": e.value_reader_b, "value": e.final_value, "score": e.score,
             "flagged": e.confidence != "high", "confirmed_by": e.confirmed_by, "optional": e.field in OPTIONAL}
            for e in rows
        ],
        "left": sum(e.confidence != "high" and not e.confirmed_by for e in rows),
    }
