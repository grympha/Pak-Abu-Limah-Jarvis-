"""core/folder_view.py — the folder hologram's rules: which folders, what is in
them, and what may be opened in its own app.

    roots()            the user's own folders: home, the known folders
                       (desktop, documents, downloads, pictures, videos, music)
                       wherever Windows keeps them (OneDrive included), and the
                       other local hard drives (D:, ...) - never the Windows drive's
                       root, never a network or removable drive
    is_secret(name)    files that hold keys or passwords: never shown, never opened
    resolve(spoken)    "downloads" / "muat turun" / a path -> an allowed folder, or None
    allowed(path)      inside one of roots(), after resolving `..` and links;
                       network paths never
    parent(path)       one folder up, or None at the top of a root
    list_folder(path)  folders first (by name), then files newest first; hidden
                       and system files skipped; at most MAX_ENTRIES
    open_in_app(path)  the Windows default app, for an allowlist of document
                       and media kinds only - never a program, script or link

Read only. Nothing here changes, moves or deletes a file. No Qt.
"""
from __future__ import annotations

import os
import re
import stat
from pathlib import Path
from typing import NamedTuple

from core import user_dirs

PAGE = 12
MAX_ENTRIES = 2000

_roots_override: list | None = None        # tests put a temp folder here

_KNOWN = ("desktop", "documents", "downloads", "pictures", "videos", "music")
_SPOKEN = {
    "desktop": "desktop", "documents": "documents", "document": "documents", "dokumen": "documents",
    "downloads": "downloads", "download": "downloads", "muat turun": "downloads", "muatturun": "downloads",
    "pictures": "pictures", "picture": "pictures", "photos": "pictures", "gambar": "pictures",
    "videos": "videos", "video": "videos", "music": "music", "muzik": "music", "lagu": "music",
}
_DRIVE_SPOKEN = re.compile(
    r"^(?:(?:the|my|saya|aku)\s+)?(?:([a-z])\s*(?:drive|:)|(?:drive|pemacu|cakera)\s*([a-z]))"
    r"(?:\s+(?:saya|aku))?$", re.I)
# names of files that hold keys, tokens or passwords: a card only, never their text
_SECRET_NAMES = {"api_keys.json", "credentials.json", "client_secret.json", "token.json",
                 "tokens.json", "auth.json", "secrets.json", "id_rsa", "id_dsa", "id_ecdsa",
                 "id_ed25519", ".netrc", ".pgpass", ".git-credentials", ".npmrc", ".pypirc"}
_SECRET_EXTS = {"pem", "key", "pfx", "p12", "kdbx", "keystore", "jks", "ppk", "gpg", "asc"}
_FILLER = re.compile(r"\b(my|the|folder|fail|file|saya|aku|open|buka|show|tunjuk)\b", re.I)

_KINDS = {
    "image": {"jpg", "jpeg", "png", "gif", "bmp", "webp", "tif", "tiff", "heic"},
    "pdf": {"pdf"},
    "video": {"mp4", "mkv", "mov", "avi", "wmv", "webm", "m4v"},
    "audio": {"mp3", "wav", "m4a", "aac", "flac", "ogg", "wma"},
    "text": {"txt", "md", "csv", "json", "log", "xml", "yaml", "yml", "ini", "py", "srt"},
    "office": {"docx", "doc", "xlsx", "xls", "pptx", "ppt"},
    "program": {"exe", "bat", "cmd", "com", "ps1", "psm1", "vbs", "vbe", "js", "jse", "wsf", "wsh",
                "msi", "msp", "lnk", "url", "scr", "reg", "hta", "jar", "pyw", "cpl", "appref-ms",
                "docm", "dotm", "xlsm", "xltm", "xlam", "pptm", "potm", "ppsm", "html", "htm"},
}
# opened in their own app: documents and media only (an allowlist cannot grow a hole)
_OPENABLE = {"image", "pdf", "video", "audio", "text", "office"}
# shown as text, but Windows runs them when "opened": preview only
_NEVER_OPEN = {"py", "pyw", "pyc", "pyz", "rb", "pl", "sh", "psd1", "ahk", "lua", "php", "r"}
_SCAN_LIMIT = 50000                         # stop reading a folder after this many entries


class Entry(NamedTuple):
    name: str
    path: str
    is_dir: bool
    kind: str
    mtime: float
    size: int


def kind_of(path, is_dir: bool = False) -> str:
    if is_dir:
        return "folder"
    ext = Path(str(path)).suffix.lower().lstrip(".")
    for kind, exts in _KINDS.items():
        if ext in exts:
            return kind
    return "other"


def is_secret(path) -> bool:
    name = Path(str(path)).name.lower()
    if name in _SECRET_NAMES or name.startswith(".env"):
        return True
    if name.startswith("client_secret") and name.endswith(".json"):
        return True
    return name.rsplit(".", 1)[-1] in _SECRET_EXTS if "." in name else False


def _other_drives() -> list:
    """Local hard drives other than the one Windows lives on (D:, E: ...)."""
    if os.name != "nt":
        return []
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
    except Exception:
        return []
    system = (os.environ.get("SystemDrive") or "C:").upper()
    out = []
    for i in range(26):
        d = f"{chr(65 + i)}:"
        if mask & (1 << i) and d != system and k32.GetDriveTypeW(d + "\\") == 3:   # 3 = fixed
            out.append(Path(d + "\\"))
    return out


def _is_network(p: str) -> bool:
    return p.startswith("\\\\") or p.startswith("//")


def roots() -> list:
    if _roots_override is not None:
        return [Path(r).resolve() for r in _roots_override]
    out = [Path.home().resolve()]
    for name in _KNOWN:
        try:
            f = user_dirs.find(name)
        except Exception:
            f = None
        if f is not None:
            r = Path(f).resolve()
            if not _is_network(str(r)) and not any(r == o or r.is_relative_to(o) for o in out):
                out.append(r)
    for d in _other_drives():
        if not any(o.is_relative_to(d) for o in out):
            out.append(d)
        else:                                # a known folder lives there: the drive covers it
            out = [o for o in out if not o.is_relative_to(d)] + [d]
    return out


def _root_of(path):
    try:
        raw = str(path)
        if _is_network(raw) or _is_network(os.path.expandvars(raw)):
            return None
        p = Path(path).resolve()
    except Exception:
        return None
    if _is_network(str(p)):
        return None
    best = None
    for r in roots():
        if p == r or p.is_relative_to(r):
            if best is None or len(r.parts) > len(best.parts):
                best = r
    return best


def allowed(path) -> bool:
    return _root_of(path) is not None


def resolve(spoken: str):
    """A spoken folder name or a path -> an allowed, existing folder, else None."""
    s = str(spoken or "").strip().strip('"')
    if not s:
        return None
    if re.search(r"[\\/:]", s):
        if _is_network(s) or _is_network(os.path.expandvars(os.path.expanduser(s))):
            return None                     # never reach out to another machine
        try:
            p = Path(os.path.expandvars(os.path.expanduser(s))).resolve()
        except Exception:
            return None
        return p if p.is_dir() and allowed(p) else None
    m = _DRIVE_SPOKEN.match(re.sub(r"\s+", " ", s.replace("folder", "")).strip())
    if m:
        p = Path(f"{(m.group(1) or m.group(2)).upper()}:\\")
        return p if p.is_dir() and allowed(p) else None
    words = re.sub(r"\s+", " ", _FILLER.sub(" ", s)).strip().lower()
    name = _SPOKEN.get(words) or _SPOKEN.get(words.replace(" ", ""))
    if name is None:
        return None
    if _roots_override is not None:
        for r in roots():
            cand = r / name.capitalize()
            if cand.is_dir():
                return cand
        return None
    f = user_dirs.find(name)
    if f is None:
        return None
    p = Path(f).resolve()
    return p if allowed(p) else None


def parent(path):
    """One folder up, or None at the top of the allowed folder it is in."""
    root = _root_of(path)
    if root is None:
        return None
    p = Path(path).resolve()
    return None if p == root else p.parent


def _hidden(e: os.DirEntry) -> bool:
    if e.name.startswith("."):
        return True
    try:
        attrs = getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0)
    except OSError:
        return True
    return bool(attrs & (getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 2) | getattr(stat, "FILE_ATTRIBUTE_SYSTEM", 4)))


def list_folder(path) -> list:
    """Raises PermissionError / FileNotFoundError / NotADirectoryError only."""
    dirs, files = [], []
    with os.scandir(str(path)) as it:
        for e in it:
            if len(dirs) + len(files) >= _SCAN_LIMIT:
                break
            try:
                if _hidden(e):
                    continue
                is_dir = e.is_dir(follow_symlinks=False)
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            item = Entry(e.name, os.path.join(str(path), e.name), is_dir, kind_of(e.name, is_dir),
                         float(st.st_mtime), 0 if is_dir else int(st.st_size))
            (dirs if is_dir else files).append(item)
    dirs.sort(key=lambda x: x.name.lower())
    files.sort(key=lambda x: -x.mtime)
    return (dirs + files)[:MAX_ENTRIES]      # sorted first, so the newest files stay


def pages(entries: list) -> int:
    return max(1, -(-len(entries) // PAGE))


def page_of(entries: list, page: int) -> list:
    page = max(0, min(int(page), pages(entries) - 1))
    return list(entries[page * PAGE:(page + 1) * PAGE])


def can_open_in_app(path) -> bool:
    if is_secret(path) or Path(str(path)).suffix.lower().lstrip(".") in _NEVER_OPEN:
        return False
    return kind_of(path) in _OPENABLE


def open_in_app(path) -> str:
    """Open a file in its Windows app, if it is the user's and a safe kind."""
    name = Path(str(path)).name
    try:
        if not allowed(path):
            return "I can only show your own folders."
        real = Path(path).resolve()             # a link runs its target: judge the target too
        if (not allowed(real) or not can_open_in_app(path) or not can_open_in_app(real)
                or real.is_dir()):
            return "I won't open that kind of file from here."
        os.startfile(str(real))
        return f"Opened {name} in its app."
    except Exception as e:
        return f"I couldn't open {name} ({e})."
