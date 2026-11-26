"""SIMULATED land records: after the order, the tehsil issues an updated khatauni. We draw one."""

from fractions import Fraction

from sqlmodel import Session, select

from app import photos
from app.cases import load_record
from app.extract.vision_reader import picture_id
from app.models import Case, Document, Person
from app.pdf import html_to_pdf, pdf_to_image
from scripts.make_samples import CSS, degrade, khatauni_html

WORD = {"wife": "पत्नी", "son": "पुत्र", "daughter": "पुत्री", "mother": "माता", "father": "पिता"}


def new_khatauni_image(db: Session, case: Case, wrong: bool = False):
    """The record as the order should change it. wrong=True: a clerk's mistake (an heir left out), to test the check."""
    from app.tracking import expected_owners
    old = load_record(db, case)
    people = {p.name_hi: p for p in db.exec(select(Person).where(Person.case_id == case.id))}
    owners = expected_owners(db, case)
    if wrong:  # the last heir left out, the others given a third each
        owners = [(n, Fraction(1, len(owners) - 1)) for n, _ in owners[:-1]]
    rec = old.model_dump(mode="json") | {"owners": [
        {"name": n, "father_name": case.holder_name_hi, "share": f"{s.numerator}/{s.denominator}",
         "relation_word": WORD.get(people[n].relation, "पुत्र")} for n, s in owners]}
    pdf = html_to_pdf(khatauni_html(rec), photos.folder() / "tmp-new-khatauni.pdf", CSS)
    return degrade(pdf_to_image(pdf), seed=21, angle=-1.0)


def issue_new_khatauni(db: Session, case: Case, wrong: bool = False) -> Document:
    img = new_khatauni_image(db, case, wrong)
    name, sha = photos.store(img)
    doc = Document(case_id=case.id, type="new_khatauni", file_path=name, sha256=sha, picture_id=picture_id(img),
                   data={"wrong_on_purpose": wrong})
    db.add(doc)
    db.flush()
    return doc
