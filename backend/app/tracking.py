"""After filing: where is the application today, is anything late, and is the new record right?

status_on() is pure: give it a day, it says what's done and what's late. So "day 20" can be tested
without waiting 20 seconds.
"""

import re
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction

from sqlmodel import Session, select

from app import names, photos
from app.drafting.render import render
from app.models import Case, Document, Letter, Person, Share, Stage, State
from app.sim import status
from app.state_machine import MoveRefused, log, move

SECONDS_PER_DAY = 1.0
_lock = threading.Lock()


@dataclass(frozen=True)
class StageView:
    id: str
    name: str
    hindi: str
    expected: int
    started_day: int | None
    done_day: int | None
    late_by: int  # days beyond the normal time, 0 if not late


def status_on(day: int) -> list[StageView]:
    out, start = [], 0
    for i, s in enumerate(status.STAGES):
        done = status.finished_on(i)
        if start > day:
            out.append(StageView(s["id"], s["name"], s["hindi"], s["days"], None, None, 0))
        else:
            finished = done if done <= day else None
            took = (finished if finished is not None else day) - start
            out.append(StageView(s["id"], s["name"], s["hindi"], s["days"], start, finished, max(0, took - s["days"])))
        start = done
    return out


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(t: datetime) -> datetime:
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def sim_day(case: Case) -> int:
    if case.clock_started_at is None:
        return 0
    until = _aware(case.clock_paused_at) if case.clock_paused_at else _now()
    seconds = (until - _aware(case.clock_started_at)).total_seconds() - case.clock_paused_seconds
    total = sum(status.ACTUAL)
    return min(total, int(seconds / SECONDS_PER_DAY) + case.clock_skip_days)


def start(db: Session, case: Case, actor: str) -> None:
    move(db, case, State.IN_PROCESS, actor)
    for s in status.STAGES:
        db.add(Stage(case_id=case.id, stage=s["id"], expected_days=s["days"]))
    case.clock_started_at = _now()
    db.add(case)
    log(db, case, "tracking_started", actor, {"simulated": True, "speed": "1 second = 1 day"})
    db.commit()


def sync(db: Session, case: Case) -> None:
    """Write down what has happened since we last looked: finished stages, a late stage, the order."""
    if case.state != State.IN_PROCESS:
        return
    with _lock:
        db.refresh(case)
        day = sim_day(case)
        rows = {r.stage: r for r in db.exec(select(Stage).where(Stage.case_id == case.id))}
        for v in status_on(day):
            row = rows[v.id]
            if v.started_day is not None and row.started_at is None:
                row.started_at = _now()
                db.add(row)
            if v.done_day is not None and row.completed_at is None:
                row.completed_at = _now()
                db.add(row)
                log(db, case, "stage_done", "system:status", {"stage": v.name, "day": v.done_day, "simulated": True})
            if v.late_by:
                letter = db.exec(select(Letter).where(Letter.case_id == case.id, Letter.stage == v.id)).first()
                if letter is None:
                    db.add(Letter(case_id=case.id, kind="follow_up", stage=v.id, days_late=v.late_by))
                    log(db, case, "stage_late", "system:status", {"stage": v.name, "day": day, "normal_days": v.expected})
                elif not letter.sent_at and letter.days_late != v.late_by:
                    letter.days_late = v.late_by  # the letter always says how late it is today
                    db.add(letter)
        if all(r.completed_at for r in rows.values()) and not _new_record(db, case):
            from app.sim.records import issue_new_khatauni
            issue_new_khatauni(db, case)
            log(db, case, "order_passed", "system:status", {"day": day, "simulated": True})
        db.commit()


def pause(db: Session, case: Case, actor: str) -> None:
    if case.clock_paused_at is None:
        case.clock_paused_at = _now()
    db.add(case)
    db.commit()


def resume(db: Session, case: Case, actor: str) -> None:
    if case.clock_paused_at is not None:
        case.clock_paused_seconds += (_now() - _aware(case.clock_paused_at)).total_seconds()
        case.clock_paused_at = None
    db.add(case)
    db.commit()


def skip_to_next(db: Session, case: Case, actor: str) -> None:
    """Demo control: jump to the end of the stage now running."""
    if case.state != State.IN_PROCESS:
        raise MoveRefused(case.state, case.state, ["nothing is being tracked"])
    day = sim_day(case)
    nxt = next((status.finished_on(i) for i in range(len(status.STAGES)) if status.finished_on(i) > day), None)
    if nxt is not None:
        case.clock_skip_days += nxt - day
        db.add(case)
        log(db, case, "clock_skipped", actor, {"to_day": nxt, "simulated": True})
        db.commit()
    sync(db, case)


def letter_pdf(db: Session, case: Case, letter_id: int) -> bytes:
    letter = db.get(Letter, letter_id)
    if letter is None or letter.case_id != case.id:
        raise ValueError("no such letter")
    stage = next(s for s in status.STAGES if s["id"] == letter.stage)
    return render("followup", {"application_no": case.application_no, "stage": stage["name"], "hindi": stage["hindi"],
                               "normal_days": stage["days"], "days_late": letter.days_late, "village": case.title},
                  photos.folder() / "tmp-letter.pdf")


def send_letter(db: Session, case: Case, letter_id: int, person_key: str, actor: str) -> None:
    """The family decides; the operator records it. Sending is SIMULATED."""
    letter = db.get(Letter, letter_id)
    person = db.exec(select(Person).where(Person.case_id == case.id, Person.key == person_key)).first()
    if letter is None or letter.case_id != case.id or person is None:
        raise ValueError("no such letter or person")
    if letter.sent_at:
        raise ValueError("already sent")
    letter.decided_by, letter.sent_at = person.name_hi, _now()
    db.add(letter)
    log(db, case, "letter_sent", actor, {"decided_by": person_key, "stage": letter.stage, "simulated": True})
    db.commit()


def read_new_record(db: Session, case: Case, actor: str) -> list[dict]:
    """Both readers read the new khatauni; only what they agree on counts as read."""
    from app.reading import read_picture
    doc = _new_record(db, case)
    if case.state != State.IN_PROCESS or doc is None:
        raise MoveRefused(case.state, case.state, ["the new khatauni hasn't arrived yet"])
    readings = read_picture(photos.load(doc.file_path, doc.sha256))
    seen = {r.field: (r.value or r.a or r.b, not r.flagged) for r in readings.fields}  # value, both agreed

    def rows(kind, a, b):
        idx = sorted({int(k.split("[")[1].split("]")[0]) for k in seen if k.startswith(f"{kind}[")})
        return [(seen.get(f"{kind}[{i}].{a}", (None, False))[0], seen.get(f"{kind}[{i}].{b}", (None, False))[0],
                 seen.get(f"{kind}[{i}].{a}", (None, False))[1] and seen.get(f"{kind}[{i}].{b}", (None, False))[1]) for i in idx]
    lines = check_new_record(db, case, rows("owners", "name", "share"), rows("plots", "khasra_no", "area_ha"))
    doc.data = (doc.data or {}) | {"check": lines, "reader": readings.note}
    db.add(doc)
    log(db, case, "new_khatauni_read", actor, {"ok": all(x["result"] == "ok" for x in lines), "reader": readings.note})
    db.commit()
    _settle(db, case, doc, actor)
    return lines


def confirm_line(db: Session, case: Case, index: int, actor: str) -> None:
    """A line the readers couldn't read: the operator looked at the paper and it says what was filed."""
    doc = _new_record(db, case)
    lines = [dict(x) for x in (doc.data or {}).get("check") or []] if doc else None  # a copy: edited in place, the database wouldn't notice
    if not lines or not 0 <= index < len(lines) or lines[index]["result"] != "unsure":
        raise ValueError("only lines one reader couldn't confirm can be checked by hand")
    lines[index] = lines[index] | {"result": "ok", "saw": f"checked on the paper by {actor}"}
    doc.data = doc.data | {"check": lines}
    db.add(doc)
    log(db, case, "new_khatauni_line_checked", actor, {"line": lines[index]["what"]})
    db.commit()
    _settle(db, case, doc, actor)


def _settle(db: Session, case: Case, doc: Document, actor: str) -> None:
    if all(x["result"] == "ok" for x in doc.data["check"]):
        case.new_record_verified = True
        db.add(case)
        db.commit()
        move(db, case, State.MUTATED, actor)


def reissue(db: Session, case: Case, wrong: bool, actor: str) -> None:
    """Demo: the tehsil issues the record again (wrong=True: with a clerk's mistake, to show the check)."""
    from app.sim.records import issue_new_khatauni
    old = _new_record(db, case)
    if case.state != State.IN_PROCESS or old is None:
        raise MoveRefused(case.state, case.state, ["the new khatauni hasn't arrived yet"])
    old.superseded = True
    db.add(old)
    issue_new_khatauni(db, case, wrong)
    log(db, case, "new_khatauni_reissued", actor, {"with_a_mistake": wrong, "simulated": True})
    db.commit()


def view(db: Session, case: Case) -> dict | None:
    if case.state not in (State.FILED, State.IN_PROCESS) and not db.exec(select(Stage).where(Stage.case_id == case.id)).first():
        return None
    sync(db, case)
    day = sim_day(case)
    doc = _new_record(db, case)
    letters = list(db.exec(select(Letter).where(Letter.case_id == case.id)))
    return {
        "started": case.clock_started_at is not None, "day": day, "paused": case.clock_paused_at is not None,
        "total_days": sum(status.ACTUAL),
        "stages": [vars(v) for v in status_on(day)] if case.clock_started_at else [],
        "letters": [{"id": x.id, "stage": next(s["name"] for s in status.STAGES if s["id"] == x.stage),
                     "days_late": x.days_late, "decided_by": x.decided_by, "sent": x.sent_at is not None} for x in letters],
        "new_record": {"arrived": True, "check": (doc.data or {}).get("check"), "reader": (doc.data or {}).get("reader"),
                       "photo_version": doc.id} if doc else None,
    }


def new_record_photo(db: Session, case: Case) -> bytes:
    doc = _new_record(db, case)
    if doc is None:
        raise ValueError("no new khatauni yet")
    return photos.load_bytes(doc.file_path, doc.sha256)


def _new_record(db: Session, case: Case) -> Document | None:
    return db.exec(select(Document).where(Document.case_id == case.id, Document.type == "new_khatauni",
                                          Document.superseded == False).order_by(Document.id.desc())).first()  # noqa: E712


def expected_owners(db: Session, case: Case) -> list[tuple[str, Fraction]]:
    shares = [s for s in db.exec(select(Share).where(Share.case_id == case.id)) if s.share_numerator]
    return [(db.get(Person, s.person_id).name_hi, Fraction(s.share_numerator, s.share_denominator)) for s in shares]


def check_new_record(db: Session, case: Case, owners: list[tuple[str | None, str | None, bool]],
                     plots: list[tuple[str | None, str | None, bool]]) -> list[dict]:
    """Does the new khatauni say what was filed? Per heir and per plot: ok, wrong, missing, or unsure
    (only one reader saw it: a person must look). sure = both readers agreed."""
    from app.cases import load_record
    old = load_record(db, case)
    def bare(n):  # "शान्ति देवी पत्नी" -> "शान्ति देवी": a reader sometimes keeps the relation word
        return re.sub(r"\s+(पत्नी|पुत्री|पुत्र|माता|पिता)$", "", n.strip()) if n else n
    owners = [(bare(n), s, sure) for n, s, sure in owners]
    lines, unused = [], list(owners)
    for name, share in expected_owners(db, case):
        found = next((o for o in unused if o[0] and names.compare(o[0], name).kind == "same"), None)
        if found is None:
            lines.append({"what": f"{name} {share}", "result": "missing", "saw": None})
            continue
        unused.remove(found)
        try:
            same_share = found[1] is not None and Fraction(found[1]) == share
        except (ValueError, ZeroDivisionError):
            same_share = False
        result = ("ok" if found[2] else "unsure") if same_share else "wrong" if found[1] else "unsure"
        lines.append({"what": f"{name} {share}", "result": result, "saw": f"{found[0]} {found[1]}"})
    filed_names = [n for n, _ in expected_owners(db, case)]
    lines += [{"what": "(not filed)", "result": "wrong", "saw": f"{n} {s}"} for n, s, _ in unused  # a second reading of
              if n and not any(names.compare(n, f).kind == "same" for f in filed_names)]  # a filed heir isn't a new owner
    got = {(k, a): sure for k, a, sure in plots}
    for p in old.plots:
        key = (p.khasra_no, str(p.area_ha))
        lines.append({"what": f"plot {p.khasra_no}, {p.area_ha} ha",
                      "result": ("ok" if got[key] else "unsure") if key in got else "missing", "saw": None})
    return lines
