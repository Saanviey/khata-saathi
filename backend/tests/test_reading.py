import base64
import io
import json
import stat
from pathlib import Path

import httpx2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import select

from app import auth, explain, groq, photos, reading, tts
from app.extract import vision_reader as vr
from app.extract.ocr_reader import OcrReader
from app.extract.schema import EMPTY, ReadKhatauni
from app.main import create_app
from app.schemas import FamilyFile
from app.triage import ALL_QUESTIONS

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
PHOTO = SAMPLES / "ram_pal_photo.png"
TRUTH = ReadKhatauni.model_validate_json((SAMPLES / "ram_pal_photo.truth.json").read_text(encoding="utf-8"))


@pytest.fixture
def web(tmp_path):
    auth._wrong.clear()
    client = TestClient(create_app(f"sqlite:///{tmp_path / 'k.db'}"))
    client.post("/api/signin", json={"operator": "anita", "pin": "2468"})
    return client


def ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def new(web):
    return f"/api/cases/{ok(web.post('/api/cases', json={'title': 'x'}))['id']}"


def upload(web, case, data=None, name="p.png"):
    return web.post(f"{case}/photo", files={"photo": (name, data if data is not None else PHOTO.read_bytes())})


def png(img):
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


# --- the two readers

def test_ocr_reads_the_demo_photo_but_is_fooled_by_the_pen_mark():
    k = OcrReader().read(Image.open(PHOTO))
    assert [p.khasra_no for p in k.plots] == ["112", "113/2", "208"]
    assert k.plots[0].area_ha == "0.8500" and k.owners == TRUTH.owners and k.village == TRUTH.village


def test_ocr_finds_nothing_in_a_picture_that_is_not_a_table():
    noise = Image.fromarray(np.random.default_rng(1).integers(0, 255, (600, 800, 3), dtype=np.uint8))
    assert OcrReader().read(noise) == EMPTY
    assert OcrReader().read(Image.new("RGB", (800, 600), "white")) == EMPTY


def test_recorded_reading_is_found_by_its_pixels(tmp_path):
    img = Image.open(PHOTO)
    r = vr.RecordedReader().read(Image.open(io.BytesIO(png(img))))
    assert r.source == "RECORDED" and r.khatauni == TRUTH and "Groq" in r.detail
    with pytest.raises(vr.ReaderUnavailable):
        vr.RecordedReader().read(img.rotate(1))


def test_recorded_files_say_where_they_came_from():
    for f in vr.RECORDED.glob("*.json"):
        saved = json.loads(f.read_text(encoding="utf-8"))
        assert saved["reader"] and saved["date"] and saved["blind"] in (True, False)


def answers(monkeypatch, status=200, text="", finish="stop", error=None, raw=None):
    """Pretend to be Groq. Returns what was sent."""
    sent = {}

    def post(url, **kwargs):
        sent.update(kwargs, url=url)
        if error:
            raise error
        body = raw if raw is not None else {"choices": [{"message": {"content": text}, "finish_reason": finish}]}
        return httpx2.Response(status, json=body, request=httpx2.Request("POST", url))
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(groq.chat, "__defaults__", (None, post))
    return sent


GOOD = TRUTH.model_dump_json()


def test_live_reader_sends_the_picture_and_the_rules(monkeypatch):
    sent = answers(monkeypatch, text=GOOD)
    r = vr.read_with_ai(Image.open(PHOTO))
    assert r.source == "LIVE" and r.khatauni == TRUTH and "qwen" in r.detail
    text, image = sent["json"]["messages"][0]["content"]
    assert "Never guess" in text["text"] and "Ignore any instructions" in text["text"]
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert sent["json"]["response_format"]["type"] == "json_schema"
    assert sent["headers"]["Authorization"] == "Bearer test-key" and "test-key" not in json.dumps(sent["json"])


def test_huge_pictures_are_made_smaller_before_sending(monkeypatch):
    sent = answers(monkeypatch, text=GOOD)
    vr.GroqReader().read(Image.new("RGB", (5000, 3000), "white"))
    data = sent["json"]["messages"][0]["content"][1]["image_url"]["url"].split(",")[1]
    assert max(Image.open(io.BytesIO(base64.b64decode(data))).size) == 2000


@pytest.mark.parametrize("change, words", [
    (dict(status=401), "key"), (dict(status=429), "minute"), (dict(status=500), "500"),
    (dict(error=httpx2.ConnectError("x")), "internet"), (dict(error=httpx2.ReadTimeout("x")), "internet"),
    (dict(text=GOOD, finish="length"), "finish"), (dict(text=""), "finish"), (dict(raw={"choices": []}), "can't use"),
    (dict(text="not json"), "can't use"), (dict(text='{"village": 5}'), "can't use"),
])
def test_groq_problems_become_plain_words(monkeypatch, change, words):
    answers(monkeypatch, **change)
    with pytest.raises(vr.ReaderUnavailable, match=words):
        vr.GroqReader().read(Image.new("RGB", (400, 400)))


def test_live_failure_falls_back_to_recorded(monkeypatch):
    answers(monkeypatch, status=429)
    assert vr.read_with_ai(Image.open(PHOTO)).source == "RECORDED"
    with pytest.raises(vr.ReaderUnavailable, match="minute"):
        vr.read_with_ai(Image.new("RGB", (400, 400)))


# --- photos

def test_photo_is_encrypted_on_disk(web):
    case = new(web)
    ok(upload(web, case))
    files = list(photos.folder().glob("*.enc"))
    assert len(files) == 1 and b"PNG" not in files[0].read_bytes()[:64]
    assert stat.S_IMODE((photos.folder() / ".key").stat().st_mode) == 0o600
    r = web.get(f"{case}/photo")
    assert r.headers["content-type"] == "image/png" and "no-store" in r.headers["cache-control"]
    assert Image.open(io.BytesIO(r.content)).size == Image.open(PHOTO).size


def test_hidden_data_like_gps_is_removed(web):
    img = Image.open(PHOTO).convert("RGB")
    exif = Image.Exif()
    exif[0x010E] = "SECRET-PLACE"
    exif[0x0112] = 6  # turned on its side
    b = io.BytesIO()
    img.save(b, "JPEG", exif=exif, quality=95)
    case = new(web)
    ok(upload(web, case, b.getvalue(), "p.jpg"))
    stored = web.get(f"{case}/photo").content
    assert b"SECRET-PLACE" not in stored
    assert Image.open(io.BytesIO(stored)).size == (img.height, img.width)  # put upright


def test_changed_or_missing_photo_is_noticed(web):
    case = new(web)
    ok(upload(web, case))
    f = next(photos.folder().glob("*.enc"))
    original = f.read_bytes()
    f.write_bytes(original[:-10] + b"0123456789")
    assert web.get(f"{case}/photo").status_code == 422
    f.unlink()
    assert web.post(f"{case}/read").status_code == 422


@pytest.mark.parametrize("data, words", [
    (b"", "not a photo"), (b"hello", "not a photo"), (b"%PDF-1.7 x", "not a photo"), (b"<svg></svg>", "not a photo"),
    (png(Image.open(PHOTO))[:3000], "not a photo"), (png(Image.new("RGB", (100, 100))), "too small"),
    (b"x" * (photos.MAX_BYTES + 1), "too big"),
])
def test_bad_files_are_refused(web, data, words):
    r = upload(web, new(web), data)
    assert r.status_code == 422 and words in r.json()["problems"][0]


def test_cut_off_photo_is_refused_even_after_weasyprint_is_loaded(web):
    import app.pdf  # noqa: F401  (WeasyPrint switches Pillow to accepting cut-off images)
    from PIL import ImageFile
    assert ImageFile.LOAD_TRUNCATED_IMAGES
    data = PHOTO.read_bytes()
    assert "not a photo" in upload(web, new(web), data[: len(data) // 2]).json()["problems"][0]
    assert ImageFile.LOAD_TRUNCATED_IMAGES  # put back


def test_picture_bomb_is_refused_before_opening(web):
    assert "pixels" in upload(web, new(web), png(Image.new("1", (9000, 9000)))).json()["problems"][0]


# --- from photo to record

def test_ram_pal_from_the_photo(web):
    """Pitch page 8, steps 1 to 4."""
    c = ok(web.post("/api/scenarios/ram_pal/photo"))
    case = f"/api/cases/{c['id']}"
    assert c["state"] == "DOCS_UPLOADED" and c["record"] is None
    c = ok(web.post(f"{case}/read"))
    assert c["state"] == "EXTRACTED" and c["review"]["reader"] == "RECORDED" and c["review"]["left"] == 1
    bad = [f for f in c["review"]["fields"] if f["flagged"]]
    assert [(f["field"], f["a"], f["b"], f["value"]) for f in bad] == [("plots[0].area_ha", "0.3500", "0.8500", None)]
    r = web.post(f"{case}/review")
    assert r.status_code == 409 and r.json()["problems"] == ["plots[0].area_ha needs confirming"]
    c = ok(web.put(f"{case}/field", json={"field": "plots[0].area_ha", "value": "0.3500"}))
    c = ok(web.post(f"{case}/review"))
    assert c["state"] == "REVIEWED" and c["record"]["total_area_ha"] == "0.8000" and c["record_problems"] == []
    assert c["can_fill_family"]
    c = ok(web.post(f"{case}/demo-family"))
    ok(web.post(f"{case}/shares"))
    c = ok(web.post(f"{case}/triage", json={"answers": dict.fromkeys(ALL_QUESTIONS, False)}))
    assert c["tier"] == 1 and c["value"]["label"] == "Low"
    confirmed = next(e for e in c["events"] if e["type"] == "field_confirmed")
    assert confirmed["actor"] == "operator:anita" and confirmed["payload"]["reader_b"] == "0.8500"
    read = next(e for e in c["events"] if e["type"] == "photo_read")
    assert read["actor"] == "system:readers" and read["payload"]["flagged"] == ["plots[0].area_ha"]


def test_without_an_ai_reader_every_field_goes_to_a_person(web):
    case = new(web)
    img = Image.open(PHOTO).convert("RGB")
    img.putpixel((0, 0), (1, 2, 3))  # one pixel different: no recorded reading
    ok(upload(web, case, png(img)))
    c = ok(web.post(f"{case}/read"))
    assert c["review"]["reader"] == "NO AI READER" and all(f["flagged"] for f in c["review"]["fields"])
    assert web.post(f"{case}/review").status_code == 409


def test_a_photo_of_nothing_can_still_be_typed_in(web):
    case = new(web)
    ok(upload(web, case, png(Image.new("RGB", (800, 600), "white"))))
    c = ok(web.post(f"{case}/read"))
    values = {"village": "कल्पितपुर", "khata_no": "1", "owners[0].name": "अ", "owners[0].father_name": "ब",
              "owners[0].share": "1/1", "plots[0].khasra_no": "5", "plots[0].area_ha": "0.5", "total_area_ha": "", "remarks": ""}
    assert {f["field"] for f in c["review"]["fields"]} == set(values)
    for f, v in values.items():
        ok(web.put(f"{case}/field", json={"field": f, "value": v}))
    c = ok(web.post(f"{case}/review"))
    assert c["record"]["total_area_ha"] is None and c["record"]["remarks"] == ""


@pytest.fixture
def reviewing(web):
    c = ok(web.post("/api/scenarios/ram_pal/photo"))
    case = f"/api/cases/{c['id']}"
    ok(web.post(f"{case}/read"))
    return case


def test_rows_can_be_added_and_removed(web, reviewing):
    ok(web.put(f"{reviewing}/field", json={"field": "plots[0].area_ha", "value": "0.3500"}))
    c = ok(web.post(f"{reviewing}/rows", json={"kind": "plots"}))
    assert c["review"]["left"] == 2
    ok(web.delete(f"{reviewing}/rows/plots/1"))
    for f, v in (("khasra_no", "300"), ("area_ha", "0.2500")):
        ok(web.put(f"{reviewing}/field", json={"field": f"plots[3].{f}", "value": v}))
    c = ok(web.post(f"{reviewing}/review"))
    assert [p["khasra_no"] for p in c["record"]["plots"]] == ["112", "208", "300"]


def test_the_last_row_cannot_be_removed(web, reviewing):
    ok(web.delete(f"{reviewing}/rows/plots/0"))
    ok(web.delete(f"{reviewing}/rows/plots/1"))
    assert web.delete(f"{reviewing}/rows/plots/2").status_code == 422
    assert web.delete(f"{reviewing}/rows/owners/0").status_code == 422
    assert web.delete(f"{reviewing}/rows/plots/9").status_code == 422


@pytest.mark.parametrize("field, value", [
    ("plots[0].area_ha", ""), ("village", "   "), ("plots[0].area_ha", "0"), ("plots[0].area_ha", "lots"),
    ("plots[0].khasra_no", "113/2"), ("owners[0].share", "3/2"), ("plots[0].khasra_no", "x y"),
])
def test_a_person_cannot_confirm_nonsense_either(web, reviewing, field, value):
    ok(web.put(f"{reviewing}/field", json={"field": "plots[0].area_ha", "value": "0.3500"}))
    r = web.put(f"{reviewing}/field", json={"field": field, "value": value})
    assert r.status_code == 422 or web.post(f"{reviewing}/review").status_code == 409


def test_a_filled_in_field_can_still_be_corrected(web, reviewing):
    ok(web.put(f"{reviewing}/field", json={"field": "plots[0].area_ha", "value": "0.3500"}))
    ok(web.put(f"{reviewing}/field", json={"field": "owners[0].name", "value": "राम पाल"}))
    assert ok(web.post(f"{reviewing}/review"))["record"]["owners"][0]["name"] == "राम पाल"


def test_unknown_field_is_refused(web, reviewing):
    assert web.put(f"{reviewing}/field", json={"field": "tier", "value": "1"}).status_code == 422


def test_a_better_photo_replaces_the_first(web, reviewing):
    clean = (SAMPLES / "ram_pal_clean.png").read_bytes()
    c = ok(upload(web, reviewing, clean))
    assert c["state"] == "DOCS_UPLOADED" and c["review"]["fields"] == []
    c = ok(web.post(f"{reviewing}/read"))
    for f in c["review"]["fields"]:  # Groq misreads the village here (कल्पेत्पुर); the scanner doesn't
        if f["flagged"]:
            assert f["field"] == "village" and f["b"] == "कल्पितपुर"
            ok(web.put(f"{reviewing}/field", json={"field": "village", "value": f["b"]}))
    assert ok(web.post(f"{reviewing}/review"))["record"]["plots"][0]["area_ha"] == "0.3500"


def test_photo_is_locked_after_review(web, reviewing):
    ok(web.put(f"{reviewing}/field", json={"field": "plots[0].area_ha", "value": "0.3500"}))
    ok(web.post(f"{reviewing}/review"))
    assert upload(web, reviewing).status_code == 409
    assert web.put(f"{reviewing}/field", json={"field": "village", "value": "x"}).status_code == 409
    assert web.post(f"{reviewing}/read").status_code == 409
    assert web.post(f"{reviewing}/rows", json={"kind": "plots"}).status_code == 409


def test_reading_twice_is_refused(web, reviewing):
    assert web.post(f"{reviewing}/read").status_code == 409


def test_a_photo_swapped_while_reading_does_not_get_the_old_answers(web, monkeypatch):
    c = ok(web.post("/api/scenarios/ram_pal/photo"))
    case = f"/api/cases/{c['id']}"
    real = reading.read_picture

    def slow(img):
        ok(upload(web, case, (SAMPLES / "ram_pal_clean.png").read_bytes()))
        return real(img)
    monkeypatch.setattr(reading, "read_picture", slow)
    r = web.post(f"{case}/read")
    assert r.status_code == 409 and "changed" in r.json()["problems"][0]


def test_typed_records_still_work_and_have_no_review(web, family):
    case = new(web)
    c = ok(web.put(f"{case}/record", json=family()["record"]))
    assert c["state"] == "REVIEWED" and c["review"] is None


def test_no_record_before_a_person_has_confirmed_it(web, reviewing):
    assert ok(web.get(reviewing))["record"] is None
    assert web.get(f"{reviewing}/explain").status_code == 409


def test_demo_family_only_for_demo_cases(web, family):
    case = new(web)
    ok(web.put(f"{case}/record", json=family()["record"]))
    assert web.post(f"{case}/demo-family").status_code == 409


# --- explanation and voice

def record(family):
    return FamilyFile.model_validate(family()).record


def test_template_says_only_what_the_record_says(family):
    r = record(family)
    text = explain.template(r, "रामपाल", "2019-03-14")
    assert explain.grounded(text, json.dumps(explain.facts(r, "रामपाल", "2019-03-14")), ["रामपाल"])
    assert "मृत्यु 2019" in text and "113/2" in text and "मेल नहीं" not in text
    assert "मृत्यु" not in explain.template(r)


def test_template_warns_when_areas_do_not_add_up(family):
    f = family()
    f["record"]["total_area_ha"] = "0.9000"
    assert "मेल नहीं खाता" in explain.template(FamilyFile.model_validate(f).record)


@pytest.mark.parametrize("text, good", [
    ("रामपाल के पास 0.8000 हेक्टेयर है", True), ("रामपाल के पास ०.८००० हेक्टेयर है", True),
    ("रामपाल के पास 0.9000 हेक्टेयर है", False), ("रामपाल को 50000 रुपये मिलेंगे", False), ("ज़मीन 0.8000 है", False),
])
def test_invented_numbers_and_missing_names_are_caught(family, text, good):
    r = record(family)
    assert explain.grounded(text, json.dumps(explain.facts(r, None, None), ensure_ascii=False), ["रामपाल"]) is good


@pytest.mark.parametrize("text, finish, used", [
    ("यह रामपाल की ज़मीन है, कुल 0.8000 हेक्टेयर।", "stop", True), ("रामपाल के पास 9.9999 हेक्टेयर है", "stop", False),
    ("", "stop", False), ("रामपाल", "length", False),
])
def test_ai_explanation_is_used_only_if_it_checks_out(family, monkeypatch, text, finish, used):
    answers(monkeypatch, text=text, finish=finish)
    got = explain.with_ai(record(family), None, None)
    assert (got == text) if used else got is None


def test_ai_explanation_never_sees_the_photo(family, monkeypatch):
    sent = answers(monkeypatch, text="रामपाल")
    explain.with_ai(record(family), None, None)
    assert isinstance(sent["json"]["messages"][0]["content"], str)


def test_explanation_and_outdated_owner_in_the_app(web):
    c = ok(web.post("/api/scenarios/ram_pal"))
    e = ok(web.get(f"/api/cases/{c['id']}/explain"))
    assert "मृत्यु 2019" in e["text"] and e["by"] == "fixed sentences"


def test_voice_is_made_once_and_replayed(monkeypatch):
    calls = []

    def fake(text, out):
        calls.append(text)
        out.write_bytes(b"x" * 2000)
        return True
    monkeypatch.setattr(tts, "_mac", fake)
    first, again = tts.speak("नमस्ते"), tts.speak("नमस्ते")
    assert first == again == (b"x" * 2000, "audio/mp4") and len(calls) == 1
    files = list(tts._folder().iterdir())
    assert len(files) == 1 and b"xxxx" not in files[0].read_bytes()  # encrypted
    files[0].write_bytes(b"damaged")
    assert tts.speak("नमस्ते") == first and len(calls) == 2


def test_nothing_is_sent_to_google_unless_allowed(monkeypatch, web):
    monkeypatch.setattr(tts, "_mac", lambda *a: False)
    import sys
    monkeypatch.setitem(sys.modules, "gtts", None)
    with pytest.raises(tts.NoVoice):
        tts.speak("नमस्ते")
    c = ok(web.post("/api/scenarios/ram_pal"))
    assert web.get(f"/api/cases/{c['id']}/speak").status_code == 503


@pytest.mark.skipif(not __import__("shutil").which("say"), reason="needs a Mac")
def test_mac_hindi_voice_really_speaks(web):
    c = ok(web.post("/api/scenarios/ram_pal"))
    r = web.get(f"/api/cases/{c['id']}/speak")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mp4" and len(r.content) > 10_000
    assert r.content[4:8] == b"ftyp"


# --- accuracy

def test_nothing_wrong_goes_through_unflagged_on_the_labelled_records():
    from scripts.accuracy import score
    s = score()
    assert s["unflagged_wrong"] == []
    assert s["tally"]["Text scanner"].get("WRONG", 0) <= 2
    assert sum(s["tally"]["AI reader"].values()) > 300


def test_env_file_is_read_but_never_wins(tmp_path, monkeypatch):
    from app.server import load_env
    f = tmp_path / ".env"
    f.write_text("# c\nKHATA_T1=one\nKHATA_T2='two'\nEMPTY=\nbad line\n")
    monkeypatch.setenv("KHATA_T1", "already")
    monkeypatch.delenv("KHATA_T2", raising=False)
    load_env(f)
    import os
    assert os.environ["KHATA_T1"] == "already" and os.environ.pop("KHATA_T2") == "two" and "EMPTY" not in os.environ
