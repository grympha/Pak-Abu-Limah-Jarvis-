"""Folder hologram: which folders may be shown, how they are listed, what may be
opened in its own app (core/folder_view.py). Read only; never writes the user's files.

    python tools/test_folder_view.py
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

from core import folder_view as FV
from core import user_dirs

# ── kinds ────────────────────────────────────────────────────────────────────
check("kind_pdf", FV.kind_of("a.PDF") == "pdf")
check("kind_image", FV.kind_of("x.jpg") == "image")
check("kind_program_exe", FV.kind_of("s.exe") == "program")
check("kind_program_macro", FV.kind_of("m.docm") == "program")
check("kind_program_link", FV.kind_of("p.lnk") == "program")
check("kind_folder", FV.kind_of("d", True) == "folder")
check("kind_office", FV.kind_of("n.docx") == "office")
check("kind_video", FV.kind_of("v.mp4") == "video")

# ── the real known folders (before any override) ─────────────────────────────
dl = user_dirs.find("downloads")
if dl is not None:
    check("resolve_downloads", FV.resolve("downloads") == dl.resolve(), FV.resolve("downloads"))
    check("resolve_malay", FV.resolve("muat turun") == dl.resolve(), FV.resolve("muat turun"))
    check("resolve_my_folder", FV.resolve("my Downloads folder") == dl.resolve())
check("home_is_root", Path.home().resolve() in FV.roots(), FV.roots())

# ── a temp folder as the only root ───────────────────────────────────────────
tmp = Path(tempfile.mkdtemp()).resolve()
FV._roots_override = [tmp]
(tmp / "b_dir").mkdir(); (tmp / "a_dir").mkdir()
for name, t in (("old.txt", 100), ("new.pdf", 200), (".hidden", 300)):
    (tmp / name).write_text("x", encoding="utf-8"); os.utime(tmp / name, (t, t))
entries = FV.list_folder(tmp)
check("listing_order", [e.name for e in entries] == ["a_dir", "b_dir", "new.pdf", "old.txt"],
      [e.name for e in entries])
check("entry_fields", entries[2].kind == "pdf" and entries[0].is_dir and entries[2].path == str(tmp / "new.pdf"),
      entries[2])

many = list(range(25))
check("pages_25", FV.pages(many) == 3)
check("page_of_last", FV.page_of(many, 2) == [24])
check("pages_empty", FV.pages([]) == 1)

check("allowed_inside", FV.allowed(tmp / "a_dir"))
check("not_windows", not FV.allowed(Path("C:/Windows")))
check("not_network", not FV.allowed(r"\\server\share"))
check("dotdot_out", not FV.allowed(tmp / "a_dir" / ".." / ".."))
check("parent_top_none", FV.parent(tmp) is None)
check("parent_inside", FV.parent(tmp / "a_dir") == tmp)
check("resolve_path", FV.resolve(str(tmp / "a_dir")) == tmp / "a_dir")
check("resolve_outside_none", FV.resolve("C:\\Windows") is None)
check("resolve_file_none", FV.resolve(str(tmp / "old.txt")) is None)

check("open_pdf_ok", FV.can_open_in_app("x.pdf"))
check("open_exe_no", not FV.can_open_in_app("x.exe"))
check("open_html_no", not FV.can_open_in_app("x.html"))
check("open_xlsm_no", not FV.can_open_in_app("x.xlsm"))

started = []
FV.os.startfile = lambda p: started.append(str(p))
out = FV.open_in_app(tmp / "new.pdf")
check("open_in_app_pdf", started == [str(tmp / "new.pdf")], (started, out))
(tmp / "tool.exe").write_text("x", encoding="utf-8")
out = FV.open_in_app(tmp / "tool.exe")
check("open_in_app_exe_refused", len(started) == 1 and "won't" in out.lower(), out)
out = FV.open_in_app(Path("C:/Windows/notepad.exe"))
check("open_in_app_outside_refused", len(started) == 1 and "only show your own" in out.lower(), out)
FV.os.startfile = lambda p: (_ for _ in ()).throw(OSError("no app"))
try:
    out = FV.open_in_app(tmp / "new.pdf")
    check("open_in_app_never_raises", isinstance(out, str) and "couldn't" in out.lower(), out)
except Exception as e:
    check("open_in_app_never_raises", False, e)

real_scandir = FV.os.scandir
def denied(p): raise PermissionError("denied")
FV.os.scandir = denied
try:
    FV.list_folder(tmp)
    check("denied_raises_permission", False, "no error")
except PermissionError:
    check("denied_raises_permission", True)
FV.os.scandir = real_scandir

big = tmp / "big"; big.mkdir()
for i in range(2500):
    (big / f"f{i}.txt").touch()
check("cap_entries", len(FV.list_folder(big)) == FV.MAX_ENTRIES)

# ── review fixes ─────────────────────────────────────────────────────────────
check("py_preview_not_open", FV.kind_of("tool.py") == "text" and not FV.can_open_in_app("tool.py"))
touched = []
_real_resolve = FV.Path.resolve
FV.Path.resolve = lambda self, *a, **k: (touched.append(str(self)), _real_resolve(self, *a, **k))[1]
check("network_resolve_none", FV.resolve(r"\\host\share\x") is None)
check("network_allowed_false", not FV.allowed("//host/share"))
check("network_never_touched", not any("host" in t for t in touched), touched)
FV.Path.resolve = _real_resolve
newest = tmp / "newest"; newest.mkdir()
for i in range(2300):
    f = newest / f"a{i:05d}.txt"; f.touch(); os.utime(f, (i, i))
got = FV.list_folder(newest)
check("cap_keeps_newest", len(got) == FV.MAX_ENTRIES and got[0].name == "a02299.txt", got[0].name if got else None)

# a link named like a document that points at a program must not run
FV.os.startfile = lambda p: started.append(str(p))
n0 = len(started)
(tmp / "report.pdf").write_text("x", encoding="utf-8")
_res = FV.Path.resolve
FV.Path.resolve = lambda self, *a, **k: (tmp / "tool.exe") if self.name == "report.pdf" else _res(self, *a, **k)
out = FV.open_in_app(tmp / "report.pdf")
FV.Path.resolve = _res
check("link_to_program_refused", len(started) == n0 and "won't" in out.lower(), (started[n0:], out))

# ── other local hard drives (D:) ─────────────────────────────────────────────
FV._roots_override = None
import ctypes, os as _os
sysdrive = (_os.environ.get("SystemDrive") or "C:").upper()
fixed = [d for d in "DEFGHIJ" if ctypes.windll.kernel32.GetDriveTypeW(d + ":\\") == 3 and f"{d}:" != sysdrive]
if fixed:
    d0 = fixed[0]
    check("fixed_drive_is_root", Path(f"{d0}:/").resolve() in FV.roots(), FV.roots())
    check("fixed_drive_resolve", FV.resolve(f"{d0}:\\") == Path(f"{d0}:/").resolve(), FV.resolve(f"{d0}:\\"))
    check("spoken_drive", FV.resolve(f"{d0} drive") == Path(f"{d0}:/").resolve(), FV.resolve(f"{d0} drive"))
    check("spoken_drive_malay", FV.resolve(f"pemacu {d0}") == Path(f"{d0}:/").resolve())
    check("drive_top_has_no_parent", FV.parent(Path(f"{d0}:/")) is None)
else:
    print("  SKIP  fixed_drive_* (no second local hard drive)")
check("system_drive_root_refused", not FV.allowed(sysdrive + "\\"), FV.roots())
check("windows_still_refused", not FV.allowed(Path(sysdrive + "/Windows")))
FV._roots_override = [tmp]

# ── files that hold keys or passwords: never shown, never opened ─────────────
for n in ("api_keys.json", ".env", ".env.local", "server.pem", "my.key", "id_rsa", "id_ed25519",
          "credentials.json", "token.json", "vault.kdbx", "cert.pfx"):
    check(f"secret_{n}", FV.is_secret(n) and not FV.can_open_in_app(n))
check("normal_json_not_secret", not FV.is_secret("data.json") and FV.can_open_in_app("data.json"))

src = (ROOT / "core" / "folder_view.py").read_text(encoding="utf-8")
check("never_changes_files", not any(w in src for w in ("remove(", "unlink(", "rmtree", "rename(", "shutil.move", "copy")))

print(f"\n{'ALL PASS' if not fails else f'{fails} FAILED'}")
sys.stdout.flush(); os._exit(1 if fails else 0)
