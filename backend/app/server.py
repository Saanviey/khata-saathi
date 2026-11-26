"""uv run uvicorn app.server:app"""

import os
from pathlib import Path


def load_env(path: Path) -> None:
    """KEY=value lines from khata-saathi/.env. Anything already set wins."""
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, eq, value = line.strip().partition("=")
            if eq and value and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))


load_env(Path(__file__).resolve().parents[2] / ".env")

from app.main import create_app  # noqa: E402

app = create_app()
