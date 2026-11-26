"""Five questions and one stop-check -> a tier. The most severe answer wins."""

from dataclasses import dataclass

# The pitch's five questions, in its order.
QUESTIONS = {
    "will": "Is there a will, or does anyone claim one?",
    "second_marriage_or_adoption": "Is there a second marriage or an adoption in the family?",
    "informal_sale": "Was any part sold or gifted without registration?",
    "objection": "Is anyone objecting?",
    "informal_split": "Is anyone farming a separate part, or was the land divided by word of mouth?",
}
# Not one of the five: the pitch sends fraud and occupied land to Tier 4, so the operator must rule them out.
STOP_CHECK = {
    "fraud_or_possession": "Does anyone allege fraud, or occupy part of the land against the family's wishes?",
}
ALL_QUESTIONS = QUESTIONS | STOP_CHECK
TIER_NAMES = {1: "Routine", 2: "Agreement", 3: "Disagreement", 4: "Real dispute"}
TIER_IF_YES = {
    "will": 4,
    "fraud_or_possession": 4,
    "objection": 3,
    "informal_split": 2,
    "informal_sale": 2,
    "second_marriage_or_adoption": 2,
}
FLAG_IF_YES = {"informal_sale": "unregistered_transfer", "second_marriage_or_adoption": "lawyer_check"}


@dataclass(frozen=True)
class TriageResult:
    tier: int
    reasons: list[str]  # the question keys that set the tier
    flags: list[str]


def triage(answers: dict[str, bool]) -> TriageResult:
    missing, unknown = ALL_QUESTIONS.keys() - answers.keys(), answers.keys() - ALL_QUESTIONS.keys()
    if missing or unknown:
        raise ValueError(f"missing answers: {sorted(missing)}; unknown answers: {sorted(unknown)}")
    for key, value in answers.items():
        if not isinstance(value, bool):  # the text "no" would count as yes
            raise ValueError(f"answer to {key!r} must be true or false, got {value!r}")
    tier = max((TIER_IF_YES[k] for k, yes in answers.items() if yes), default=1)
    return TriageResult(
        tier=tier,
        reasons=[k for k in ALL_QUESTIONS if answers[k] and TIER_IF_YES[k] == tier],
        flags=[FLAG_IF_YES[k] for k in ALL_QUESTIONS if answers[k] and k in FLAG_IF_YES],
    )
