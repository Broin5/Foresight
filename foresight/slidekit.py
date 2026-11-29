"""Tiny slide toolkit on top of reportlab: 16:9 pages, one type scale, one palette."""
from __future__ import annotations
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.utils import simpleSplit, ImageReader

W, H = 960, 540
M = 48  # outer margin

C = dict(
    paper=HexColor("#FBFAF7"), ink=HexColor("#1D1A27"), muted=HexColor("#6B6878"), faint=HexColor("#9C98A6"),
    rule=HexColor("#E4E0DA"), plum=HexColor("#6D2E5B"), plum_l=HexColor("#F3E9F0"), teal=HexColor("#1C7C74"),
    teal_l=HexColor("#E3F1EF"), amber=HexColor("#C77D24"), amber_l=HexColor("#FBF0E1"), card=HexColor("#FFFFFF"),
    night=HexColor("#1D1A27"), red=HexColor("#B4443C"),
)
HEX = {k: "#" + v.hexval()[2:] for k, v in C.items()}

import os
FONTS = {"R": "segoeui.ttf", "B": "segoeuib.ttf", "SB": "seguisb.ttf", "L": "segoeuil.ttf", "I": "segoeuii.ttf", "MONO": "consola.ttf"}
# macOS fallback when Segoe UI / Consolas are not installed
MAC = "/System/Library/Fonts/Supplemental/"
MAC_FONTS = {"R": "Arial.ttf", "B": "Arial Bold.ttf", "SB": "Arial Bold.ttf", "L": "Arial.ttf", "I": "Arial Italic.ttf",
             "MONO": "Courier New.ttf"}
for k, f in FONTS.items():
    win = rf"C:\Windows\Fonts\{f}"
    pdfmetrics.registerFont(TTFont(k, win if os.path.exists(win) else MAC + MAC_FONTS[k]))

class Deck:
    def __init__(self, path, footer="Precursor · PromptHack 05 · Viran challenge"):
        self.c = canvas.Canvas(str(path), pagesize=(W, H))
        self.c.setTitle("Precursor — Win before the tender drops")
        self.c.setAuthor("Precursor team")
        self.footer = footer
        self.n = 0

    # ---------- page ----------
    def page(self, kicker=None, title=None, dark=False, sub=None):
        if self.n:
            self.c.showPage()
        self.n += 1
        c = self.c
        c.setFillColor(C["night"] if dark else C["paper"]); c.rect(0, 0, W, H, stroke=0, fill=1)
        if not dark:
            c.setFillColor(C["faint"]); c.setFont("R", 8)
            c.drawString(M, 20, self.footer)
            c.drawRightString(W - M, 20, f"{self.n:02d}")
        y = H - M
        if kicker:
            c.setFillColor(C["amber"] if dark else C["plum"]); c.setFont("SB", 9.5)
            c.drawString(M, y - 4, kicker.upper())
            y -= 22
        if title:
            y = self.text(title, M, y, W - 2 * M, font="SB", size=25, color=C["paper"] if dark else C["ink"], leading=30)
        if sub:
            y = self.text(sub, M, y - 4, W - 2 * M, font="R", size=12.5, color=C["faint"] if dark else C["muted"], leading=17)
        return y - 10

    def save(self):
        self.c.showPage(); self.c.save()

    # ---------- primitives ----------
    def text(self, s, x, y, w, font="R", size=12, color=None, leading=None, align="left"):
        """Wrapped text, top-anchored at y. Returns the y below the last line."""
        c = self.c
        leading = leading or size * 1.32
        c.setFont(font, size); c.setFillColor(color or C["ink"])
        for para in str(s).split("\n"):
            lines = simpleSplit(para, font, size, w) or [""]
            for ln in lines:
                y -= leading
                if align == "center":
                    c.drawCentredString(x + w / 2, y + leading - size, ln)
                elif align == "right":
                    c.drawRightString(x + w, y + leading - size, ln)
                else:
                    c.drawString(x, y + leading - size, ln)
        return y

    def rich(self, parts, x, y, size=12, leading=None):
        """Single line of mixed fonts: [(text, font, color), ...]"""
        c = self.c
        for t, f, col in parts:
            c.setFont(f, size); c.setFillColor(col); c.drawString(x, y - size, t)
            x += pdfmetrics.stringWidth(t, f, size)
        return y - (leading or size * 1.35)

    def box(self, x, y, w, h, fill="card", stroke="rule", r=8, lw=0.8):
        c = self.c
        c.setFillColor(C[fill] if isinstance(fill, str) else fill)
        if stroke:
            c.setStrokeColor(C[stroke] if isinstance(stroke, str) else stroke); c.setLineWidth(lw)
        c.roundRect(x, y - h, w, h, r, stroke=1 if stroke else 0, fill=1)

    def pill(self, s, x, y, fill="plum_l", color="plum", size=8.5, font="SB"):
        c = self.c
        w = pdfmetrics.stringWidth(s, font, size) + 12
        c.setFillColor(C[fill]); c.roundRect(x, y - size - 7, w, size + 7, (size + 7) / 2, stroke=0, fill=1)
        c.setFillColor(C[color]); c.setFont(font, size); c.drawString(x + 6, y - size - 2.5, s)
        return x + w + 6

    def line(self, x1, y1, x2, y2, color="rule", lw=1, dash=None):
        c = self.c
        c.setStrokeColor(C[color]); c.setLineWidth(lw)
        c.setDash(*(dash or [])) if dash else c.setDash()
        c.line(x1, y1, x2, y2); c.setDash()

    def image(self, path, x, y, w=None, h=None):
        img = ImageReader(str(path))
        iw, ih = img.getSize()
        if w and not h: h = w * ih / iw
        if h and not w: w = h * iw / ih
        self.c.drawImage(img, x, y - h, w, h, mask="auto")
        return y - h

    def stat(self, x, y, big, label, color="plum", w=190, big_size=34):
        c = self.c
        c.setFillColor(C[color]); c.setFont("SB", big_size); c.drawString(x, y - big_size, big)
        return self.text(label, x, y - big_size - 6, w, size=10.5, color=C["muted"], leading=14)

def trunc(s, n):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"
