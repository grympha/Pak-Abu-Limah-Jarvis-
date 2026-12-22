"""YouTube summarize / get_info take the link (or a search) - never a pop-up.

The old code opened a hidden Tk dialog from a worker thread and waited for it
for ever; summarize ignored the url it was given.
    python tools/test_youtube_link.py
"""
import os, sys, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
import actions.youtube_video as yt

fails = 0
def check(name, ok, info=""):
    global fails
    print(("  PASS  " if ok else "  FAIL  ") + name + ("" if ok else f"   {info!r}"[:300]))
    if not ok: fails += 1

def run(fn, p, sec=5):
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("r", fn(p, None, None)), daemon=True)
    t.start(); t.join(sec)
    return out.get("r", "HUNG")

URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
yt._ask_for_url = lambda *a, **k: (_ for _ in ()).throw(AssertionError("pop-up opened"))
seen = {}
yt._scrape_video_info = lambda vid: seen.setdefault("info", vid) and {"title": "T", "channel": "C"}
yt._TRANSCRIPT_OK = True
yt._get_transcript = lambda vid: seen.setdefault("tr", vid) and "words"
yt._summarize_with_gemini = lambda tr, url: "SUMMARY"
yt._scrape_first_video_url = lambda q: seen.setdefault("q", q) and URL

r = run(yt._handle_summarize, {"url": URL})
check("summarize_uses_given_url", r == "SUMMARY" and seen.get("tr") == "dQw4w9WgXcQ", r)
r = run(yt._handle_get_info, {"url": URL})
check("get_info_uses_given_url", "Title: T" in str(r), r)

seen.clear()
r = run(yt._handle_get_info, {"query": "Malaysia news"})
check("get_info_by_search", "Title: T" in str(r) and seen.get("q") == "Malaysia news", (r, seen))
r = run(yt._handle_summarize, {"query": "Malaysia news"})
check("summarize_by_search", r == "SUMMARY", r)

r = run(yt._handle_summarize, {})
check("no_link_asks_in_words", r != "HUNG" and "link" in str(r).lower(), r)
r = run(yt._handle_get_info, {})
check("no_link_no_hang_info", r != "HUNG" and "link" in str(r).lower(), r)

check("no_tk_dialog_left", "simpledialog" not in (ROOT / "actions/youtube_video.py").read_text(encoding="utf-8"))

# ── loading the action must not pull in pyautogui and OpenCV (76 MB, ~1 s) ──
import subprocess
code = ("import sys; sys.path.insert(0, '.'); import actions.youtube_video; "
        "print('cv2' in sys.modules, 'pyautogui' in sys.modules)")
out = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True, timeout=120)
check("import_without_opencv", out.stdout.strip().splitlines()[-1:] == ["False False"], (out.stdout, out.stderr[-300:]))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
