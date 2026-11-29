"""Step 1: read whatever comes in. Plain code first; AI only where plain code cannot read.

* text PDFs, Word, text, HTML, links  -> algorithm (free, exact)
* tables: CSV / Excel                 -> algorithm, row by row (free, exact)
* scanned PDF pages (no text layer)   -> flagged; read by AI vision only if the user switches it on (capped, logged, cached)
"""
from __future__ import annotations
import hashlib, html, io, re, zipfile
import urllib.request

def _pdf(data: bytes) -> list[str]:
    import pymupdf
    with pymupdf.open(stream=data, filetype="pdf") as d:
        return [p.get_text() for p in d]

def _docx(data: bytes) -> list[str]:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        xml = z.read("word/document.xml").decode("utf-8", "ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    text = html.unescape(re.sub(r"<[^>]+>", "", xml))
    # Word has no pages in the file: split into ~3,000-character chunks so quotes can still be located
    return [text[i:i + 3000] for i in range(0, max(len(text), 1), 3000)]

def _html(data: bytes) -> list[str]:
    s = data.decode("utf-8", "ignore")
    s = re.sub(r"(?is)<(script|style).*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>", "\n", s)
    text = html.unescape(re.sub(r"<[^>]+>", " ", s))
    text = re.sub(r"[ \t]+", " ", text)
    return [text[i:i + 3000] for i in range(0, max(len(text), 1), 3000)]

def _txt(data: bytes) -> list[str]:
    text = data.decode("utf-8", "ignore")
    parts = re.split(r"--- page \d+ ---", text)
    if len(parts) >= 2:  # Viran's extracted text marks every page, also when there is only one
        return [p for p in parts if p.strip()] or [""]
    return [text[i:i + 3000] for i in range(0, max(len(text), 1), 3000)]

SCANNED_CHARS = 40  # a PDF page with less text than this is treated as a scanned image

def scanned_pages(name: str, data: bytes, pages: list[str]) -> list[int]:
    if not (name.lower().endswith(".pdf") or data[:4] == b"%PDF"):
        return []
    return [i for i, p in enumerate(pages) if len((p or "").strip()) < SCANNED_CHARS]

def page_png(data: bytes, i: int, dpi: int = 110) -> bytes:
    import pymupdf
    with pymupdf.open(stream=data, filetype="pdf") as d:
        return d[i].get_pixmap(dpi=dpi).tobytes("png")

def is_table(name: str) -> bool:
    return name.lower().endswith((".csv", ".xlsx", ".xls", ".tsv"))

def read_table(name: str, data: bytes):
    import pandas as pd
    n = name.lower()
    if n.endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(data))
    sep = "\t" if n.endswith(".tsv") else None
    return pd.read_csv(io.BytesIO(data), sep=sep, engine="python")

def read_bytes(name: str, data: bytes) -> list[str]:
    n = name.lower()
    if n.endswith(".pdf") or data[:4] == b"%PDF":
        return _pdf(data)
    if n.endswith(".docx"):
        return _docx(data)
    if n.endswith((".html", ".htm")) or b"<html" in data[:2000].lower():
        return _html(data)
    return _txt(data)

def read_url(url: str) -> tuple[str, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": "foresight-research/0.1"})
    with urllib.request.urlopen(req, timeout=40) as r:
        data = r.read()
        name = url.rstrip("/").split("/")[-1] or "page.html"
        if "pdf" in (r.headers.get("Content-Type") or ""):
            name += ".pdf"
    return name, data

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
