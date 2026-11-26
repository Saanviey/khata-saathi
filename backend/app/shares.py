"""Family tree -> exact default shares, with the section behind each one.

Deliberately refuses to decide anything it has no rule for: it answers "needs_lawyer" instead.
"""

from dataclasses import dataclass, field, replace
from fractions import Fraction
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

RULES_DIR = Path(__file__).resolve().parent.parent / "rules"

SPOUSE_AND_BLOOD = {"wife", "son", "daughter", "mother", "father", "brother", "sister"}
# People who can only matter through someone else ("of"), e.g. a grandson through his father.
THROUGH_OTHERS = {
    "grandson", "granddaughter", "great_grandchild", "sons_widow",
    "daughters_son", "daughters_daughter", "brothers_son", "brothers_daughter", "sisters_son",
    "sisters_daughter",
}
RELATIONS = SPOUSE_AND_BLOOD | THROUGH_OTHERS
FEMALE = {"wife", "daughter", "mother", "sister"}


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    section: str
    citation: str
    kinds: list[str]


class Principle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section: str
    text: str


class RuleBook(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str
    state: str
    law: str
    lawyer_checked: bool
    status: Literal["current_default", "proposed"]
    disclaimer: str
    groups: list[Group]
    principles: dict[str, Principle]


def load_rules(version: str = "up_v1") -> RuleBook:
    return RuleBook.model_validate(yaml.safe_load((RULES_DIR / f"{version}.yaml").read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Holder:
    gender: Literal["male", "female"] | None
    alive: bool = False


@dataclass(frozen=True)
class Relative:
    key: str
    relation: str
    alive: bool = True
    predeceased: bool | None = None  # if dead: did they die BEFORE the holder?
    married: bool | None = None  # needed for daughters and sisters
    remarried: bool = False  # for wives and mothers
    of: str | None = None  # for a grandson etc.: the person they are related through


@dataclass(frozen=True)
class ShareLine:
    key: str
    share: Fraction
    reason: str
    rule_id: str | None = None
    section: str | None = None
    label: str = ""  # "Default under [law], not a ruling"
    flags: tuple[str, ...] = ()
    must_inform: bool = False  # left out by the rule, so they must be told


@dataclass(frozen=True)
class ShareResult:
    status: Literal["ok", "needs_lawyer", "incomplete"]
    rule_version: str
    disclaimer: str
    lines: list[ShareLine] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


def kind_of(p: Relative) -> str:
    if p.relation == "wife":
        return "widow"
    if p.relation in {"daughter", "sister"}:
        return f"{'married' if p.married else 'unmarried'}_{p.relation}"
    return p.relation


def _missing_facts(holder: Holder, people: list[Relative]) -> list[str]:
    out = []
    if holder.gender is None:
        out.append("holder: gender not given")
    for p in people:
        if not p.alive and p.predeceased is None:
            out.append(f"{p.key}: did they die before or after the holder?")
        if p.alive and p.relation in {"daughter", "sister"} and p.married is None:
            out.append(f"{p.key}: married or not?")
        if p.relation in THROUGH_OTHERS and p.of is None:
            out.append(f"{p.key}: which family member are they related through?")
    return out


def _check_input(holder: Holder, people: list[Relative]) -> dict[str, Relative]:
    by_key = {p.key: p for p in people}
    if len(by_key) != len(people):
        raise ValueError("two people have the same key")
    if holder.gender not in {"male", "female", None}:  # "Female" must never count as a man
        raise ValueError(f"unknown gender {holder.gender!r}")
    if holder.alive:
        raise ValueError("the landholder is alive: nothing to inherit yet")
    for p in people:
        if p.relation not in RELATIONS:
            raise ValueError(f"{p.key}: unknown relation {p.relation!r}")
        if p.of is not None and p.of not in by_key:
            raise ValueError(f"{p.key}: related through {p.of!r}, who is not in the family")
        seen, q = set(), p
        while q.of is not None:
            if q.key in seen:
                raise ValueError(f"{p.key}: family tree goes in a circle")
            seen.add(q.key)
            q = by_key[q.of]
    return by_key


def _chain(p: Relative, by_key: dict[str, Relative]) -> list[Relative]:
    """The people between p and the holder, nearest to p first."""
    out = []
    while p.of is not None:
        p = by_key[p.of]
        out.append(p)
    return out


def compute_shares(holder: Holder, people: list[Relative], rules: RuleBook) -> ShareResult:
    by_key = _check_input(holder, people)

    def result(status, problems=(), lines=()):
        return ShareResult(status, rules.version, rules.disclaimer, list(lines), list(problems))

    if missing := _missing_facts(holder, people):
        return result("incomplete", missing)
    if holder.gender == "female":
        return result("needs_lawyer", ["The holder is a woman: s.109-110 apply, which this tool does not decide"])

    problems = []
    for p in people:
        if not p.alive and not p.predeceased:
            problems.append(f"{p.key} died after the holder: their share may pass to their own heirs")
        if p.alive and p.relation in THROUGH_OTHERS:
            chain = _chain(p, by_key)
            if chain[-1].relation == "son" and not any(link.alive for link in chain):
                problems.append(f"{p.key} may take the share of a son who died first (per stirpes)")
    if problems:
        return result("needs_lawyer", problems)

    living = [p for p in people if p.alive]
    remarried = [p for p in living if p.relation in {"wife", "mother"} and p.remarried]
    eligible = [p for p in living if p not in remarried]

    winners, group = [], None
    for group in rules.groups:
        winners = [p for p in eligible if kind_of(p) in group.kinds]
        if winners:
            break
    if not winners:
        return result("needs_lawyer", ["No heir in the groups this tool knows: a later clause may apply"])
    if any(p.relation == "brother" for p in winners) or "brother" in group.kinds:
        through_brother = [
            p.key for p in living
            if p.relation in THROUGH_OTHERS and (c := _chain(p, by_key))[-1].relation == "brother" and not c[-1].alive
        ]
        if through_brother:
            return result("needs_lawyer", [f"{k} may take through a brother who died first" for k in through_brother])

    widows = [p for p in winners if p.relation == "wife"]
    units = len(winners) - len(widows) + (1 if widows else 0)
    lines = []
    for p in living:
        if p in winners:
            unit = Fraction(1, units)
            share = unit / len(widows) if p in widows else unit
            lines.append(ShareLine(
                p.key, share, group.citation, group.id, group.section,
                flags=("may_end_s109",) if p.relation in FEMALE else (),
            ))
        elif p in remarried:
            rule = rules.principles["remarried"]
            lines.append(ShareLine(p.key, Fraction(0), rule.text, None, rule.section, must_inform=True))
        elif p.relation in THROUGH_OTHERS:
            nearer = next((x for x in _chain(p, by_key) if x.alive), None)
            why = f"{nearer.key} is alive and comes first" if nearer else f"{group.section} heirs come first"
            lines.append(ShareLine(p.key, Fraction(0), why, None, rules.principles["order"].section))
        else:
            rule = rules.principles["order"]
            why = f"{group.section} heirs exist ({group.citation.lower()}). {rule.text}"
            lines.append(ShareLine(p.key, Fraction(0), why, None, rule.section, must_inform=True))
    if sum(line.share for line in lines) != 1:
        raise AssertionError("shares do not add up to 1")
    lines = [replace(x, label=f"Default under {rules.law}, {x.section}, not a ruling") for x in lines]
    return result("ok", lines=lines)
