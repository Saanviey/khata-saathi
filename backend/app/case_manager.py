"""The case manager: looks at where a case is and picks the next step, the tool for it, and who must say yes.

Plain code, so the choice is the same every time and can be tested. It only suggests: moving a case
still goes through state_machine.move(), and anything marked "waits_for" needs that person first.
"""

from dataclasses import dataclass

from sqlmodel import Session

from app.models import Case, State
from app.state_machine import options

S = State


@dataclass(frozen=True)
class Step:
    pitch_step: str  # Read | Triage | Prepare | Track | Value + hand off | Stop
    action: str
    tool: str | None
    waits_for: str | None  # None: the system can do it alone
    arrives: str | None = None  # the version that builds this step's tool; None means it works now


PLAN: dict[State, Step] = {
    S.CREATED: Step("Read", "Photograph or type the khatauni", "reader", "operator"),
    S.DOCS_UPLOADED: Step("Read", "Read the photo with both readers", "reader", None),
    S.EXTRACTED: Step("Read", "Confirm the fields the readers disagree on", "reader", "operator"),
    S.REVIEWED: Step("Triage", "Build the family tree and ask the five questions", "rules", "family"),
    S.TRIAGED: Step("Triage", "Send the case down its tier's path", "rules", None),
    S.SETTLEMENT_OPTIONS: Step("Prepare", "Explain options and costs (stamp duty, registration)", "form maker", "family"),
    S.SETTLEMENT_DRAFT: Step("Prepare", "Draft the family settlement and send each heir a link", "form maker", None),
    S.SETTLEMENT_CONSENT: Step("Prepare", "Every heir answers on the settlement, on their own phone", "consent links", "heirs"),
    S.REGISTRATION: Step("Prepare", "Register the settlement at the sub-registrar", None, "family"),
    S.PREPARING: Step("Prepare", "Check the papers and draft the application", "name matcher", None),
    S.BLOCKED_MISMATCH: Step("Prepare", "Fix the mismatches (affidavit or correction)", "form maker", "family"),
    S.CONSENT_PENDING: Step("Prepare", "Every heir answers on the draft, on their own phone", "consent links", "heirs"),
    S.AWAITING_APPROVAL: Step("Prepare", "Family approves, then file online or at the tehsil", "filing", "family"),
    S.FILED: Step("Track", "Start tracking the application", "status feed", "operator"),
    S.IN_PROCESS: Step("Track", "Follow the stages, alert when one is late", "status feed", "tehsil"),
    S.MUTATED: Step("Value + hand off", "Value the land with a confidence score", "value engine", None),
    S.VALUED: Step("Value + hand off", "Check the bank's list and make the bank file", "form maker", None),
    S.DOSSIER_READY: Step("Value + hand off", "Hand the file to the bank; its valuer and lawyer decide", "bank", "bank"),
    S.REFERRED_MEDIATION: Step("Triage", "Neutral summary, free mediation (Lok Adalat, legal aid)", "form maker", "family"),
    S.REFERRED_LAWYER: Step("Stop", "Hand the organised file to a lawyer; free legal aid if eligible", "form maker", "lawyer"),
}


def next_step(case: Case) -> Step:
    return PLAN[case.state]


def blocked_by(db: Session, case: Case) -> list[str]:
    """Why no move is possible yet. Empty when at least one is."""
    choices = options(db, case)
    if any(c.allowed for c in choices):
        return []
    return sorted({r for c in choices for r in c.reasons if not r.startswith(("nobody", "the draft has not", "no open"))})
