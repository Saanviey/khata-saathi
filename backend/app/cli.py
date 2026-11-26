"""uv run python -m app.cli run-case ../data/families/ram_pal.json"""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError
from sqlmodel import Session, select

from app.case_manager import next_step
from app.cases import run_family
from app.db import open_db
from app.models import Event, Mismatch
from app.schemas import FamilyFile
from app.state_machine import MoveRefused
from app.triage import TIER_NAMES

FLAG_TEXT = {"may_end_s109": "may pass to another heir on death, marriage or remarriage (s.109)"}


def rupees(n: int) -> str:
    """800000 -> ₹8,00,000"""
    s = str(abs(n))
    head, tail = s[:-3], s[-3:]
    while len(head) > 2:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return f"{'-' if n < 0 else ''}₹{head + ',' if head else ''}{tail}"


def show(fam: FamilyFile, case, shares, tri, value, events, notes) -> None:
    people = {p.key: p for p in fam.people}
    print(f"{fam.title}\n{'=' * len(fam.title)}")
    if fam.story:
        print(fam.story)
    if fam.holder.died_on:
        print(f"! record is outdated: it still names {fam.holder.name_hi}, who died on {fam.holder.died_on}")
    for problem in fam.record.problems():
        print(f"! record: {problem}")
    for note in notes:
        print(f"! {note.type}: {note.fix}")
    if tri:
        because = f", because of: {', '.join(tri.reasons)}" if tri.reasons else ", all answers no"
        print(f"\nTRIAGE  Tier {tri.tier} {TIER_NAMES[tri.tier]}{because}")
        for f in tri.flags:
            print(f"  ! {f}")
    print(f"\nSHARES  rules {shares.rule_version} (illustrative), status {shares.status}")
    for problem in shares.problems:
        print(f"  ! {problem}")
    for x in shares.lines:
        p = people[x.key]
        where = f", lives in {p.lives_in}" if p.lives_in else ""
        print(f"  {str(x.share):>5}  {p.name_hi} ({p.relation}{where})\n         {x.label}\n         {x.reason}")
        for f in x.flags:
            print(f"         ! {FLAG_TEXT[f]}")
        if x.must_inform:
            print("         left out by the rule: must be told why, privately")
    print("  every heir is told privately about free legal aid")
    print(f"  {shares.disclaimer}")
    if value:
        land = fam.land
        thin = value.base_only
        amount = f"{rupees(value.base)} (base only)" if thin else f"{rupees(value.low)} to {rupees(value.high)}"
        score = f"only {value.n} sales" if thin else f"{value.points}/10 points"
        print(f"\nVALUE  {amount}   confidence {value.label} ({score})")
        print(f"  {'irrigated' if land.irrigated else 'not irrigated'}, {land.road_distance_m} m from road")
        middle = f", middle price {rupees(value.middle_price_per_ha)}/ha" if value.middle_price_per_ha else ""
        print(f"  base {rupees(value.base)} (circle rate x area); {value.n} sales{middle}; weight {value.weight:.2f}")
        for r in value.reasons:
            print(f"  {r}")
        if land.local_prices_per_ha:
            said = ", ".join(rupees(x) for x in land.local_prices_per_ha)
            print(f"  locals say per ha: {said} (informal, not used in the maths)")
        for n in value.notes:
            print(f"  ! {n}")
        print(f"  safe loan once pledgeable: {rupees(value.lendable_once_pledgeable)}  (made-up sales data)")
    step = next_step(case)
    print(f"\nSTATE  {case.state}")
    print(f"NEXT   {step.pitch_step}: {step.action}" + (f"   (waits for: {step.waits_for})" if step.waits_for else ""))
    for e in events:
        p = e.payload_json
        print(f"  {e.id:>2} {e.actor:15} {e.type}" + (f": {p['from']} -> {p['to']}" if "to" in p else ""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    rc = sub.add_parser("run-case", help="run one family file")
    rc.add_argument("file", type=Path)
    rc.add_argument("--db", help="keep the result, e.g. khata.db (default: in memory)")
    args = parser.parse_args(argv)
    try:
        fam = FamilyFile.model_validate(json.loads(args.file.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as e:
        print(f"can't read {args.file}: {e}", file=sys.stderr)
        return 2
    except ValidationError as e:
        print(f"{args.file} has mistakes:", file=sys.stderr)
        for err in e.errors():
            print(f"  {'.'.join(map(str, err['loc']))}: {err['msg']}", file=sys.stderr)
        return 2
    engine = open_db(f"sqlite:///{args.db}" if args.db else "sqlite://")
    with Session(engine) as db:
        try:
            case, shares, tri, value = run_family(db, fam)
        except (ValueError, MoveRefused) as e:
            print(f"stopped: {e}", file=sys.stderr)
            return 1
        events = list(db.exec(select(Event).where(Event.case_id == case.id).order_by(Event.id)))
        notes = list(db.exec(select(Mismatch).where(Mismatch.case_id == case.id)))
        show(fam, case, shares, tri, value, events, notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
