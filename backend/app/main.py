"""The web API. Routes only pass things along: every rule lives in the modules they call, and is checked there."""

import json
import os
import threading
from typing import Literal
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

from fastapi import Cookie, Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import StrictBool
from sqlmodel import Session, select

from app import auth, bank, cases, consent, explain, papers, photos, prepare, reading, settlement, tracking, tts, views
from app.db import open_db
from app.models import Case, State
from app.state_machine import khatauni_doc
from app.schemas import FamilyFile, FamilyIn, LandIn, Record, Strict, Text
from app.shares import RELATIONS
from app.state_machine import MoveRefused, move
from app.triage import QUESTIONS, STOP_CHECK, TIER_NAMES

ROOT = Path(__file__).resolve().parents[2]
FAMILIES = ROOT / "data" / "families"
DIST = ROOT / "frontend" / "dist"


class SignInBody(Strict):
    operator: str
    pin: str


class NewCase(Strict):
    title: Text


class Answers(Strict):
    answers: dict[str, StrictBool]


class MoveBody(Strict):
    to: State


class FieldValue(Strict):
    field: str
    value: str


class Row(Strict):
    kind: Literal["owners", "plots"]


class Paper(Strict):
    kind: str
    data: dict


class Answer(Strict):
    person: str
    answer: str


class Person_(Strict):
    person: str


class Filing(Strict):
    channel: Literal["online", "tehsil"]


class Choice(Strict):
    option: str
    plan: dict[str, str] | None = None


class Deed(Strict):
    deed_no: str


class Code(Strict):
    code: str


class HeirAnswer(Strict):
    answer: str
    reason: str | None = None


class Clock(Strict):
    action: Literal["start", "pause", "resume", "skip"]


class SendLetter(Strict):
    person: str


class Reissue(Strict):
    wrong: StrictBool


class Mediation(Strict):
    agreed: StrictBool


def create_app(db_url: str | None = None) -> FastAPI:
    app = FastAPI(title="Khata Saathi")
    engine = open_db(db_url or os.environ.get("KHATA_DB", f"sqlite:///{ROOT / 'backend' / 'khata.db'}"))
    one_writer = threading.Lock()
    with Session(engine) as db:
        cases.load_sales(db)

    def get_db(request: Request) -> Iterator[Session]:
        """One change at a time, so two clicks can't both pass the same check."""
        # Reading a photo takes seconds, so that route takes the lock itself, only to save.
        writing = request.method not in ("GET", "HEAD") and not request.url.path.endswith("/read")
        if writing:
            one_writer.acquire()
        try:
            with Session(engine) as db:
                yield db
        finally:
            if writing:
                one_writer.release()

    Db = Annotated[Session, Depends(get_db)]

    def signed_in(db: Db, khata_session: Annotated[str | None, Cookie()] = None) -> str:
        operator = auth.operator_for(db, khata_session)
        if operator is None:
            raise HTTPException(401, "please sign in")
        return operator

    Operator = Annotated[str, Depends(signed_in)]

    def own_case(case_id: int, db: Db, operator: Operator) -> Case:
        case = db.get(Case, case_id)
        if case is None or case.operator_id != operator:  # someone else's case looks like no case
            raise HTTPException(404, "no such case")
        return case

    Mine = Annotated[Case, Depends(own_case)]

    @app.exception_handler(MoveRefused)
    def _refused(_, e: MoveRefused):
        return JSONResponse({"problems": e.reasons}, 409)

    @app.exception_handler(consent.LinkProblem)
    def _link(_, e: consent.LinkProblem):
        return JSONResponse({"problems": [str(e)]}, 403)

    @app.exception_handler(ValueError)
    def _bad_value(_, e: ValueError):
        return JSONResponse({"problems": [str(e)]}, 422)

    @app.exception_handler(RequestValidationError)
    def _bad_shape(_, e: RequestValidationError):
        def where(loc):
            """("body", "plots", 0, "area_ha") -> "plots 1 area ha": people count from 1."""
            return " ".join(str(x + 1) if isinstance(x, int) else x.replace("_", " ") for x in loc if x != "body")
        return JSONResponse({"problems": [f"{where(x['loc'])}: {x['msg']}" for x in e.errors()]}, 422)

    @app.exception_handler(HTTPException)
    def _http(_, e: HTTPException):
        return JSONResponse({"problems": [e.detail]}, e.status_code)

    # --- front door
    @app.post("/api/signin")
    def signin(body: SignInBody, response: Response, db: Db):
        try:
            token = auth.sign_in(db, body.operator, body.pin)
        except auth.Locked:
            raise HTTPException(429, "too many wrong tries, wait a minute")
        if token is None:
            raise HTTPException(401, "wrong name or PIN")
        response.set_cookie(auth.COOKIE, token, httponly=True, samesite="strict", max_age=auth.HOURS * 3600)
        return {"operator": body.operator}

    @app.post("/api/signout")
    def signout(response: Response, db: Db, khata_session: Annotated[str | None, Cookie()] = None):
        auth.sign_out(db, khata_session)
        response.delete_cookie(auth.COOKIE)
        return {}

    @app.get("/api/me")
    def me(operator: Operator):
        return {"id": operator} | {k: auth.operators()[operator][k] for k in ("name", "place")}

    @app.get("/api/setup")
    def setup(_: Operator):
        """Wording and choices the screens need."""
        return {
            "questions": QUESTIONS, "stop_check": STOP_CHECK, "tiers": TIER_NAMES, "relations": sorted(RELATIONS),
            "villages": sorted(cases.circle_rates()),
            "scenarios": [
                {"name": p.stem, "title": json.loads(p.read_text(encoding="utf-8"))["title"]}
                for p in sorted(FAMILIES.glob("*.json"), key=lambda p: (p.stem != "ram_pal", not p.stem.startswith("what_if"), p.stem))
            ],
        }

    # --- photo
    @app.post("/api/cases/{case_id}/photo")
    def add_photo(case: Mine, db: Db, operator: Operator, photo: Annotated[UploadFile, File()]):
        reading.add_photo(db, case, photo.file.read(photos.MAX_BYTES + 1), f"operator:{operator}")
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}/photo")
    def get_photo(case: Mine, db: Db):
        doc = khatauni_doc(db, case)
        if doc is None or doc.file_path is None:
            raise HTTPException(404, "no photo")
        return Response(photos.load_bytes(doc.file_path, doc.sha256), media_type="image/png",
                        headers={"Cache-Control": "private, no-store"})

    @app.post("/api/cases/{case_id}/read")
    def read_photo(case: Mine, db: Db, operator: Operator):
        doc = khatauni_doc(db, case)
        if case.state != State.DOCS_UPLOADED or doc is None or doc.file_path is None:
            raise MoveRefused(case.state, State.EXTRACTED, ["there is no unread photo"])
        doc_id, picture = doc.id, photos.load(doc.file_path, doc.sha256)
        db.rollback()  # let go of the database while the readers work
        readings = reading.read_picture(picture)
        with one_writer:
            db.refresh(case)
            reading.save_readings(db, case, doc_id, readings, f"operator:{operator}")
            return views.case_view(db, case)

    @app.put("/api/cases/{case_id}/field")
    def put_field(body: FieldValue, case: Mine, db: Db, operator: Operator):
        reading.confirm(db, case, body.field, body.value, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/rows")
    def add_row(body: Row, case: Mine, db: Db, operator: Operator):
        reading.add_row(db, case, body.kind, f"operator:{operator}")
        return views.case_view(db, case)

    @app.delete("/api/cases/{case_id}/rows/{kind}/{n}")
    def delete_row(kind: Literal["owners", "plots"], n: int, case: Mine, db: Db, operator: Operator):
        reading.remove_row(db, case, kind, n, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/review")
    def finish_review(case: Mine, db: Db, operator: Operator):
        reading.finish_review(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    def explanation(db: Session, case: Case) -> tuple[str, str]:
        record = cases.load_record(db, case)
        if record is None:
            raise MoveRefused(case.state, case.state, ["confirm the record first"])
        died = case.holder_died_on.isoformat() if case.holder_died_on else None
        return explain.explain(record, case.holder_name_hi, died)

    @app.get("/api/cases/{case_id}/explain")
    def get_explanation(case: Mine, db: Db):
        text, by = explanation(db, case)
        return {"text": text, "by": by}

    @app.get("/api/cases/{case_id}/speak")
    def speak(case: Mine, db: Db):
        try:
            sound, media = tts.speak(explanation(db, case)[0])
        except tts.NoVoice as e:
            raise HTTPException(503, str(e))
        return Response(sound, media_type=media, headers={"Cache-Control": "private, no-store"})

    # --- prepare (V4)
    def pdf(data: bytes, name: str) -> Response:
        return Response(data, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{name}"', "Cache-Control": "private, no-store"})

    @app.post("/api/cases/{case_id}/papers")
    def add_paper(body: Paper, case: Mine, db: Db, operator: Operator):
        papers.add_paper(db, case, body.kind, body.data, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/demo-papers")
    def demo_papers(case: Mine, db: Db, operator: Operator, register: bool = False):
        """Demo only: Ram Pal's papers as in the pitch (register=true adds the missing family register)."""
        if case.scenario is None:
            raise MoveRefused(case.state, case.state, ["only for demo cases"])
        found = [("family_register", papers.DEMO_REGISTER)] if register else papers.demo_papers(case.scenario)
        for kind, data in found:
            papers.add_paper(db, case, kind, data, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/checks")
    def run_checks(case: Mine, db: Db, operator: Operator):
        papers.run_checks(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/problems/{problem_id}/fixed")
    def fixed(problem_id: int, case: Mine, db: Db, operator: Operator):
        papers.mark_fixed(db, case, problem_id, f"operator:{operator}")
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}/problems/{problem_id}/affidavit")
    def affidavit(problem_id: int, case: Mine, db: Db):
        return pdf(prepare.affidavit_pdf(db, case, problem_id), "affidavit.pdf")

    @app.post("/api/cases/{case_id}/draft")
    def draft(case: Mine, db: Db, operator: Operator):
        prepare.make_draft(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}/draft")
    def draft_pdf(case: Mine, db: Db):
        d = prepare._latest_draft(db, case, "application")
        if d is None:
            raise HTTPException(404, "no draft yet")
        return pdf(photos.unseal((photos.folder() / d.pdf_path).read_bytes()), "application.pdf")

    @app.post("/api/cases/{case_id}/ask-family")
    def ask_family(case: Mine, db: Db, operator: Operator):
        prepare.ask_family(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/answers")
    def answer(body: Answer, case: Mine, db: Db, operator: Operator):
        prepare.record_answer(db, case, body.person, body.answer, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/approval")
    def approval(body: Person_, case: Mine, db: Db, operator: Operator):
        prepare.approve(db, case, body.person, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/file")
    def file(body: Filing, case: Mine, db: Db, operator: Operator):
        prepare.file(db, case, body.channel, f"operator:{operator}")
        return views.case_view(db, case)

    # --- Tier 2, 3, 4 (V5)
    @app.post("/api/cases/{case_id}/settlement")
    def choose(body: Choice, case: Mine, db: Db, operator: Operator):
        settlement.choose(db, case, body.option, body.plan, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/settlement/ask")
    def settlement_ask(case: Mine, db: Db, operator: Operator):
        settlement.draft_and_ask(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}/settlement/draft")
    def settlement_pdf(case: Mine, db: Db):
        d = prepare._latest_draft(db, case, "settlement")
        if d is None:
            raise HTTPException(404, "no settlement draft yet")
        return pdf(photos.unseal((photos.folder() / d.pdf_path).read_bytes()), "settlement.pdf")

    @app.post("/api/cases/{case_id}/registration")
    def registration(body: Deed, case: Mine, db: Db, operator: Operator):
        settlement.record_registration(db, case, body.deed_no, f"operator:{operator}")
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}/referral")
    def referral(case: Mine, db: Db):
        return pdf(settlement.referral_pdf(db, case), "case-summary.pdf")

    # --- the heir's own page: no operator sign-in, only the link and a one-time code
    @app.get("/api/heir/{token}")
    def heir_hello(token: str, db: Db):
        consent._link(db, token)
        return {"ok": True}

    @app.post("/api/heir/{token}/code")
    def heir_code(token: str, db: Db):
        return {"code": consent.send_code(db, token), "simulated": True}

    @app.post("/api/heir/{token}/verify")
    def heir_verify(token: str, body: Code, db: Db):
        return {"session": consent.verify(db, token, body.code)}

    @app.get("/api/heir/{token}/view")
    def heir_view(token: str, db: Db, x_heir_session: Annotated[str | None, Header()] = None):
        return consent.heir_view(db, token, x_heir_session)

    @app.get("/api/heir/{token}/draft")
    def heir_draft(token: str, db: Db, x_heir_session: Annotated[str | None, Header()] = None):
        d = consent.heir_draft(db, token, x_heir_session)
        return pdf(photos.unseal((photos.folder() / d.pdf_path).read_bytes()), "draft.pdf")

    @app.post("/api/heir/{token}/answer")
    def heir_answer(token: str, body: HeirAnswer, db: Db, x_heir_session: Annotated[str | None, Header()] = None):
        consent.answer(db, token, x_heir_session, body.answer, body.reason)
        return consent.heir_view(db, token, x_heir_session)

    # --- tracking (V6)
    @app.post("/api/cases/{case_id}/clock")
    def clock(body: Clock, case: Mine, db: Db, operator: Operator):
        actor = f"operator:{operator}"
        {"start": tracking.start, "pause": tracking.pause, "resume": tracking.resume, "skip": tracking.skip_to_next}[body.action](db, case, actor)
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}/letters/{letter_id}")
    def letter(letter_id: int, case: Mine, db: Db):
        return pdf(tracking.letter_pdf(db, case, letter_id), "follow-up-letter.pdf")

    @app.post("/api/cases/{case_id}/letters/{letter_id}/send")
    def send_letter(letter_id: int, body: SendLetter, case: Mine, db: Db, operator: Operator):
        tracking.send_letter(db, case, letter_id, body.person, f"operator:{operator}")
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}/new-record/photo")
    def new_record_photo(case: Mine, db: Db):
        return Response(tracking.new_record_photo(db, case), media_type="image/png", headers={"Cache-Control": "private, no-store"})

    @app.post("/api/cases/{case_id}/new-record/read")
    def read_new_record(case: Mine, db: Db, operator: Operator):
        tracking.read_new_record(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/new-record/lines/{index}")
    def confirm_line(index: int, case: Mine, db: Db, operator: Operator):
        tracking.confirm_line(db, case, index, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/new-record/reissue")
    def reissue(body: Reissue, case: Mine, db: Db, operator: Operator):
        tracking.reissue(db, case, body.wrong, f"operator:{operator}")
        return views.case_view(db, case)

    # --- value + hand off (V7)
    @app.post("/api/cases/{case_id}/value")
    def save_value(case: Mine, db: Db, operator: Operator):
        bank.value(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/dossier")
    def dossier(case: Mine, db: Db, operator: Operator):
        bank.make_dossier(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}/dossier")
    def dossier_pdf(case: Mine, db: Db):
        d = prepare._latest_draft(db, case, "dossier")
        if d is None:
            raise HTTPException(404, "no bank file yet")
        return pdf(photos.unseal((photos.folder() / d.pdf_path).read_bytes()), "bank-file.pdf")

    @app.post("/api/cases/{case_id}/send-to-bank")
    def to_bank(case: Mine, db: Db, operator: Operator):
        bank.send_to_bank(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/demo/clear")
    def clear_demo(db: Db, operator: Operator):
        """Demo reset: hide this operator's demo cases. Nothing is deleted; the event log can't be."""
        hidden = 0
        for c in db.exec(select(Case).where(Case.operator_id == operator, Case.scenario != None, Case.archived == False)):  # noqa: E711, E712
            c.archived = True
            db.add(c)
            hidden += 1
        db.commit()
        return {"hidden": hidden}

    # --- cases
    @app.get("/api/cases")
    def list_cases(db: Db, operator: Operator):
        mine = db.exec(select(Case).where(Case.operator_id == operator, Case.archived == False).order_by(Case.id.desc()))  # noqa: E712
        return [views.summary(c) for c in mine]

    @app.post("/api/cases", status_code=201)
    def new_case(body: NewCase, db: Db, operator: Operator):
        return views.case_view(db, cases.create_case(db, body.title, f"operator:{operator}"))

    @app.post("/api/scenarios/{name}", status_code=201)
    def load_scenario(name: str, db: Db, operator: Operator):
        """A demo family with its record, people and land filled in. The questions are left to the operator."""
        known = {p.stem: p for p in FAMILIES.glob("*.json")}  # never builds a path from what was typed
        if name not in known:
            raise HTTPException(404, "no such scenario")
        fam = FamilyFile.model_validate_json(known[name].read_text(encoding="utf-8"))
        actor = f"operator:{operator}"
        case = cases.create_case(db, fam.title, actor)
        case.story, case.value_as_of, case.scenario = fam.story, fam.as_of, name
        case.hint_yes = [k for k, yes in fam.triage.items() if yes]
        cases.save_typed_record(db, case, fam.record, actor)
        cases.save_family(db, case, fam.holder, fam.people, actor)
        cases.save_land(db, case, fam.land, actor)
        return views.case_view(db, case)

    @app.post("/api/scenarios/{name}/photo", status_code=201)
    def start_from_photo(name: str, db: Db, operator: Operator):
        """The demo from its first step: only the photo, nothing read yet."""
        if name != "ram_pal":
            raise HTTPException(404, "no photo for this family")
        fam = FamilyFile.model_validate_json((FAMILIES / "ram_pal.json").read_text(encoding="utf-8"))
        actor = f"operator:{operator}"
        case = cases.create_case(db, f"{fam.title}, from the photo", actor)
        case.story, case.value_as_of, case.scenario = fam.story, fam.as_of, name
        reading.add_photo(db, case, (ROOT / "data" / "samples" / "ram_pal_photo.png").read_bytes(), actor)
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/demo-family")
    def demo_family(case: Mine, db: Db, operator: Operator):
        """Saves typing five people in a three-minute demo."""
        if case.scenario is None:
            raise MoveRefused(case.state, case.state, ["only for demo cases"])
        fam = FamilyFile.model_validate_json((FAMILIES / f"{case.scenario}.json").read_text(encoding="utf-8"))
        actor = f"operator:{operator}"
        cases.save_family(db, case, fam.holder, fam.people, actor)
        cases.save_land(db, case, fam.land, actor)
        return views.case_view(db, case)

    @app.get("/api/cases/{case_id}")
    def get_case(case: Mine, db: Db):
        return views.case_view(db, case)

    @app.put("/api/cases/{case_id}/record")
    def put_record(body: Record, case: Mine, db: Db, operator: Operator):
        cases.save_typed_record(db, case, body, f"operator:{operator}")
        return views.case_view(db, case)

    @app.put("/api/cases/{case_id}/family")
    def put_family(body: FamilyIn, case: Mine, db: Db, operator: Operator):
        record = cases.load_record(db, case)
        if record and body.holder.owner_index >= len(record.owners):
            raise ValueError("the khatauni has no such owner")
        cases.save_family(db, case, body.holder, body.people, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/shares")
    def preview(case: Mine, db: Db, operator: Operator):
        cases.preview_shares(db, case, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/triage")
    def answer_triage(body: Answers, case: Mine, db: Db, operator: Operator):
        cases.save_triage(db, case, body.answers, f"operator:{operator}")
        cases.route(db, case, "system:triage")
        return views.case_view(db, case)

    @app.put("/api/cases/{case_id}/land")
    def put_land(body: LandIn, case: Mine, db: Db, operator: Operator):
        cases.save_land(db, case, body, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/mediation")
    def mediation(body: Mediation, case: Mine, db: Db, operator: Operator):
        cases.record_mediation(db, case, body.agreed, f"operator:{operator}")
        return views.case_view(db, case)

    @app.post("/api/cases/{case_id}/move")
    def make_move(body: MoveBody, case: Mine, db: Db, operator: Operator):
        move(db, case, body.to, f"operator:{operator}")
        return views.case_view(db, case)

    @app.api_route("/api/{_rest:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
    def no_such_route(_rest: str):
        raise HTTPException(404, "no such page")

    if DIST.is_dir():
        app.mount("/", StaticFiles(directory=DIST, html=True))
    return app
