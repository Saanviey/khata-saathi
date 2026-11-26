"""Basic V5 checks: an heir answers from their own link; Tier 2, 3 and 4 paths."""

import pytest
from fastapi.testclient import TestClient

from app import auth
from app.main import create_app
from app.triage import ALL_QUESTIONS

NO = dict.fromkeys(ALL_QUESTIONS, False)


@pytest.fixture
def app(tmp_path):
    auth._wrong.clear()
    return create_app(f"sqlite:///{tmp_path / 'k.db'}")


@pytest.fixture
def web(app):
    c = TestClient(app)
    c.post("/api/signin", json={"operator": "anita", "pin": "2468"})
    return c


def ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def triaged(web, name="ram_pal", yes=()):
    c = ok(web.post(f"/api/scenarios/{name}"))
    u = f"/api/cases/{c['id']}"
    ok(web.post(f"{u}/shares"))
    return u, ok(web.post(f"{u}/triage", json={"answers": NO | dict.fromkeys(yes, True)}))


def asking(web):
    u, _ = triaged(web)
    ok(web.post(f"{u}/demo-papers"))
    ok(web.post(f"{u}/demo-papers?register=true"))
    c = ok(web.post(f"{u}/checks"))
    for p in c["prepare"]["problems"]:
        if p["status"] == "open":
            ok(web.post(f"{u}/problems/{p['id']}/fixed"))
    c = ok(web.post(f"{u}/ask-family"))
    return u, {h["key"]: h["link"] for h in c["prepare"]["heirs"]}


def signed_in_heir(stranger, token):
    code = ok(stranger.post(f"/api/heir/{token}/code"))["code"]
    return {"X-Heir-Session": ok(stranger.post(f"/api/heir/{token}/verify", json={"code": code}))["session"]}


def test_heir_answers_from_their_own_link(app, web):
    u, links = asking(web)
    phone = TestClient(app)  # Suresh's phone: no operator sign-in
    assert phone.get(f"/api/heir/{links['suresh']}/view").status_code == 403  # code first
    assert phone.post(f"/api/heir/{links['suresh']}/verify", json={"code": "000000"}).status_code == 403
    h = signed_in_heir(phone, links["suresh"])
    v = ok(phone.get(f"/api/heir/{links['suresh']}/view", headers=h))
    assert (v["name"], v["share"], v["has_share"]) == ("सुरेश", "1/4", True) and v["legal_aid"]
    assert "महेश" not in str(v) and "शान्ति" not in str(v)  # only his own
    assert phone.get(f"/api/heir/{links['suresh']}/draft", headers=h).headers["content-type"] == "application/pdf"
    assert phone.get(f"/api/heir/{links['mahesh']}/view", headers=h).status_code == 403  # his code isn't Mahesh's
    ok(phone.post(f"/api/heir/{links['suresh']}/answer", headers=h, json={"answer": "approved"}))
    assert phone.post(f"/api/heir/{links['suresh']}/answer", headers=h, json={"answer": "approved"}).status_code == 422
    answered = {x["key"]: x["answer"] for x in ok(web.get(u))["prepare"]["heirs"]}
    assert answered["suresh"] == "approved" and answered["mahesh"] == "pending"
    events = ok(web.get(u))["events"]
    assert any(e["actor"] == "heir:suresh" and e["payload"].get("from") == "own link" for e in events)


def test_left_out_heir_is_told_and_can_still_object(app, web):
    u, links = asking(web)
    phone = TestClient(app)
    h = signed_in_heir(phone, links["sunita"])
    v = ok(phone.get(f"/api/heir/{links['sunita']}/view", headers=h))
    assert not v["has_share"] and "challenged" in v["contested"]
    assert phone.post(f"/api/heir/{links['sunita']}/answer", headers=h, json={"answer": "approved"}).status_code == 422
    ok(phone.post(f"/api/heir/{links['sunita']}/answer", headers=h, json={"answer": "objected", "reason": "I want my share"}))
    c = ok(web.get(u))
    assert c["state"] == "REFERRED_MEDIATION"
    assert web.get(f"{u}/referral").headers["content-type"] == "application/pdf"


def test_everyone_answers_by_link_then_approval(app, web):
    u, links = asking(web)
    phone = TestClient(app)
    for key, token in links.items():
        h = signed_in_heir(phone, token)
        ok(phone.post(f"/api/heir/{token}/answer", headers=h, json={"answer": "informed" if key == "sunita" else "approved"}))
    assert ok(web.get(u))["state"] == "AWAITING_APPROVAL"


def test_wrong_codes_lock_the_link(app, web):
    _, links = asking(web)
    phone = TestClient(app)
    phone.post(f"/api/heir/{links['pooja']}/code")
    for _ in range(5):
        phone.post(f"/api/heir/{links['pooja']}/verify", json={"code": "999999"})
    assert "Too many" in phone.post(f"/api/heir/{links['pooja']}/code").json()["problems"][0]
    assert TestClient(app).get("/api/heir/made-up-token").status_code == 403


def test_tier_2_settlement_joins_tier_1(app, web):
    u, c = triaged(web, "what_if_spoken_split", ["informal_split"])
    assert c["state"] == "SETTLEMENT_OPTIONS"
    plan = {"112": "mahesh", "113/2": "suresh", "208": "pooja"}
    assert web.post(f"{u}/settlement", json={"option": "plots", "plan": {"112": "sunita"}}).status_code == 422
    ok(web.post(f"{u}/settlement", json={"option": "plots", "plan": plan}))
    c = ok(web.post(f"{u}/settlement/ask"))
    assert c["state"] == "SETTLEMENT_CONSENT" and c["prepare"]["asking_about"] == "settlement"
    phone = TestClient(app)
    for h in c["prepare"]["heirs"]:
        s = signed_in_heir(phone, h["link"])
        ok(phone.post(f"/api/heir/{h['link']}/answer", headers=s, json={"answer": "approved" if h["share"] else "informed"}))
    assert ok(web.get(u))["state"] == "REGISTRATION"
    c = ok(web.post(f"{u}/registration", json={"deed_no": "SR/2026/7781"}))
    assert c["state"] == "PREPARING"


def test_tier_4_file_for_a_lawyer(web):
    u, c = triaged(web, "what_if_will_appears", ["will"])
    assert c["state"] == "REFERRED_LAWYER"
    assert web.get(f"{u}/referral").content[:4] == b"%PDF"
