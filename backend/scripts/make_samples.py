"""Make invented khatauni pictures, plus the right answers for each one."""

import json
import random
from html import escape
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app.pdf import html_to_pdf, pdf_to_image

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"

RAM_PAL = {
    "village": "कल्पितपुर",
    "khata_no": "00147",
    "owners": [{"name": "रामपाल", "father_name": "शिवपाल", "share": "1/1"}],
    "plots": [
        {"khasra_no": "112", "area_ha": "0.3500"},
        {"khasra_no": "113/2", "area_ha": "0.2500"},
        {"khasra_no": "208", "area_ha": "0.2000"},
    ],
    "total_area_ha": "0.8000",
    "remarks": "सिंचित भूमि",
}

CSS = """
@page { size: A4 landscape; margin: 14mm }
h1 { text-align: center; font-size: 20pt; margin: 2mm }
.sample { text-align: center; font-size: 11pt; border: 1px solid black; padding: 1mm }
.meta { font-size: 14pt; margin: 4mm 0 }
table { width: 100%; border-collapse: collapse; font-size: 13pt }
th, td { border: 1px solid black; padding: 2mm 3mm; text-align: left; vertical-align: top }
"""


def khatauni_html(rec: dict) -> str:
    e = escape
    owners = "<br>".join(
        f"{e(o['name'])} {e(o.get('relation_word', 'पुत्र'))} {e(o['father_name'])}<br>अंश {e(o['share'])}" for o in rec["owners"]
    )
    rows = ""
    for i, plot in enumerate(rec["plots"]):
        first = i == 0
        span = f' rowspan="{len(rec["plots"])}"'
        rows += "<tr>"
        rows += f"<td{span}>{e(rec['khata_no'])}</td><td{span}>{owners}</td>" if first else ""
        rows += f"<td>{e(plot['khasra_no'])}</td><td>{e(plot['area_ha'])}</td>"
        rows += f"<td{span}>{e(rec['remarks'])}</td>" if first else ""
        rows += "</tr>"
    banner = '<p class="sample">SAMPLE / नमूना : काल्पनिक अभिलेख</p>'
    return f"""{banner}<h1>खतौनी</h1>
    <p class="meta">ग्राम : {e(rec['village'])}</p>
    <table><tr><th>खाता संख्या</th><th>खातेदार का नाम</th><th>खसरा संख्या</th>
    <th>क्षेत्रफल (हे०)</th><th>टिप्पणी</th></tr>{rows}
    <tr><td colspan="3">कुल योग</td><td>{e(rec['total_area_ha'])}</td><td></td></tr></table>
    {banner}"""


def degrade(img: Image.Image, seed: int = 7, angle: float = 2.5) -> Image.Image:
    """Crooked, shadowed, low-resolution, noisy and blurred, like a quick phone photo."""
    rng = random.Random(seed)
    img = img.rotate(angle, expand=True, fillcolor=(225, 220, 208), resample=Image.Resampling.BICUBIC)
    shadow = Image.linear_gradient("L").rotate(90).resize(img.size).point(lambda v: 150 + v * 105 // 255)
    img = ImageChops.multiply(img, Image.merge("RGB", [shadow] * 3))
    w, h = img.size  # after rotating, or the page gets squeezed into its old size
    img = img.resize((w // 2, h // 2), Image.Resampling.BILINEAR)
    noise = Image.frombytes("L", img.size, rng.randbytes(img.size[0] * img.size[1]))
    img = Image.blend(img, Image.merge("RGB", [noise] * 3), 0.12)
    return img.filter(ImageFilter.GaussianBlur(0.8))


def pen_mark(img: Image.Image) -> Image.Image:
    """A pen stroke over the 3 of 0.3500. Strength 190 of 255 was tried live on 2026-11-26: the scanner
    reads 0.8500, Groq reads 0.3500, so the readers disagree on the area (pitch, page 8). 150: neither
    is fooled. 215: both are."""
    out = img.convert("RGBA")
    layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    x, y = int(img.width * 0.6439), int(img.height * 0.3156)
    ImageDraw.Draw(layer).arc((x, y, x + 15, y + 26), 100, 260, fill=(60, 70, 150, 190), width=3)
    return Image.alpha_composite(out, layer).convert("RGB")


def save(name: str, img: Image.Image, rec: dict) -> None:
    img.save(SAMPLES / f"{name}.png")
    truth = json.dumps(rec, ensure_ascii=False, indent=2) + "\n"
    (SAMPLES / f"{name}.truth.json").write_text(truth, encoding="utf-8")
    print(SAMPLES / f"{name}.png", img.size)


# --- 24 labelled records with random made-up content
FIRST = ["हरिराम", "बलराम", "केदारनाथ", "दीनानाथ", "गोपाल", "नन्दलाल", "भोलानाथ", "रघुनाथ", "मोहनलाल", "सोहनलाल", "जगदीश",
         "रामसेवक", "शिवकुमार", "विजयपाल", "ओमप्रकाश", "कैलाश", "धर्मपाल", "सुखदेव", "बृजमोहन", "चन्द्रपाल", "लक्ष्मण", "श्यामलाल"]
WOMEN = ["शान्ति देवी", "कमला देवी", "गीता देवी", "रामदुलारी", "सरस्वती"]
VILLAGES = ["कल्पितपुर", "नमूनापुर", "मिसालगंज", "काल्पनिकनगर", "उदाहरणपुर"]
REMARKS = ["सिंचित भूमि", "असिंचित भूमि", "कृषि भूमि", "बाग"]
KINDS = ["clean"] * 8 + ["spelling"] * 4 + ["area"] * 4 + ["blurry"] * 4 + ["messy"] * 4


def random_record(rng: random.Random, kind: str) -> dict:
    n = rng.choice([1, 1, 2, 3])
    father = rng.choice(FIRST)
    names = rng.sample([x for x in FIRST if x != father], n)
    if rng.random() < 0.25:
        names[-1] = rng.choice(WOMEN)
    if kind == "spelling":  # the same name written apart, or with a common variant
        names[0] = rng.choice(["राम पाल", "शिव कुमार", "ओम प्रकाश", "विजय पाल", "चन्दर पाल", "लछमन", "मोहन लाल"])
    plots, seen = [], set()
    for _ in range(rng.randint(1, 5)):
        khasra = str(rng.randint(11, 999)) + (f"/{rng.randint(1, 9)}" if rng.random() < 0.4 else "")
        if khasra not in seen:
            seen.add(khasra)
            plots.append({"khasra_no": khasra, "area_ha": f"{rng.randint(300, 9800) / 10000:.4f}"})
    total = sum(round(float(p["area_ha"]) * 10000) for p in plots)
    if kind == "area":
        total += rng.choice([-1, 1]) * rng.randint(50, 900)
    return {
        "village": rng.choice(VILLAGES), "khata_no": f"{rng.randint(1, 99999):05}",
        "owners": [{"name": x, "father_name": father, "share": f"1/{n}"} for x in names],
        "plots": plots, "total_area_ha": f"{max(total, 1) / 10000:.4f}", "remarks": rng.choice(REMARKS),
    }


def blur_numbers(img: Image.Image, rng: random.Random) -> Image.Image:
    """Blur a strip across the plot columns, as if a thumb had rubbed them."""
    out = img.copy()
    w, h = img.size
    top = int(h * rng.uniform(0.30, 0.36))
    box = (int(w * 0.44), top, int(w * 0.80), top + int(h * 0.14))
    out.paste(img.crop(box).filter(ImageFilter.GaussianBlur(rng.uniform(3.5, 5.0))), box)
    return out


def make_labelled(seed: int = 4242) -> None:
    rng = random.Random(seed)
    for i, kind in enumerate(KINDS, 1):
        rec = random_record(rng, kind)
        pdf = html_to_pdf(khatauni_html(rec), SAMPLES.parents[1] / "backend" / "out" / "labelled.pdf", CSS)
        img = pdf_to_image(pdf)
        if kind == "blurry":
            img = blur_numbers(img, rng)
        elif kind == "messy":
            img = degrade(img, seed=i, angle=rng.choice([-3.0, -1.5, 1.5, 3.0]))
        (SAMPLES / "labelled").mkdir(exist_ok=True)
        img.save(SAMPLES / "labelled" / f"r{i:02}_{kind}.png")
        truth = json.dumps(rec, ensure_ascii=False, indent=2) + "\n"
        (SAMPLES / "labelled" / f"r{i:02}_{kind}.truth.json").write_text(truth, encoding="utf-8")
    print(f"{len(KINDS)} labelled records in {SAMPLES / 'labelled'}")


def main() -> None:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    pdf = html_to_pdf(khatauni_html(RAM_PAL), SAMPLES.parents[1] / "backend" / "out" / "ram_pal.pdf", CSS)
    clean = pdf_to_image(pdf)
    save("ram_pal_clean", clean, RAM_PAL)
    save("ram_pal_messy", degrade(clean), RAM_PAL)
    save("ram_pal_photo", degrade(pen_mark(clean), seed=11, angle=1.5), RAM_PAL)
    make_labelled()


if __name__ == "__main__":
    main()
