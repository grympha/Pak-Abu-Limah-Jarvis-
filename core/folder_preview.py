"""core/folder_preview.py — what the folder hologram shows for one file.

    make(path, page=0, width=900) -> Preview
        pdf    the page as a PNG (pypdfium2), "page 3 of 12"
        image  the picture's size; the window loads the file itself
        text   text files, and the words of .docx / .pptx / .xlsx
        video  played by the window
        card   anything else, or a file that cannot be read: name, size, date

    thumb(path) -> ("image", png) | ("text", first words) | None
        a small picture for a tile: photos shrunk, page 1 of a PDF, the first
        lines of text / Word / Excel / slides; None for anything else

Run off the Qt thread. Read only. Never raises. No Qt.
"""
from __future__ import annotations

import io
import threading
import time
from pathlib import Path
from typing import NamedTuple

from core.folder_view import is_secret, kind_of

TEXT_LIMIT = 6000
THUMB = 240                 # longest side of a thumbnail, pixels
THUMB_TEXT = 400            # characters of text on a thumbnail
THUMB_MAX_BYTES = 60 * 1024 * 1024    # bigger pictures are not decoded for a tile
_PDF_LOCK = threading.Lock()                # PDFium is not thread-safe: one render at a time


class Preview(NamedTuple):
    kind: str
    title: str
    info: str
    png: bytes | None
    text: str | None
    page: int
    pages: int


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


def _facts(p: Path) -> str:
    try:
        st = p.stat()
        return f"{_size(st.st_size)} · {time.strftime('%d %b %Y', time.localtime(st.st_mtime))}"
    except OSError:
        return ""


def _card(p: Path, note: str = "") -> Preview:
    info = " · ".join(x for x in (_facts(p), note) if x)
    return Preview("card", p.name, info, None, None, 0, 1)


def pdf_page(path, page: int, width: int):
    import pypdfium2 as pdfium
    with _PDF_LOCK:
        return _pdf_page(pdfium, path, page, width)


def _pdf_page(pdfium, path, page: int, width: int):
    doc = pdfium.PdfDocument(str(path))
    try:
        n = len(doc)
        page = max(0, min(int(page), n - 1))
        pg = doc[page]
        scale = max(0.2, width / max(1.0, pg.get_width()))
        img = pg.render(scale=scale).to_pil()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue(), n, page
    finally:
        doc.close()


def text_of(path, limit: int = TEXT_LIMIT) -> str:
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".docx":
        from docx import Document
        out = "\n".join(par.text for par in Document(str(p)).paragraphs)
    elif ext == ".pptx":
        from pptx import Presentation
        parts = []
        for i, slide in enumerate(Presentation(str(p)).slides, 1):
            words = [sh.text_frame.text for sh in slide.shapes if getattr(sh, "has_text_frame", False)]
            parts.append(f"— Slide {i} —\n" + "\n".join(w for w in words if w.strip()))
        out = "\n\n".join(parts)
    elif ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(str(p), read_only=True, data_only=True)
        try:
            rows = []
            for r, row in enumerate(wb.worksheets[0].iter_rows(values_only=True)):
                if r >= 60:
                    break
                rows.append("\t".join("" if v is None else str(v) for v in row))
            out = "\n".join(rows)
        finally:
            wb.close()
    else:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            out = f.read(limit + 1)
    return out[:limit]


def thumb(path):
    """A small picture for a tile, or None. Never raises."""
    p = Path(str(path))
    try:
        if not p.is_file() or is_secret(p):
            return None
        kind = kind_of(p)
        if kind == "image":
            if p.stat().st_size > THUMB_MAX_BYTES:
                return None
            from PIL import Image, ImageOps
            with Image.open(p) as im:
                im.draft("RGB", (THUMB * 2, THUMB * 2))       # JPEGs decode small: quick
                im = ImageOps.exif_transpose(im).convert("RGB")
                im.thumbnail((THUMB, THUMB))
                buf = io.BytesIO()
                im.save(buf, format="PNG")
            return ("image", buf.getvalue())
        if kind == "pdf":
            png, _n, _page = pdf_page(p, 0, THUMB)
            return ("image", png)
        if kind == "text" or (kind == "office" and p.suffix.lower() in (".docx", ".pptx", ".xlsx")):
            words = text_of(p, THUMB_TEXT)
            return ("text", words) if words.strip() else None
    except Exception:
        return None
    return None


def warm() -> None:
    """Load the PDF and Office readers ahead of time. The first import of
    openpyxl / python-docx / python-pptx takes a second or more, which made the
    first spreadsheet, document or slides preview look stuck. Safe to call from
    any thread; a reader that is missing is skipped."""
    import importlib
    for name in ("pypdfium2", "openpyxl", "docx", "pptx"):
        try:
            importlib.import_module(name)
        except Exception:
            pass


def make(path, page: int = 0, width: int = 900) -> Preview:
    p = Path(str(path))
    try:
        if not p.is_file():
            return _card(p, "Can't preview this file")
        if is_secret(p):
            return _card(p, "Holds keys or passwords: not shown")
        kind = kind_of(p)
        if kind == "pdf":
            png, n, page = pdf_page(p, page, width)
            return Preview("pdf", p.name, f"{n} pages · {_facts(p)}", png, None, page, n)
        if kind == "image":
            from PIL import Image
            with Image.open(p) as im:
                w, h = im.size
            return Preview("image", p.name, f"{w}×{h} · {_facts(p)}", None, None, 0, 1)
        if kind == "video":
            return Preview("video", p.name, _facts(p), None, None, 0, 1)
        if kind == "text" or (kind == "office" and p.suffix.lower() in (".docx", ".pptx", ".xlsx")):
            return Preview("text", p.name, _facts(p), None, text_of(p), 0, 1)
        return _card(p)
    except Exception:
        return _card(p, "Can't preview this file")
