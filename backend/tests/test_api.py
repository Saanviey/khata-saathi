import json
from datetime import timedelta
from fractions import Fraction

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import auth
from app.cases import load_record, run_family
from app.main import create_app
from app.db import open_db
from app.models import Case, Mismatch, SignIn, now
from app.schemas import FamilyFile
from app.triage import ALL_QUESTIONS

NO = dict.fromkeys(ALL_QUESTIONS, False)


@pytest.fixture(autouse=True)
def forget_wrong_tries():
    auth._wrong.clear()


@pytest.fixture
def app(tmp_path):
    return create_app(f"sqlite:///{tmp_path / 'k.db'}")


@pytest.fixture
def web(app):
    client = TestClient(app)
    assert client.post("/api/signin", json={"operator": "anita", "pin": "2468"}).status_code == 200
    return client


def scenario(web, name="ram_pal"):
    r = web.post(f"/api/scenarios/{name}")
    assert r.status_code == 201, r.text
    return r.json()


def url(case, rest=""):
    return f"/api/cases/{case['id']}{rest}"


def ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_ram_pal_by_hand_from_nothing(web, family):
    f = family()
    c = ok(web.post("/api/cases", json={"title": "Ram Pal"}))
    assert c["state"] == "CREATED"
    c = ok(web.put(url(c, "/record"), json=f["record"]))
    assert c["state"] == "REVIEWED" and c["record"]["plots"][1]["khasra_no"] == "113/2"
    c = ok(web.put(url(c, "/family"), json={"holder": f["holder"], "people": f["people"]}))
    c = ok(web.put(url(c, "/land"), json=f["land"]))
    c = ok(web.post(url(c, "/shares")))
    assert {x["key"]: x["share"] for x in c["shares"]["lines"]} == {
        "shanti": "1/4", "mahesh": "1/4", "suresh": "1/4", "pooja": "1/4", "sunita": "0"}
    c = ok(web.post(url(c, "/triage"), json={"answers": NO}))
    assert (c["tier"], c["tier_name"], c["state"]) == (1, "Routine", "PREPARING")
    assert c["value"]["label"] == "Low" and c["value"]["base_only"]
    assert c["step"]["pitch_step"] == "Prepare"
    assert [e["actor"] for e in c["events"]][-1] == "system:triage"


@pytest.mark.parametrize("name, tier, state", [
    ("ram_pal", 1, "PREPARING"), ("what_if_sunita_objects", 3, "REFERRED_MEDIATION"),
    ("what_if_spoken_split", 2, "SETTLEMENT_OPTIONS"), ("what_if_will_appears", 4, "REFERRED_LAWYER"),
    ("what_if_area_differs_from_map", 1, "PREPARING"), ("married_daughter_only", 1, "PREPARING"),
])
def test_each_scenario(web, name, tier, state):
    c = scenario(web, name)
    assert c["state"] == "REVIEWED" and c["answers"] == {} and c["shares"] is None
    web.post(url(c, "/shares"))
    c = ok(web.post(url(c, "/triage"), json={"answers": NO | dict.fromkeys(c["hint_yes"], True)}))
    assert (c["tier"], c["state"]) == (tier, state)


def test_web_and_command_line_agree(web, db, family):
    case, shares, tri, value = run_family(db, FamilyFile.model_validate(family()))
    c = scenario(web)
    web.post(url(c, "/shares"))
    c = ok(web.post(url(c, "/triage"), json={"answers": NO}))
    assert [Fraction(x["share"]) for x in c["shares"]["lines"]] == [x.share for x in shares.lines]
    assert [x["label"] for x in c["shares"]["lines"]] == [x.label for x in shares.lines]
    assert (c["tier"], c["state"], c["value"]["low"]) == (tri.tier, case.state, value.low)


@pytest.mark.parametrize("name", ["ram_pal", "married_daughter_only"])
def test_record_survives_saving_and_loading(db, family, name):
    f = FamilyFile.model_validate(family(name))
    case, *_ = run_family(db, f)
    assert load_record(db, case) == f.record


def test_record_with_many_plots_keeps_its_order(web, family):
    rec = family()["record"]
    rec["plots"] = [{"khasra_no": str(n), "area_ha": "0.1000"} for n in range(200, 212)]
    rec["total_area_ha"] = "1.2000"
    c = ok(web.post("/api/cases", json={"title": "x"}))
    c = ok(web.put(url(c, "/record"), json=rec))
    assert [p["khasra_no"] for p in c["record"]["plots"]] == [str(n) for n in range(200, 212)]


# --- the front door

EVERY_ROUTE = [
    ("get", "/api/me"), ("get", "/api/setup"), ("get", "/api/cases"), ("post", "/api/cases"),
    ("post", "/api/scenarios/ram_pal"), ("get", "/api/cases/1"), ("put", "/api/cases/1/record"),
    ("put", "/api/cases/1/family"), ("post", "/api/cases/1/shares"), ("post", "/api/cases/1/triage"),
    ("put", "/api/cases/1/land"), ("post", "/api/cases/1/mediation"), ("post", "/api/cases/1/move"),
    ("post", "/api/cases/1/photo"), ("get", "/api/cases/1/photo"), ("post", "/api/cases/1/read"),
    ("put", "/api/cases/1/field"), ("post", "/api/cases/1/rows"), ("delete", "/api/cases/1/rows/plots/0"),
    ("post", "/api/cases/1/review"), ("get", "/api/cases/1/explain"), ("get", "/api/cases/1/speak"),
    ("post", "/api/scenarios/ram_pal/photo"), ("post", "/api/cases/1/demo-family"),
    ("post", "/api/cases/1/papers"), ("post", "/api/cases/1/demo-papers"), ("post", "/api/cases/1/checks"),
    ("post", "/api/cases/1/problems/1/fixed"), ("get", "/api/cases/1/problems/1/affidavit"), ("post", "/api/cases/1/draft"),
    ("get", "/api/cases/1/draft"), ("post", "/api/cases/1/ask-family"), ("post", "/api/cases/1/answers"),
    ("post", "/api/cases/1/approval"), ("post", "/api/cases/1/file"), ("post", "/api/cases/1/settlement"),
    ("post", "/api/cases/1/settlement/ask"), ("get", "/api/cases/1/settlement/draft"), ("post", "/api/cases/1/registration"),
    ("get", "/api/cases/1/referral"), ("post", "/api/cases/1/clock"), ("get", "/api/cases/1/letters/1"),
    ("post", "/api/cases/1/letters/1/send"), ("get", "/api/cases/1/new-record/photo"), ("post", "/api/cases/1/new-record/read"),
    ("post", "/api/cases/1/new-record/lines/1"), ("post", "/api/cases/1/new-record/reissue"),
    ("post", "/api/cases/1/value"), ("post", "/api/cases/1/dossier"), ("get", "/api/cases/1/dossier"),
    ("post", "/api/cases/1/send-to-bank"), ("post", "/api/demo/clear"),
]


@pytest.mark.parametrize("method, path", EVERY_ROUTE)
def test_nothing_works_without_signing_in(app, web, method, path):
    scenario(web)
    assert getattr(TestClient(app), method)(path).status_code == 401


def test_no_route_was_forgotten_in_the_list_above(app):
    import re
    real = {(m.lower(), re.sub(r"\{\w+\}", "X", path).replace("rows/X/X", "rows/plots/0").replace("problems/X", "problems/1").replace("letters/X", "letters/1").replace("lines/X", "lines/1")) for path, ops in app.openapi()["paths"].items() for m in ops}
    listed = {(m, re.sub(r"/cases/1", "/cases/X", p).replace("ram_pal", "X").replace("problems/X", "problems/1").replace("letters/X", "letters/1").replace("lines/X", "lines/1")) for m, p in EVERY_ROUTE}
    heir = {p for p in real if p[1].startswith("/api/heir/")}  # the heir's link and code are the lock instead
    assert real - listed - heir == {("post", "/api/signin"), ("post", "/api/signout")} and len(heir) == 6


def test_another_operator_cannot_see_or_touch_the_case(app, web):
    c = scenario(web)
    ravi = TestClient(app)
    ravi.post("/api/signin", json={"operator": "ravi", "pin": "1357"})
    assert ok(ravi.get("/api/cases")) == []
    for method, path in EVERY_ROUTE:
        if "/cases/1" in path:
            body = {"answers": NO} if path.endswith("triage") else {"to": "PREPARING"}
            r = getattr(ravi, method)(path.replace("/cases/1", f"/cases/{c['id']}"), **({} if method in ("get", "delete") else {"json": body}))
            assert r.status_code == 404, path
    assert web.get(url(c)).json()["events"] == c["events"]


@pytest.mark.parametrize("who, pin", [("anita", "0000"), ("anita", ""), ("nobody", "2468"), ("", ""), ("ravi", "2468")])
def test_wrong_sign_in(app, who, pin):
    r = TestClient(app).post("/api/signin", json={"operator": who, "pin": pin})
    assert r.status_code == 401 and "set-cookie" not in r.headers


def test_five_wrong_tries_lock_the_door(app):
    c = TestClient(app)
    for _ in range(5):
        c.post("/api/signin", json={"operator": "anita", "pin": "0000"})
    assert c.post("/api/signin", json={"operator": "anita", "pin": "2468"}).status_code == 429
    assert c.post("/api/signin", json={"operator": "ravi", "pin": "1357"}).status_code == 200


def test_sign_out_really_ends_it(web):
    token = web.cookies[auth.COOKIE]
    web.post("/api/signout")
    web.cookies.set(auth.COOKIE, token)
    assert web.get("/api/me").status_code == 401


def test_old_and_made_up_cookies_do_not_work(app, web, tmp_path):
    with Session(open_db(f"sqlite:///{tmp_path / 'k.db'}")) as db:
        row = db.exec(select(SignIn)).one()
        assert web.cookies[auth.COOKIE] not in row.token_hash
        row.expires_at = now() - timedelta(minutes=1)
        db.add(row)
        db.commit()
    assert web.get("/api/me").status_code == 401
    web.cookies.set(auth.COOKIE, "made-up")
    assert web.get("/api/me").status_code == 401


def test_cookie_is_hidden_from_scripts_and_other_sites(app):
    r = TestClient(app).post("/api/signin", json={"operator": "anita", "pin": "2468"})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert "pin" not in r.text and "hash" not in r.text


# --- rules are checked by the server, whatever the screen shows

def test_triage_needs_family_and_preview(web, family):
    c = ok(web.post("/api/cases", json={"title": "x"}))
    c = ok(web.put(url(c, "/record"), json=family()["record"]))
    assert web.post(url(c, "/shares")).json()["problems"] == ["add the family first"]
    r = web.post(url(c, "/triage"), json={"answers": NO})
    assert r.status_code == 409 and "share preview not shown yet" in r.json()["problems"]


def test_nothing_changes_after_triage(web, family):
    c, f = scenario(web), family()
    web.post(url(c, "/shares"))
    ok(web.post(url(c, "/triage"), json={"answers": NO}))
    assert web.post(url(c, "/triage"), json={"answers": NO | {"will": True}}).status_code == 409
    assert web.put(url(c, "/family"), json={"holder": f["holder"], "people": []}).status_code == 409
    assert web.put(url(c, "/record"), json=f["record"]).status_code == 409
    assert web.post(url(c, "/shares")).status_code == 409


@pytest.mark.parametrize("to", ["FILED", "MUTATED", "DOSSIER_READY", "CONSENT_PENDING", "REVIEWED", "TRIAGED"])
def test_cannot_jump_ahead(web, to):
    c = scenario(web)
    web.post(url(c, "/shares"))
    ok(web.post(url(c, "/triage"), json={"answers": NO}))
    r = web.post(url(c, "/move"), json={"to": to})
    assert r.status_code == 409 and r.json()["problems"]
    assert web.get(url(c)).json()["state"] == "PREPARING"


def test_screen_is_told_why_a_step_is_blocked(web):
    c = scenario(web)
    web.post(url(c, "/shares"))
    c = ok(web.post(url(c, "/triage"), json={"answers": NO}))
    consent = next(a for a in c["actions"] if a["to"] == "CONSENT_PENDING")
    assert not consent["allowed"] and "mismatch checks have not been run" in consent["reasons"]


@pytest.mark.parametrize("agreed, state, tier", [(True, "SETTLEMENT_OPTIONS", 2), (False, "REFERRED_LAWYER", 4)])
def test_mediation(web, agreed, state, tier):
    c = scenario(web, "what_if_sunita_objects")
    assert web.post(url(c, "/mediation"), json={"agreed": agreed}).status_code == 409
    web.post(url(c, "/shares"))
    web.post(url(c, "/triage"), json={"answers": NO | {"objection": True}})
    c = ok(web.post(url(c, "/mediation"), json={"agreed": agreed}))
    assert (c["state"], c["tier"]) == (state, tier)


def test_map_difference_is_referred_once(web, family):
    c = scenario(web)
    land = family()["land"]
    for differs in (True, False, True, True):
        c = ok(web.put(url(c, "/land"), json=land | {"area_differs_from_map": differs}))
    assert len(c["referrals"]) == 1


def test_untidy_input_is_explained(web, family):
    c = ok(web.post("/api/cases", json={"title": "x"}))
    rec = family()["record"]
    rec["plots"][0]["area_ha"] = "0"
    r = web.put(url(c, "/record"), json=rec)
    assert r.status_code == 422 and any("plots 1 area ha" in p for p in r.json()["problems"])
    assert web.post("/api/cases", json={"title": "  "}).status_code == 422
    assert web.post("/api/cases", json={"title": "x", "tier": 1}).status_code == 422
    assert web.post("/api/cases", content="{").status_code == 422


def test_names_with_html_come_back_unchanged(web, family):
    c, f = scenario(web), family()
    f["people"][0]["name_hi"] = "<script>alert(1)</script>"
    c = ok(web.put(url(c, "/family"), json={"holder": f["holder"], "people": f["people"]}))
    assert c["people"][0]["name_hi"] == "<script>alert(1)</script>"  # the screen must escape it


@pytest.mark.parametrize("name", ["nope", "..%2F..%2Fconfig%2Foperators", "%2e%2e", "ram_pal.json"])
def test_scenario_names_cannot_reach_other_files(web, name):
    assert web.post(f"/api/scenarios/{name}").status_code == 404


def test_unknown_village_is_explained_not_a_crash(web, family):
    rec = family()["record"] | {"village": "कहीं नहीं"}
    c = ok(web.post("/api/cases", json={"title": "x"}))
    web.put(url(c, "/record"), json=rec)
    c = ok(web.put(url(c, "/land"), json=family()["land"]))
    assert c["value"]["missing"] == ["no circle rate for village कहीं नहीं"]


def test_unknown_api_page_is_json_404(web):
    r = web.get("/api/nope")
    assert r.status_code == 404 and r.json()["problems"]


def test_two_clicks_at_once_count_once(app, web):
    from concurrent.futures import ThreadPoolExecutor
    c = scenario(web)
    web.post(url(c, "/shares"))
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda _: web.post(url(c, "/triage"), json={"answers": NO}).status_code, range(4)))
    assert sorted(codes) == [200, 409, 409, 409]
    moves = [e for e in web.get(url(c)).json()["events"] if e["payload"].get("to") == "TRIAGED"]
    assert len(moves) == 1


def test_everything_survives_a_restart(tmp_path, web):
    c = scenario(web)
    again = TestClient(create_app(f"sqlite:///{tmp_path / 'k.db'}"), cookies=dict(web.cookies))
    assert again.get(url(c)).json() == web.get(url(c)).json()


def test_scenario_files_have_everything_the_screens_need(web):
    for s in ok(web.get("/api/setup"))["scenarios"]:
        c = scenario(web, s["name"])
        assert c["record"] and c["people"] and c["land"] and not c["value"]["missing"]
        json.dumps(c)


@pytest.fixture
def saved(tmp_path):
    """The database behind the web app, to set up what later versions will do."""
    with Session(open_db(f"sqlite:///{tmp_path / 'k.db'}")) as db:
        yield db


def test_a_right_pin_forgives_earlier_mistakes(app):
    c = TestClient(app)
    for pin in ["0"] * 4 + ["2468"] + ["0"] * 4:
        c.post("/api/signin", json={"operator": "anita", "pin": pin})
    assert c.post("/api/signin", json={"operator": "anita", "pin": "2468"}).status_code == 200


def test_each_operator_has_their_own_cases(app, web):
    ravi = TestClient(app)
    ravi.post("/api/signin", json={"operator": "ravi", "pin": "1357"})
    mine = scenario(ravi)
    assert [c["id"] for c in ok(ravi.get("/api/cases"))] == [mine["id"]]
    assert ok(web.get("/api/cases")) == []
    assert mine["events"][0]["actor"] == "operator:ravi"


def test_holder_must_be_on_the_khatauni(web, family):
    c, f = scenario(web), family()
    r = web.put(url(c, "/family"), json={"holder": f["holder"] | {"owner_index": 1}, "people": f["people"]})
    assert r.status_code == 422 and "no such owner" in r.json()["problems"][0]


@pytest.mark.parametrize("state", ["VALUED", "DOSSIER_READY"])
def test_land_is_locked_once_valued(web, saved, family, state):
    c = scenario(web)
    case = saved.get(Case, c["id"])
    case.state = state
    saved.add(case)
    saved.commit()
    assert web.put(url(c, "/land"), json=family()["land"]).status_code == 409


def test_demo_families_are_valued_on_a_fixed_day(web):
    assert scenario(web)["value"]["n"] == 2
    assert scenario(web, "married_daughter_only")["value"]["n"] == 4


def test_referrals_do_not_include_mismatches_that_block(web, saved):
    c = scenario(web)
    saved.add(Mismatch(case_id=c["id"], type="name", doc_a="a", doc_b="b", fix="affidavit"))
    saved.commit()
    assert web.get(url(c)).json()["referrals"] == []


def test_finished_only_at_the_end(web):
    c = scenario(web, "what_if_will_appears")
    assert not c["finished"]
    web.post(url(c, "/shares"))
    assert ok(web.post(url(c, "/triage"), json={"answers": NO | {"will": True}}))["finished"]
