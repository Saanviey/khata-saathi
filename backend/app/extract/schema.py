"""What a reader returns: the paper as seen. None means "I can't read this", never a guess."""

from pydantic import BaseModel, ConfigDict


class _Read(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReadOwner(_Read):
    name: str | None
    father_name: str | None
    share: str | None


class ReadPlot(_Read):
    khasra_no: str | None
    area_ha: str | None


class ReadKhatauni(_Read):
    village: str | None
    khata_no: str | None
    owners: list[ReadOwner]
    plots: list[ReadPlot]
    total_area_ha: str | None
    remarks: str | None


EMPTY = ReadKhatauni(village=None, khata_no=None, owners=[], plots=[], total_area_ha=None, remarks=None)
