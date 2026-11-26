"""Basic V7 checks: Ram Pal from mutated to the bank, the list blocks an incomplete file, demo reset."""

import io

import pypdfium2 as pdfium

from tests.test_tracking import filed, ok, to_the_order, web  # noqa: F401


def mutated(web):
    u = filed(web)
    to_the_order(web, u)
    c = ok(web.post(f"{u}/new-record/read"))
    for i, line in enumerate(c["tracking"]["new_record"]["check"]):
        if line["result"] == "unsure":
            c = ok(web.post(f"{u}/new-record/lines/{i}"))
    assert c["state"] == "MUTATED"
    return u


def test_ram_pal_to_the_bank(web):
    """Pitch page 8, step 10: 2 sales, confidence Low, file to bank."""
    u = mutated(web)
    assert web.post(f"{u}/dossier").status_code == 409  # value first
    c = ok(web.post(f"{u}/value"))
    assert c["state"] == "VALUED" and c["value"]["label"] == "Low" and c["value"]["pledgeable"]
    assert all(x["ok"] for x in c["bank"]["checklist"])
    c = ok(web.post(f"{u}/dossier"))
    assert c["state"] == "DOSSIER_READY"
    pdf = web.get(f"{u}/dossier").content
    text = "".join(p.get_textpage().get_text_bounded() for p in pdfium.PdfDocument(io.BytesIO(pdf)))
    assert "not a valuation certificate" in text and "MUT/" in text
    c = ok(web.post(f"{u}/send-to-bank"))
    assert c["bank"]["reference"].startswith("BANK/RCVD/")


def test_demo_reset_hides_but_keeps(web):
    ok(web.post("/api/scenarios/ram_pal"))
    ok(web.post("/api/cases", json={"title": "a real case"}))
    assert ok(web.post("/api/demo/clear"))["hidden"] == 1
    assert [c["title"] for c in ok(web.get("/api/cases"))] == ["a real case"]
