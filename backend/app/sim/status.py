"""SIMULATED status feed: the tehsil has no open connection, so a script plays the stages.
A real feed would answer the same question: on which day did each stage finish?"""

from pathlib import Path

import yaml

CONFIG = yaml.safe_load((Path(__file__).resolve().parents[2] / "config" / "stages.yaml").read_text(encoding="utf-8"))
STAGES = CONFIG["stages"]
ACTUAL = CONFIG["demo_actual_days"]


def finished_on(index: int) -> int:
    """Day (since filing) the stage finishes in the demo script."""
    return sum(ACTUAL[: index + 1])
