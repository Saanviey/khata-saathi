"""Basic V6 checks: stages, the late one, the letter, the new khatauni checked against what was filed."""

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import create_app
from app.tracking import status_on
from app.triage import ALL_QUESTIONS


def test_lekhpal_report_is_late_once():
    day16 = {s.id: s for s in status_on(16)}
    assert day16["lekhpal_report"].late_by == 1 and day16["lekhpal_report"].done_day is None
    end = status_on(67)
    assert all(s.done_day for s in end) and [s.late_by for s in end] == [7, 0, 0, 0]


@pytest.fixture
def web(tmp_path):
    auth._wrong.clear()
    c = TestClient(create_app(f"sqlite:///{tmp_path / 'k.db'}"))
    c.post("/api/signin", json={"operator": "anita", "pin": "2468"})
    return c


def ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def filed(web):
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
    for k, a in (("shanti", "approved"), ("mahesh", "approved"), ("suresh", "approved"), ("pooja", "approved"), ("sunita", "informed")):
        ok(web.post(f"{u}/answers", json={"person": k, "answer": a}))
    ok(web.post(f"{u}/approval", json={"person": "mahesh"}))
    ok(web.post(f"{u}/file", json={"channel": "online"}))
    return u


def to_the_order(web, u):
    c = ok(web.post(f"{u}/clock", json={"action": "start"}))
    assert c["state"] == "IN_PROCESS" and c["tracking"]["day"] == 0
    c = ok(web.post(f"{u}/clock", json={"action": "skip"}))
    t = c["tracking"]
    assert t["day"] == 22 and t["letters"][0]["days_late"] == 7 and t["stages"][0]["late_by"] == 7
    assert web.get(f"{u}/letters/{t['letters'][0]['id']}").content[:4] == b"%PDF"
    ok(web.post(f"{u}/letters/{t['letters'][0]['id']}/send", json={"person": "mahesh"}))
    for _ in range(3):
        c = ok(web.post(f"{u}/clock", json={"action": "skip"}))
    assert c["tracking"]["day"] == 67 and c["tracking"]["new_record"]["arrived"]
    return c


def test_tracking_to_a_checked_new_record(web):
    u = filed(web)
    to_the_order(web, u)
    assert web.get(f"{u}/new-record/photo").headers["content-type"] == "image/png"
    c = ok(web.post(f"{u}/new-record/read"))
    lines = c["tracking"]["new_record"]["check"]
    for i, line in enumerate(lines):  # without an AI reader some lines may need a person
        if line["result"] == "unsure":
            c = ok(web.post(f"{u}/new-record/lines/{i}"))
    assert all(x["result"] in ("ok", "unsure") for x in lines)
    assert c["state"] == "MUTATED"


def test_a_clerks_mistake_is_refused(web):
    u = filed(web)
    to_the_order(web, u)
    ok(web.post(f"{u}/new-record/reissue", json={"wrong": True}))
    c = ok(web.post(f"{u}/new-record/read"))
    results = {x["what"]: x["result"] for x in c["tracking"]["new_record"]["check"]}
    assert c["state"] == "IN_PROCESS" and "missing" in results.values()
