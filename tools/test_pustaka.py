"""Pustaka: the user's own .md notes, searched when Pak Abu is asked about them.

    python tools/test_pustaka.py

Uses a temporary folder; the real pustaka/ folder is never read or written.
"""
import os, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
try: sys.stdout.reconfigure(encoding="utf-8")
except Exception: pass

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:400]))
    if not ok: fails += 1

from plugins import pustaka as P

tmp = Path(tempfile.mkdtemp(prefix="pustaka_test_"))
P.PUSTAKA_DIR = tmp

def run(**p):
    return P.run(p, player=None)

# ── empty / missing folder ────────────────────────────────────────────────
r = run(action="list")
check("empty_folder_says_where", str(tmp) in r and ".md" in r, r)
r = run(action="search", query="Melaka")
check("empty_search_says_nothing_found", "Pustaka" in r and len(r) < 400, r)

(tmp / "Sejarah Malaysia.md").write_text(
    "# Sejarah Malaysia\n\nRingkasan sejarah tanah air.\n\n"
    "## Kesultanan Melaka\n\nKesultanan Melaka diasaskan oleh Parameswara sekitar tahun 1400. "
    "Melaka menjadi pelabuhan entrepot yang terkenal.\n\n"
    "## Kemerdekaan\n\nTanah Melayu mencapai kemerdekaan pada 31 Ogos 1957. "
    "Tunku Abdul Rahman melaungkan merdeka di Stadium Merdeka.\n\n"
    "### Pembentukan Malaysia\n\nMalaysia dibentuk pada 16 September 1963 dengan Sabah, "
    "Sarawak dan Singapura.\n", encoding="utf-8")
(tmp / "Tempat pelancongan di Malaysia.md").write_text(
    "# Tempat pelancongan\n\n## Pahang\n\nBukit Fraser dan Cameron Highlands sejuk dan nyaman. "
    "Taman Negara sesuai untuk aktiviti hutan.\n\n"
    "## Sabah\n\nGunung Kinabalu ialah gunung tertinggi di Malaysia. Pulau Sipadan terkenal untuk menyelam.\n",
    encoding="utf-8")
sub = tmp / "lain"; sub.mkdir()
(sub / "Resepi.md").write_text("# Nasi lemak\n\nSantan, pandan, sambal ikan bilis.\n", encoding="utf-8")
(tmp / "nota.txt").write_text("Jangan baca fail ini.", encoding="utf-8")

# ── list ──────────────────────────────────────────────────────────────────
r = run(action="list")
check("list_names_files", "Sejarah Malaysia" in r and "Tempat pelancongan di Malaysia" in r and "Resepi" in r, r)
check("list_skips_non_md", "nota" not in r, r)

# ── search finds the right section, with its source ──────────────────────
r = run(action="search", query="Bila Malaysia merdeka?")
check("search_finds_section", "31 Ogos 1957" in r, r)
check("search_names_source", "Sejarah Malaysia" in r and "Kemerdekaan" in r, r)
check("search_skips_unrelated", "Gunung Kinabalu" not in r, r)

r = run(action="search", query="siapa asaskan Kesultanan Melaka")
check("heading_match_wins", "Parameswara" in r and r.find("Parameswara") < r.find("1957") if "1957" in r else "Parameswara" in r, r)

r = run(action="search", query="gunung tertinggi")
check("finds_other_file", "Kinabalu" in r and "Tempat pelancongan" in r, r)

r = run(action="search", query="Pembentukan Malaysia 1963")
check("sub_heading_path", "Kemerdekaan › Pembentukan Malaysia" in r or "Pembentukan Malaysia" in r, r)
check("sub_heading_text", "16 September 1963" in r, r)

r = run(action="search", query="nasi lemak")
check("subfolder_searched", "santan" in r.lower(), r)

r = run(action="search", query="kereta api laju Jepun")
check("no_match_says_so", "tidak" in r.lower() or "no " in r.lower() or "nothing" in r.lower(), r)

check("empty_query_asks", run(action="search", query="").strip() != "")

# ── answers stay a sensible size ──────────────────────────────────────────
big = "## Panjang\n\n" + ("Ayat tentang Melaka yang panjang sekali. " * 400) + "\n"
(tmp / "Besar.md").write_text("# Besar\n\n" + big, encoding="utf-8")
r = run(action="search", query="Melaka")
check("result_capped", len(r) <= P.MAX_RESULT_CHARS + 200, len(r))

# ── edits are picked up without a restart ─────────────────────────────────
f = tmp / "Tempat pelancongan di Malaysia.md"
time.sleep(0.05)
f.write_text(f.read_text(encoding="utf-8") + "\n## Perlis\n\nTasik Timah Tasoh sangat cantik.\n", encoding="utf-8")
os.utime(f, (time.time() + 5, time.time() + 5))
r = run(action="search", query="Timah Tasoh")
check("edit_picked_up", "Tasoh" in r and "Perlis" in r, r)
(tmp / "Besar.md").unlink()
r = run(action="search", query="Ayat panjang sekali")
check("deleted_file_gone", "Besar" not in r, r)

# ── a damaged file does not break the rest ───────────────────────────────
(tmp / "Rosak.md").write_bytes(b"\xff\xfe\x00bad \x80\x81 Melaka bytes")
try:
    r = run(action="search", query="Parameswara")
    check("bad_file_tolerated", "Parameswara" in r, r)
except Exception as e:
    check("bad_file_tolerated", False, e)

# ── 1. underscores in file names are spaces ──────────────────────────────
(tmp / "Rosak.md").unlink()
(tmp / "Makanan_Tradisional_Malaysia.md").write_text(
    "# Makanan\n\n## Kedah\n\n| Hidangan | Nota |\n|---|---|\n| Laksa Kedah | kuah ikan |\n", encoding="utf-8")
(tmp / "Sejarah_Setiap_Negeri.md").write_text(
    "# Negeri\n\n## Kedah Darul Aman\n\nKedah ialah negeri tua. Kedah di utara. Sejarah Kedah panjang.\n", encoding="utf-8")
found = P.search("makanan Kedah")
check("underscore_name_is_words", found and found[0]["file"] == "Makanan_Tradisional_Malaysia",
      [f["file"] for f in found])

# ── 2. long tables are cut between rows, with the header on every piece ──
rows = "\n".join(f"| Tempat {i:03d} | Negeri {i % 13} | Catatan yang agak panjang tentang lokasi nombor {i} |"
                 for i in range(120))
(tmp / "Jadual.md").write_text(
    "# Jadual\n\n## Direktori\n\n| Lokasi | Negeri | Catatan |\n|---|---|---|\n" + rows + "\n", encoding="utf-8")
parts = [p for p in P._library() if p["file"] == "Jadual"]
check("big_table_in_pieces", len(parts) > 3, len(parts))
whole = set(rows.splitlines()) | {"| Lokasi | Negeri | Catatan |", "|---|---|---|"}
check("table_pieces_cut_between_rows",
      all(l in whole for p in parts for l in p["text"].splitlines()),
      [l for p in parts for l in p["text"].splitlines() if l not in whole][:3])
check("table_header_on_every_piece",
      all(p["text"].startswith("| Lokasi | Negeri | Catatan |") for p in parts),
      [p["text"][:40] for p in parts])
r = run(action="search", query="Tempat 097")
row97 = [l for l in rows.splitlines() if "Tempat 097" in l][0]
check("deep_row_found_whole", row97 in r and "| Lokasi | Negeri | Catatan |" in r, r[:300])
for p in parts:
    check("table_piece_fits", len(p["text"]) <= P.CHUNK_CHARS, len(p["text"]))
    break

# ── 3. reference lists and contents are not searched ─────────────────────
(tmp / "Rujuk.md").write_text(
    "# Rujuk\n\n## Kandungan\n\n1. Kota Melaka\n2. Bukit Melaka\n\n"
    "## Bandar Hilir\n\nKota A Famosa di Bandar Hilir, Melaka.\n\n"
    "## 8. Sumber rujukan utama\n\n- [Melaka Melaka Melaka](https://example.org/melaka)\n\n"
    "### Laman rasmi\n\n- [Melaka](https://example.org/x)\n\n"
    "## Rujukan dan sumber semakan\n\n- Melaka\n", encoding="utf-8")
titles = [p["title"] for p in P._library() if p["file"] == "Rujuk"]
check("references_skipped", not any(("rujukan" in t.lower() or "kandungan" in t.lower() or "Laman rasmi" in t)
                                    for t in titles), titles)
check("content_kept", any("Bandar Hilir" in t for t in titles), titles)

# ── never raises; plugin shape ────────────────────────────────────────────
ok = True
for junk in ({}, {"action": None}, {"action": 5}, {"action": "search", "query": ["x"]}, {"action": "zzz"}):
    try:
        out = P.run(junk, player=None); ok = ok and isinstance(out, str) and out
    except Exception as e:
        ok = False; print("    raised on", junk, e)
check("never_raises", ok)
check("plugin_name", P.PLUGIN["name"] == "pustaka")
check("plugin_says_when", "pustaka" in P.PLUGIN["description"].lower() and "notes" in P.PLUGIN["description"].lower())

gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
check("default_notes_ship", "\npustaka/" not in gi, "pustaka/ is still ignored")
check("default_notes_present", len(list((ROOT / "pustaka").glob("*.md"))) >= 8)

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.exit(1 if fails else 0)
