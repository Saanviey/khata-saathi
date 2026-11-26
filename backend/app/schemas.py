"""Shapes of the data that comes in. Unknown fields are refused, so a typo can't be ignored."""

import re
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, field_validator, model_validator

from app.shares import RELATIONS
from app.triage import ALL_QUESTIONS

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Owner(Strict):
    name: Text
    father_name: Text
    share: str = "1/1"

    @field_validator("share")
    @classmethod
    def _is_fraction(cls, v: str) -> str:
        try:
            ok = 0 < Fraction(v) <= 1
        except ZeroDivisionError:  # "1/0"
            ok = False
        if not ok:
            raise ValueError("share must be above 0 and at most 1")
        return v


class PlotRow(Strict):
    khasra_no: str
    area_ha: Decimal = Field(gt=0)

    @field_validator("khasra_no")
    @classmethod
    def _looks_right(cls, v: str) -> str:
        if not re.fullmatch(r"[0-9]+(/[0-9]+)*[क-हA-Za-z]?", v):
            raise ValueError("khasra number looks wrong")
        return v


class Record(Strict):
    village: Text
    khata_no: Text
    owners: list[Owner] = Field(min_length=1)
    plots: list[PlotRow] = Field(min_length=1)
    total_area_ha: Decimal | None = None
    remarks: str = ""

    @field_validator("plots")
    @classmethod
    def _each_plot_once(cls, v: list[PlotRow]) -> list[PlotRow]:
        numbers = [p.khasra_no for p in v]
        if len(set(numbers)) != len(numbers):
            raise ValueError("the same khasra number appears twice")
        return v

    def problems(self) -> list[str]:
        """Things wrong on the paper itself. Not errors: the paper may really say this."""
        out = []
        shares = sum(Fraction(o.share) for o in self.owners)
        if shares != 1:
            out.append(f"owners' shares add up to {shares}, not 1")
        area = sum(p.area_ha for p in self.plots)
        if self.total_area_ha is not None and area != self.total_area_ha:
            out.append(f"plots add up to {area} ha, the record says {self.total_area_ha}")
        return out

    def flat(self) -> dict[str, str]:
        out = {"village": self.village, "khata_no": self.khata_no}
        for i, o in enumerate(self.owners):
            out |= {f"owners[{i}].{k}": v for k, v in o.model_dump().items()}
        for i, p in enumerate(self.plots):
            out |= {f"plots[{i}].khasra_no": p.khasra_no, f"plots[{i}].area_ha": str(p.area_ha)}
        if self.total_area_ha is not None:
            out["total_area_ha"] = str(self.total_area_ha)
        if self.remarks:
            out["remarks"] = self.remarks
        return out


class HolderIn(Strict):
    name_hi: Text
    owner_index: int = Field(default=0, ge=0)  # which owner on the khatauni has died
    gender: Literal["male", "female"] | None = None
    died_on: date | None = None


class PersonIn(Strict):
    key: Text
    name_hi: Text
    name_en: str | None = None
    relation: str
    alive: StrictBool = True
    predeceased: StrictBool | None = None
    married: StrictBool | None = None
    remarried: StrictBool = False
    of: str | None = None
    phone: str | None = None
    lives_in: str | None = None

    @field_validator("relation")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in RELATIONS:
            raise ValueError(f"unknown relation, use one of {sorted(RELATIONS)}")
        return v


class LandIn(Strict):
    """The pitch's plot details and "2-3 locals". Market, use and locals are shown, never used in the maths."""
    irrigated: StrictBool
    road_distance_m: int = Field(ge=0)
    market_km: float | None = Field(default=None, ge=0)
    use: str | None = None
    local_prices_per_ha: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=3)
    area_differs_from_map: StrictBool = False


class FamilyIn(Strict):
    holder: HolderIn
    people: list[PersonIn]


class FamilyFile(Strict):
    title: str
    story: str = ""
    record: Record
    holder: HolderIn
    people: list[PersonIn]
    triage: dict[str, StrictBool]
    land: LandIn
    as_of: date | None = None

    @field_validator("triage")
    @classmethod
    def _all_questions(cls, v: dict[str, bool]) -> dict[str, bool]:
        if v.keys() != ALL_QUESTIONS.keys():
            missing, unknown = ALL_QUESTIONS.keys() - v.keys(), v.keys() - ALL_QUESTIONS.keys()
            raise ValueError(f"missing answers: {sorted(missing)}; unknown answers: {sorted(unknown)}")
        return v

    @model_validator(mode="after")
    def _holder_is_on_the_record(self) -> "FamilyFile":
        if self.holder.owner_index >= len(self.record.owners):
            raise ValueError("holder.owner_index: the khatauni has no such owner")
        return self
