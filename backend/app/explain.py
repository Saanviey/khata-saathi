"""A confirmed record, explained in simple Hindi. Only ever sees confirmed data, never the photo."""

import json
import re

from app import groq
from app.schemas import Record

DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
PROMPT = """Explain this confirmed land record to a farming family in simple spoken Hindi (Devanagari), in 4 to 6 short sentences.
Use only the facts given. Do not add numbers, names, advice or legal opinions. Write numbers as digits, exactly as given.
If died_on is given, say the record is out of date because it still names a person who has died."""


def facts(record: Record, holder: str | None, died_on: str | None) -> dict:
    out = record.model_dump(mode="json")
    if holder and died_on:
        out |= {"dead_owner": holder, "died_in_year": died_on[:4]}
    return out


def template(record: Record, holder: str | None = None, died_on: str | None = None) -> str:
    """Fixed sentences. Can't invent anything."""
    lines = [f"यह ग्राम {record.village} की खतौनी है। खाता संख्या {record.khata_no} है।"]
    for o in record.owners:
        part = "पूरा हिस्सा" if o.share == "1/1" else f"हिस्सा {o.share}"
        lines.append(f"खातेदार {o.name}, पिता या पति {o.father_name}, {part}।")
    for p in record.plots:
        lines.append(f"गाटा संख्या {p.khasra_no}, क्षेत्रफल {p.area_ha} हेक्टेयर।")
    if record.total_area_ha is not None:
        lines.append(f"अभिलेख में कुल क्षेत्रफल {record.total_area_ha} हेक्टेयर लिखा है।")
    if any("plots add up" in p for p in record.problems()):
        lines.append("ध्यान दें: गाटों का जोड़ कुल क्षेत्रफल से मेल नहीं खाता।")
    if holder and died_on:
        lines.append(f"यह अभिलेख पुराना है। इसमें अब भी {holder} का नाम है, जिनकी मृत्यु {died_on[:4]} में हो चुकी है।")
    return "\n".join(lines)


def numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[./]\d+)*", text.translate(DIGITS)))


def grounded(text: str, allowed: str, must_name: list[str]) -> bool:
    """Every number comes from the record, and every owner is named."""
    return numbers(text) <= numbers(allowed) and all(n in text for n in must_name)


def with_ai(record: Record, holder: str | None, died_on: str | None) -> str | None:
    """None if there is no key, it fails, or it says something the record doesn't."""
    if not groq.has_key():
        return None
    given = json.dumps(facts(record, holder, died_on), ensure_ascii=False)
    try:
        text = groq.chat(groq.TEXT_MODEL, f"{PROMPT}\n\n{given}", max_tokens=3000, timeout=30).strip()
    except groq.GroqProblem:
        return None
    return text if grounded(text, given, [o.name for o in record.owners]) else None


_said: dict[str, str] = {}  # so the text shown and the text spoken are the same one


def explain(record: Record, holder: str | None, died_on: str | None) -> tuple[str, str]:
    """The text, and who wrote it."""
    key = repr((facts(record, holder, died_on)))
    if key not in _said and (text := with_ai(record, holder, died_on)):
        _said[key] = text
    if key in _said:
        return _said[key], "AI, checked against the record"
    return template(record, holder, died_on), "fixed sentences"
