"""Basic V4 checks: the pitch's Ram Pal story from papers to filing."""

import io

import pypdfium2 as pdfium
import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import create_app
from app.names import compare
from app.triage import ALL_QUESTIONS


@pytest.mark.parametrize("a, b, kind", [
    ("रामपाल", "Ram Pal Singh", "surname"), ("शिवपाल", "Shiv Pal", "same"), ("मोहनलाल", "Mohan Lal", "same"),
    ("गीता", "Geeta", "same"), ("रमेश", "राजेश", "ask"), ("शिवलाल", "शिवराम", "different"),
])
def test_names(a, b, kind):
    assert compare(a, b).kind == kind


def test_brothers_are_never_one_person():
    assert compare("रमेश", "रमेश", separate_people=True).kind == "different"


@pytest.fixture
def web(tmp_path):
    auth._wrong.clear()
    c = TestClient(create_app(f"sqlite:///{tmp_path / 'k.db'}"))
    c.post("/api/signin", json={"operator": "anita", "pin": "2468"})
    return c


def ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def text_of(pdf: bytes) -> str:
    return "".join(p.get_textpage().get_text_bounded() for p in pdfium.PdfDocument(io.BytesIO(pdf)))


def test_ram_pal_papers_to_filing(web):
    """Pitch page 8, steps 5 to 7."""
    c = ok(web.post("/api/scenarios/ram_pal"))
    u = f"/api/cases/{c['id']}"
    ok(web.post(f"{u}/shares"))
    c = ok(web.post(f"{u}/triage", json={"answers": dict.fromkeys(ALL_QUESTIONS, False)}))
    assert c["state"] == "PREPARING"
    ok(web.post(f"{u}/demo-papers"))
    c = ok(web.post(f"{u}/checks"))
    problems = {p["type"]: p for p in c["prepare"]["problems"] if p["status"] == "open"}
    assert c["state"] == "BLOCKED_MISMATCH" and set(problems) == {"name", "missing_paper"}
    assert problems["name"]["fix_type"] == "affidavit" and "Ram Pal Singh" in problems["name"]["fix"]
    affidavit = web.get(f"{u}/problems/{problems['name']['id']}/affidavit")
    assert affidavit.headers["content-type"] == "application/pdf" and "Ram Pal Singh" in text_of(affidavit.content)
    assert web.post(f"{u}/problems/{problems['missing_paper']['id']}/fixed").status_code == 422  # add the paper instead
    ok(web.post(f"{u}/problems/{problems['name']['id']}/fixed"))
    ok(web.post(f"{u}/demo-papers?register=true"))
    c = ok(web.post(f"{u}/checks"))
    assert c["state"] == "PREPARING" and all(x["have"] for x in c["prepare"]["checklist"])
    c = ok(web.post(f"{u}/ask-family"))
    assert c["state"] == "CONSENT_PENDING" and len(c["prepare"]["heirs"]) == 5
    assert "00147" in text_of(web.get(f"{u}/draft").content) and "113/2" in text_of(web.get(f"{u}/draft").content)
    for key in ("shanti", "mahesh", "suresh", "pooja"):
        ok(web.post(f"{u}/answers", json={"person": key, "answer": "approved"}))
    assert web.post(f"{u}/answers", json={"person": "sunita", "answer": "approved"}).status_code == 422
    c = ok(web.post(f"{u}/answers", json={"person": "sunita", "answer": "informed"}))
    assert c["state"] == "AWAITING_APPROVAL"
    assert web.post(f"{u}/file", json={"channel": "online"}).status_code == 409  # nobody approved yet
    assert web.post(f"{u}/approval", json={"person": "sunita"}).status_code == 422  # no share, can't approve
    ok(web.post(f"{u}/approval", json={"person": "mahesh"}))
    c = ok(web.post(f"{u}/file", json={"channel": "online"}))
    assert c["state"] == "FILED" and c["prepare"]["application_no"].startswith("MUT/")


def test_same_content_same_fingerprint(web):
    c = ok(web.post("/api/scenarios/what_if_area_differs_from_map"))
    u = f"/api/cases/{c['id']}"
    ok(web.post(f"{u}/shares"))
    ok(web.post(f"{u}/triage", json={"answers": dict.fromkeys(ALL_QUESTIONS, False)}))
    ok(web.post(f"{u}/demo-papers"))
    ok(web.post(f"{u}/demo-papers?register=true"))
    c = ok(web.post(f"{u}/checks"))
    for p in c["prepare"]["problems"]:
        ok(web.post(f"{u}/problems/{p['id']}/fixed"))
    first = ok(web.post(f"{u}/draft"))["prepare"]["draft"]
    assert ok(web.post(f"{u}/draft"))["prepare"]["draft"] == first


def test_objection_stops_filing(web):
    c = ok(web.post("/api/scenarios/ram_pal"))
    u = f"/api/cases/{c['id']}"
    ok(web.post(f"{u}/shares"))
    ok(web.post(f"{u}/triage", json={"answers": dict.fromkeys(ALL_QUESTIONS, False)}))
    ok(web.post(f"{u}/demo-papers"))
    ok(web.post(f"{u}/demo-papers?register=true"))
    c = ok(web.post(f"{u}/checks"))
    for p in c["prepare"]["problems"]:
        if p["status"] == "open":
            ok(web.post(f"{u}/problems/{p['id']}/fixed"))
    ok(web.post(f"{u}/ask-family"))
    c = ok(web.post(f"{u}/answers", json={"person": "sunita", "answer": "objected"}))
    assert c["state"] == "REFERRED_MEDIATION" and c["tier"] == 1
