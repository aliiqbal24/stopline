"""A four by six inch, single-ink dispatch label with a Code 128 carton key."""

import io
from pathlib import Path

from reportlab.graphics.barcode.code128 import Code128
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

pdfmetrics.registerFont(
    TTFont("Display", str(Path(__file__).with_name("BarlowCondensed-ExtraBold.ttf")))
)


def label(code, seal, cutoff, kits):
    sheet = io.BytesIO()
    c = Canvas(sheet, pagesize=(288, 432), invariant=1, pageCompression=1)
    c.setAuthor("Stopline")
    c.setTitle(f"Stopline / {code} / seal {seal}")
    c.setCreator("Stopline training press")

    def rect(x, y, w, h):
        c.rect(x, y, w, h, stroke=0, fill=1)

    def text(x, y, copy, size=10, font="Courier-Bold", right=False):
        c.setFont(font, size)
        f = c.drawRightString if right else c.drawString
        f(x, y, copy)

    def slash(x, y, w, h, dx):
        c.saveState()
        c.transform(1, 0, dx / h, 1, x, y)
        rect(0, 0, w, h)
        c.restoreState()

    rect(13, 370, 262, 48)
    c.setFillGray(1)
    for x in [26, 35]:
        slash(x, 381, 3.7, 25, 7)
    for y in [385, 391, 397, 403]:
        rect(21 + (y - 385) * 0.28, y, 21.8, 1.55)
    text(54, 385, "STOPLINE", 26, "Display")
    text(263, 397, "NORTH DEPOT", 9, right=True)
    text(263, 385, "WINTER SHIFT", 9, right=True)
    c.setFillGray(0)
    text(14, 349, "OUTBOUND CARTON", 10)
    text(274, 349, "SEAL", 10, right=True)
    text(11, 248, code, 132, "Display")
    text(274, 293, f"{seal:02}", 56, "Display", right=True)
    text(274, 270, "CUTOFF", 9, right=True)
    text(274, 248, cutoff, 18, right=True)
    rect(13, 235, 262, 2)
    text(14, 217, "KIT SERIALS")
    text(274, 217, f"{len(kits):02} UNITS", right=True)
    for n, k in enumerate(sorted(kits)[:8]):
        text(14 + n % 4 * 68, 194 - 18 * (n // 4), k, 13)
    if len(kits) > 8:
        text(14, 158, f"+ {len(kits) - 8} MORE IN MANIFEST", 8)
    rect(13, 151, 262, 1)
    token = f"SL-{code}-{seal}"
    bar = Code128(token, barWidth=1.55, barHeight=51, quiet=False)
    bar.drawOn(c, (288 - bar.width) / 2, 83)
    text(144 - 3.6 * len(token), 63, token, 12)
    rect(13, 49, 262, 1)
    for x in range(16, 58, 7):
        slash(x, 20, 4, 18, 6)
    text(274, 30, "TRAINING LABEL", 10, right=True)
    text(274, 18, "NO POSTAGE  /  SIMULATED FREIGHT", 8, right=True)
    c.showPage()
    c.save()
    return sheet.getvalue()
