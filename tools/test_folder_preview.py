"""Folder hologram previews: PDF pages, pictures, text, Office text, file cards
(core/folder_preview.py). Makes its own files in a temp folder.

    python tools/test_folder_preview.py
"""
import os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

tmp = Path(tempfile.mkdtemp())

import pypdfium2 as pdfium
doc = pdfium.PdfDocument.new()
for _ in range(3):
    doc.new_page(595, 842)
pdf = tmp / "report.pdf"
doc.save(str(pdf)); doc.close()

from PIL import Image
png = tmp / "pic.png"
Image.new("RGB", (40, 30), (200, 80, 40)).save(png)
txt = tmp / "notes.txt"; txt.write_text("barang dapur\ntelur\nsusu", encoding="utf-8")

from docx import Document
d = Document(); d.add_paragraph("Nota mesyuarat pagi"); d.save(tmp / "nota.docx")
from pptx import Presentation
pr = Presentation()
for t in ("Slaid satu", "Slaid dua"):
    s = pr.slides.add_slide(pr.slide_layouts[5]); s.shapes.title.text = t
pr.save(tmp / "deck.pptx")
from openpyxl import Workbook
wb = Workbook(); wb.active["A1"] = "Bajet"; wb.active["B1"] = 1234; wb.save(tmp / "bajet.xlsx")
(tmp / "junk.zip").write_bytes(os.urandom(200))
(tmp / "broken.pdf").write_bytes(os.urandom(300))

from core import folder_preview as FP

p = FP.make(pdf, 1)
check("pdf_kind", p.kind == "pdf", p.kind)
check("pdf_pages", p.pages == 3 and p.page == 1, (p.page, p.pages))
check("pdf_png", isinstance(p.png, bytes) and p.png.startswith(b"\x89PNG"))
check("pdf_info", "3 pages" in p.info, p.info)
check("pdf_page_clamped", FP.make(pdf, 9).page == 2)
im = FP.make(png)
check("image_kind", im.kind == "image" and "40×30" in im.info, im)
t = FP.make(txt)
check("text_kind", t.kind == "text" and "telur" in (t.text or ""), t)
check("docx_text", FP.make(tmp / "nota.docx").kind == "text" and "Nota mesyuarat" in FP.make(tmp / "nota.docx").text)
pp = FP.make(tmp / "deck.pptx")
check("pptx_text", pp.kind == "text" and "Slide 2" in pp.text and "Slaid dua" in pp.text, pp.text)
xl = FP.make(tmp / "bajet.xlsx")
check("xlsx_text", xl.kind == "text" and "Bajet" in xl.text and "1234" in xl.text, xl.text)
check("zip_card", FP.make(tmp / "junk.zip").kind == "card")
b = FP.make(tmp / "broken.pdf")
check("broken_pdf_card", b.kind == "card" and "can't preview" in b.info.lower(), b)
try:
    m = FP.make(tmp / "missing.pdf")
    check("missing_card", m.kind == "card", m)
except Exception as e:
    check("missing_card", False, e)
(tmp / "clip.mp4").write_bytes(b"\x00" * 64)
v = FP.make(tmp / "clip.mp4")
check("video_kind", v.kind == "video" and v.png is None, v)
check("title_is_name", p.title == "report.pdf", p.title)

(tmp / "api_keys.json").write_text('{"gemini_api_key": "SECRET-123"}', encoding="utf-8")
sk = FP.make(tmp / "api_keys.json")
check("secret_file_card", sk.kind == "card" and not sk.text and "SECRET" not in (sk.info or ""), sk)

# ── PDFium is not thread-safe: one render at a time ─────────────────────────
held = []
_real_doc = pdfium.PdfDocument
class Spy(_real_doc):
    def __init__(self, *a, **k):
        held.append(FP._PDF_LOCK.locked()); super().__init__(*a, **k)
FP_pdfium = __import__("pypdfium2"); FP_pdfium.PdfDocument = Spy
FP.make(pdf, 0)
FP_pdfium.PdfDocument = _real_doc
check("pdf_render_locked", held and all(held), held)

# ── small thumbnails for the tiles ──
big = tmp / "big.jpg"
Image.new("RGB", (1600, 900), (20, 120, 200)).save(big)
th = FP.thumb(big)
check("thumb_image_png", th and th[0] == "image" and th[1].startswith(b"\x89PNG"), th and th[0])
if th and th[0] == "image":
    import io as _io
    tw, thh = Image.open(_io.BytesIO(th[1])).size
    check("thumb_image_small", max(tw, thh) <= FP.THUMB and min(tw, thh) > 0, (tw, thh))
tp = FP.thumb(pdf)
check("thumb_pdf_page_one", tp and tp[0] == "image" and tp[1].startswith(b"\x89PNG"), tp and tp[0])
tt = FP.thumb(txt)
check("thumb_text_lines", tt == ("text", "barang dapur\ntelur\nsusu"), tt)
tx = FP.thumb(tmp / "bajet.xlsx")
check("thumb_xlsx_words", tx and tx[0] == "text" and "Bajet" in tx[1], tx)
check("thumb_text_short", len(FP.thumb(txt)[1]) <= FP.THUMB_TEXT)
check("thumb_secret_none", FP.thumb(tmp / "api_keys.json") is None)
check("thumb_zip_none", FP.thumb(tmp / "junk.zip") is None)
check("thumb_missing_none", FP.thumb(tmp / "nope.png") is None)
check("thumb_broken_none", FP.thumb(tmp / "broken.pdf") is None)
(tmp / "fake.jpg").write_bytes(os.urandom(500))
check("thumb_bad_image_none", FP.thumb(tmp / "fake.jpg") is None)

# ── office readers load ahead, so the first Excel/Word/slides preview is quick ──
import subprocess
code = ("import sys; sys.path.insert(0, '.'); from core import folder_preview as F; "
        "F.warm(); print(all(m in sys.modules for m in ('openpyxl', 'docx', 'pptx', 'pypdfium2')))")
try:
    out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True,
                         text=True, timeout=60)
    check("warm_loads_readers", out.stdout.strip() == "True", (out.stdout, out.stderr[-300:]))
except Exception as e:
    check("warm_loads_readers", False, e)

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
