import json
from pathlib import Path

import pytest
from sqlmodel import Session

from app.db import open_db

FAMILIES = Path(__file__).resolve().parents[2] / "data" / "families"


@pytest.fixture
def db():
    with Session(open_db()) as session:
        yield session


@pytest.fixture
def family():
    """family("ram_pal", **changes) -> the file's content as a dict that can be edited."""
    return lambda name="ram_pal": json.loads((FAMILIES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def no_outside_world(monkeypatch, tmp_path):
    """Tests never use a real key, the real photo folder, or the internet."""
    for name in ("GROQ_API_KEY", "KHATA_ALLOW_GTTS", "KHATA_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("KHATA_UPLOADS", str(tmp_path / "uploads"))
    monkeypatch.setenv("KHATA_AUDIO", str(tmp_path / "audio"))


@pytest.fixture(autouse=True, scope="session")
def remember_ocr():
    """Reading the same picture again gives the same answer, so do it once. Saves minutes."""
    from app.extract.ocr_reader import OcrReader
    from app.extract.vision_reader import picture_id
    real, seen = OcrReader.read, {}

    def read(self, image):
        key = picture_id(image)
        if key not in seen:
            seen[key] = real(self, image)
        return seen[key].model_copy(deep=True)
    OcrReader.read = read
    yield
    OcrReader.read = real
