"""Confirmed fields -> one land record."""

import re

from app.models import Extraction
from app.schemas import Record

OPTIONAL = {"total_area_ha", "remarks"}


def rebuild(fields: list[Extraction]) -> Record:
    out: dict = {"owners": {}, "plots": {}}
    for f in fields:
        if m := re.fullmatch(r"(owners|plots)\[(\d+)\]\.(\w+)", f.field):
            out[m[1]].setdefault(int(m[2]), {})[m[3]] = f.final_value
        elif f.final_value or f.field not in OPTIONAL:
            out[f.field] = f.final_value
    return Record.model_validate(out | {k: [out[k][i] for i in sorted(out[k])] for k in ("owners", "plots")})
