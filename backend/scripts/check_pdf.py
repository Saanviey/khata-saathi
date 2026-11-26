"""Make one Hindi PDF (and a picture of it) so a person can check the joined letters."""

from pathlib import Path

from app.pdf import html_to_pdf, pdf_to_image

OUT = Path(__file__).resolve().parent.parent / "out"
LINES = [
    "क्ष त्र ज्ञ श्र प्र द्ध क्त ह्म ट्र र्म",
    "क्षेत्रफल, उत्तराधिकार, प्रार्थना पत्र, मृत्यु प्रमाण पत्र",
    "श्री रामपाल पुत्र शिवपाल, ग्राम कल्पितपुर",
    "खसरा संख्या 113/2, क्षेत्रफल 0.2500 हे०, अंश १/३",
]


def main() -> None:
    body = "".join(f"<p>{line}</p>" for line in LINES)
    pdf = html_to_pdf(f"<h1>हिन्दी जाँच</h1>{body}", OUT / "check.pdf", "p { font-size: 16pt }")
    png = pdf.with_suffix(".png")
    pdf_to_image(pdf, dpi=110).save(png)
    print(f"PDF:     {pdf}\nPicture: {png}")


if __name__ == "__main__":
    main()
