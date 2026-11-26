"""What the outside world must be able to do. The prototype puts fakes behind these;
a real connection would be another class with the same methods."""

from datetime import date
from typing import Protocol


class LandRecords(Protocol):
    def lookup(self, village: str, khata_no: str) -> dict | None: ...


class Filing(Protocol):
    def file(self, case_id: int, draft_sha256: str) -> str:
        """Returns an application number."""


class StatusFeed(Protocol):
    def completed_on(self, application_no: str, stage: str) -> date | None: ...


class Otp(Protocol):
    def send(self, phone: str) -> str: ...
    def verify(self, phone: str, code: str) -> bool: ...


class Bank(Protocol):
    def send(self, dossier_path: str) -> str: ...
