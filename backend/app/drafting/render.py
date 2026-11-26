"""Fixed templates -> PDF. The legal wording never changes; no AI writes any of it."""

import hashlib
import json
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.pdf import html_to_pdf

TEMPLATES = Path(__file__).resolve().parent / "templates"
VERSION = "v1"  # change when any template's wording changes: old fingerprints then stop matching
env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(), undefined=StrictUndefined)


def _rupees(n: int) -> str:
    """800000 -> ₹8,00,000"""
    head, tail = str(n)[:-3], str(n)[-3:]
    groups = []
    while len(head) > 2:
        head, groups = head[:-2], [head[-2:]] + groups
    return "₹" + ",".join(([head] if head else []) + groups + [tail])


env.filters["rupees"] = _rupees
CSS = """
@page { size: A4; margin: 18mm }
body { font-size: 11pt; line-height: 1.45 }
h1 { font-size: 15pt; text-align: center; margin: 0 0 4mm }
.sample { border: 1px solid black; text-align: center; font-size: 9pt; padding: 1mm; margin-bottom: 4mm }
table { width: 100%; border-collapse: collapse; margin: 3mm 0 }
th, td { border: 1px solid black; padding: 1.5mm 2mm; text-align: left; vertical-align: top }
.sign { margin-top: 18mm; display: flex; justify-content: space-between }
.small { font-size: 8.5pt }
"""


def fingerprint(content: dict, kind: str) -> str:
    canonical = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{kind}|{VERSION}\n{canonical}".encode()).hexdigest()


def render(kind: str, content: dict, out: Path) -> bytes:
    html = env.get_template(f"{kind}.html").render(**content, today=date.today().isoformat(), version=VERSION)
    return html_to_pdf(html, out, CSS).read_bytes()
