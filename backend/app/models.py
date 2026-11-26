"""Every table, including those first used in later versions, so later versions don't change them."""

from datetime import date, datetime, timezone
from enum import StrEnum

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def now() -> datetime:
    return datetime.now(timezone.utc)


class State(StrEnum):
    CREATED = "CREATED"
    DOCS_UPLOADED = "DOCS_UPLOADED"
    EXTRACTED = "EXTRACTED"
    REVIEWED = "REVIEWED"
    TRIAGED = "TRIAGED"
    SETTLEMENT_OPTIONS = "SETTLEMENT_OPTIONS"  # options and costs explained
    SETTLEMENT_DRAFT = "SETTLEMENT_DRAFT"
    SETTLEMENT_CONSENT = "SETTLEMENT_CONSENT"
    REGISTRATION = "REGISTRATION"
    PREPARING = "PREPARING"
    BLOCKED_MISMATCH = "BLOCKED_MISMATCH"
    CONSENT_PENDING = "CONSENT_PENDING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    FILED = "FILED"
    IN_PROCESS = "IN_PROCESS"
    MUTATED = "MUTATED"
    VALUED = "VALUED"
    DOSSIER_READY = "DOSSIER_READY"
    REFERRED_MEDIATION = "REFERRED_MEDIATION"
    REFERRED_LAWYER = "REFERRED_LAWYER"


class Case(SQLModel, table=True):
    __tablename__ = "cases"
    id: int | None = Field(default=None, primary_key=True)
    title: str
    state: State = State.CREATED
    tier: int | None = None
    triage_flags: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    rule_version: str | None = None
    share_status: str | None = None  # ok | needs_lawyer | incomplete
    share_problems: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    holder_name_hi: str | None = None
    holder_gender: str | None = None
    holder_died_on: date | None = None
    filing_type: str = "succession"  # succession (s.33) | settlement (s.34)
    settlement_option: str | None = None  # what the family chose after seeing options and costs
    settlement_plan: dict | None = Field(default=None, sa_column=Column(JSON))  # plot -> heir, if split by plots
    mediation_outcome: str | None = None  # agreed | not_agreed
    filing_channel: str | None = None  # online | tehsil
    filed_at: datetime | None = None
    application_no: str | None = None
    checks_run_at: datetime | None = None  # "no mismatches" means nothing if checks never ran
    new_record_verified: bool = False
    clock_started_at: datetime | None = None  # simulated tracking: 1 real second = 1 day
    clock_paused_at: datetime | None = None
    clock_paused_seconds: float = 0
    clock_skip_days: int = 0
    story: str = ""
    scenario: str | None = None  # the demo family this case came from
    owner_index: int = 0  # which owner on the khatauni has died
    land_json: dict | None = Field(default=None, sa_column=Column(JSON))
    value_as_of: date | None = None  # fixed for demo families so the numbers never drift
    hint_yes: list[str] = Field(default_factory=list, sa_column=Column(JSON))  # demo: which questions to answer yes
    archived: bool = False  # demo reset hides a case; nothing is deleted, the event log stays whole
    bank_reference: str | None = None
    operator_id: str = Field(default="operator", index=True)
    created_at: datetime = Field(default_factory=now)


class Document(SQLModel, table=True):
    __tablename__ = "documents"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    type: str  # khatauni | death_cert | family_register | aadhaar | dues_receipt | new_khatauni
    source: str = "upload"  # upload | typed
    file_path: str | None = None
    sha256: str | None = None
    picture_id: str | None = None  # of the pixels, to find a recorded reading
    read_note: str | None = None  # which readers were used: LIVE, RECORDED or none
    read_detail: str | None = None
    superseded: bool = False  # a newer photo has replaced it
    data: dict | None = Field(default=None, sa_column=Column(JSON))  # what a supporting paper says
    draft_sha256: str | None = None  # for a registered settlement: which draft was registered


class Extraction(SQLModel, table=True):
    __tablename__ = "extractions"
    __table_args__ = (UniqueConstraint("document_id", "field"),)
    id: int | None = Field(default=None, primary_key=True)
    document_id: int = Field(foreign_key="documents.id", index=True)
    field: str  # e.g. plots[0].khasra_no
    value_reader_a: str | None = None
    value_reader_b: str | None = None
    final_value: str | None = None
    confidence: str = "low"  # high | low
    score: int = 0  # 0-100; below 90 a person must check
    confirmed_by: str | None = None


class Person(SQLModel, table=True):
    __tablename__ = "persons"
    __table_args__ = (UniqueConstraint("case_id", "key"),)
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    key: str
    name_hi: str
    name_en: str | None = None
    relation: str  # to the holder; the holder is on the case
    alive: bool = True
    predeceased: bool | None = None
    married: bool | None = None
    remarried: bool = False
    phone: str | None = None
    lives_in: str | None = None


class Relation(SQLModel, table=True):
    """A grandson is linked to the son he is related through."""
    __tablename__ = "relations"
    parent_id: int = Field(foreign_key="persons.id", primary_key=True)
    child_id: int = Field(foreign_key="persons.id", primary_key=True)
    type: str = "child"  # child | spouse


class TriageAnswer(SQLModel, table=True):
    __tablename__ = "triage_answers"
    case_id: int = Field(foreign_key="cases.id", primary_key=True)
    question_key: str = Field(primary_key=True)
    answer: bool


class Mismatch(SQLModel, table=True):
    __tablename__ = "mismatches"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    type: str
    doc_a: str
    doc_b: str
    value_a: str | None = None
    value_b: str | None = None
    score: int | None = None
    fix: str = ""
    fix_type: str = ""  # affidavit | correction | get_paper
    key: str = ""  # same problem, same key: a problem marked fixed stays fixed when checks run again
    note: str = ""
    blocking: bool = True  # e.g. "area differs from map" goes to the survey office but doesn't stop the case
    status: str = "open"  # open | fixed


class Share(SQLModel, table=True):
    __tablename__ = "shares"
    case_id: int = Field(foreign_key="cases.id", primary_key=True)
    person_id: int = Field(foreign_key="persons.id", primary_key=True)
    share_numerator: int
    share_denominator: int
    rule_id: str | None = None
    section: str | None = None
    reason: str = ""
    flags: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    must_inform: bool = False


class Draft(SQLModel, table=True):
    __tablename__ = "drafts"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    kind: str  # application | settlement | dossier
    content_sha256: str  # of the content, not the PDF bytes (C11)
    pdf_path: str | None = None
    pdf_sha256: str | None = None
    created_at: datetime = Field(default_factory=now)


class Consent(SQLModel, table=True):
    __tablename__ = "consents"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    person_id: int = Field(foreign_key="persons.id")
    draft_kind: str  # application | settlement
    doc_sha256: str
    token: str = Field(unique=True)
    status: str = "pending"  # pending | approved | objected | informed
    reason: str | None = None
    otp_hash: str | None = None
    otp_expires_at: datetime | None = None
    otp_wrong: int = 0
    session_hash: str | None = None  # after the right code: proves it's this heir, for this link only
    otp_verified_at: datetime | None = None
    answered_at: datetime | None = None
    resolved: bool = False  # an objection stays open until mediation ends in agreement


class Approval(SQLModel, table=True):
    __tablename__ = "approvals"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    doc_sha256: str
    person_id: int = Field(foreign_key="persons.id")  # the family member who said yes
    recorded_by: str  # the operator
    approved_at: datetime = Field(default_factory=now)


class Stage(SQLModel, table=True):
    __tablename__ = "stages"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    stage: str
    started_at: datetime | None = None
    expected_days: int
    completed_at: datetime | None = None


class Letter(SQLModel, table=True):
    __tablename__ = "letters"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    kind: str
    stage: str | None = None
    days_late: int = 0
    pdf_path: str | None = None
    decided_by: str | None = None  # the family member who said to send it
    sent_at: datetime | None = None


class Sale(SQLModel, table=True):
    __tablename__ = "sales"
    id: int | None = Field(default=None, primary_key=True)
    village: str = Field(index=True)
    date: date
    area_ha: float
    price: float
    irrigated: bool
    road_access: bool


class ValuationRow(SQLModel, table=True):
    __tablename__ = "valuations"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    low: int
    high: int
    confidence_label: str
    confidence_points: int
    reasons_json: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=now)


class SignIn(SQLModel, table=True):
    """Only a hash of the cookie is kept, so reading the database doesn't let anyone in."""
    __tablename__ = "sign_ins"
    token_hash: str = Field(primary_key=True)
    operator_id: str
    expires_at: datetime


class Event(SQLModel, table=True):
    """Append-only: the database itself refuses to change or delete these (see db.py)."""
    __tablename__ = "events"
    id: int | None = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    type: str
    payload_json: dict = Field(default_factory=dict, sa_column=Column(JSON))
    actor: str
    at: datetime = Field(default_factory=now)
