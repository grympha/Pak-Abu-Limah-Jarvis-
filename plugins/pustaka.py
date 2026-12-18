"""
plugins/pustaka.py — the user's own notes, as .md files Pak Abu can look things up in.

Put Markdown files in the `pustaka/` folder (sub-folders are fine), e.g.
"Sejarah Malaysia.md" or "Tempat pelancongan di Malaysia.md". Each file is cut
at its headings; a question is matched against those parts and only the best
few are handed to the model, so a large library does not slow every turn.

Files are read again when they change: edit, add or delete a note and the next
question sees it, with no restart. The folder ships with default Malaysia notes
and is tracked in git: a note added here is pushed with the rest, so keep
anything private out of it.

Matching is by words, not meaning, but a word inside a longer word counts
("merdeka" finds "kemerdekaan"), which covers most Malay affixes.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

PUSTAKA_DIR = Path(__file__).resolve().parents[1] / "pustaka"

MAX_RESULTS = 3
MAX_RESULT_CHARS = 2400       # what one answer may hand the model
CHUNK_CHARS = 1200            # a long section is cut into parts this big
MAX_FILE_BYTES = 2_000_000    # a file bigger than this is skipped

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
# Letters and digits only: "_" splits words, so "Makanan_Tradisional" is two.
_WORD = re.compile(r"[^\W_]+", re.UNICODE)
# Sections that only list sources or contents: their words match everything
# and their links answer nothing, so they are not searched (nor what is under them).
_SKIP_WORDS = {"rujukan", "kandungan", "reference", "references", "contents",
               "bibliografi", "bibliography"}
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}")
# Question words and fillers in Malay and English: they match everything.
_STOP = set("""
a an the of to in on at for and or is are was were be been do does did what who
whom which when where why how about tell me my your i you it this that these those
with from by as can could please give list any some there their they he she we us
apa siapa bila bilakah mana manakah di ke dari ialah adalah yang dan atau ini itu
dengan untuk pada oleh tentang beritahu saya aku kami kita boleh tak tidak ada
berapa bagaimana kenapa mengapa sila tolong je ke la lah kah pun juga dalam
""".split())

_lock = threading.Lock()
_cache: dict[str, tuple[float, int, list[dict]]] = {}   # path -> (mtime, size, parts)


def _words(text: str) -> list[str]:
    return [w for w in _WORD.findall((text or "").lower())
            if w not in _STOP and (len(w) > 1 or w.isdigit())]


def _read(path: Path) -> str:
    raw = path.read_bytes()[:MAX_FILE_BYTES]
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("utf-8", errors="replace")


def _cut_words(text: str, size: int) -> list[str]:
    """A single line too long for a part: cut at spaces."""
    out = []
    while len(text) > size:
        cut = text.rfind(" ", 0, size)
        cut = cut if cut > size // 2 else size
        out.append(text[:cut].strip()); text = text[cut:].strip()
    return out + ([text] if text else [])


def _split_block(block: str) -> list[str]:
    """A paragraph or table too big for one part: cut between lines, never
    inside one. A table keeps its header row on every piece, so a row read on
    its own still says what its columns are."""
    lines = block.split("\n")
    head: list[str] = []
    if (len(lines) > 2 and lines[0].lstrip().startswith("|")
            and _TABLE_RULE.match(lines[1])):
        head, lines = lines[:2], lines[2:]
    room = CHUNK_CHARS - sum(len(h) + 1 for h in head)
    out, cur, used = [], [], 0
    for line in lines:
        for piece in (_cut_words(line, room) if len(line) > room else [line]):
            if cur and used + len(piece) + 1 > room:
                out.append("\n".join(head + cur)); cur, used = [], 0
            cur.append(piece); used += len(piece) + 1
    if cur:
        out.append("\n".join(head + cur))
    return out


def _chunks(text: str) -> list[str]:
    """Cut a long section at paragraph breaks into parts of at most CHUNK_CHARS."""
    text = text.strip()
    if len(text) <= CHUNK_CHARS:
        return [text] if text else []
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        if len(para) > CHUNK_CHARS:                      # a big table or paragraph
            if cur:
                out.append(cur); cur = ""
            out.extend(_split_block(para))
            continue
        if cur and len(cur) + len(para) + 2 > CHUNK_CHARS:
            out.append(cur); cur = ""
        cur = f"{cur}\n\n{para}" if cur else para
    if cur.strip():
        out.append(cur.strip())
    return out


def _skipped(stack) -> bool:
    return any(_SKIP_WORDS & set(_WORD.findall(t.lower())) for _l, t in stack)


def _parse(path: Path, rel: str) -> list[dict]:
    """The file as parts: {file, title, text, head (set), body (list)}."""
    name = Path(rel).with_suffix("").as_posix()
    stack: list[tuple[int, str]] = []
    parts: list[dict] = []
    lines: list[str] = []

    def flush():
        body = "\n".join(lines).strip()
        lines.clear()
        if not body or _skipped(stack):
            return
        title = " › ".join(t for _l, t in stack) or name
        head = set(_words(title)) | set(_words(name))
        for piece in _chunks(body):
            parts.append({"file": name, "title": title, "text": piece,
                          "head": head, "body": _words(piece)})

    for line in _read(path).splitlines():
        m = _HEADING.match(line)
        if m:
            flush()
            level = len(m.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, m.group(2).strip()))
        else:
            lines.append(line)
    flush()
    return parts


def _files() -> list[tuple[Path, str]]:
    if not PUSTAKA_DIR.is_dir():
        return []
    out = []
    for p in sorted(PUSTAKA_DIR.rglob("*.md")):
        if p.is_file() and not any(s.startswith(".") for s in p.relative_to(PUSTAKA_DIR).parts):
            out.append((p, p.relative_to(PUSTAKA_DIR).as_posix()))
    return out


def _library() -> list[dict]:
    """Every part of every note, re-reading only files that changed."""
    with _lock:
        seen, parts = set(), []
        for path, rel in _files():
            key = str(path)
            seen.add(key)
            try:
                st = path.stat()
                hit = _cache.get(key)
                if hit is None or hit[0] != st.st_mtime or hit[1] != st.st_size:
                    _cache[key] = (st.st_mtime, st.st_size, _parse(path, rel))
                parts.extend(_cache[key][2])
            except Exception as e:                       # one bad file, not all
                print(f"[Pustaka] skipped {rel}: {e}")
        for key in [k for k in _cache if k not in seen]:
            del _cache[key]
        return parts


def _hits(q: str, part: dict) -> tuple[bool, int]:
    """Does this query word appear in the part, and how strongly."""
    def has(words) -> int:
        n = 0
        for w in words:
            if w == q:
                n += 2
            elif len(q) >= 5 and q in w:
                n += 1
        return n
    h = has(part["head"])
    b = min(has(part["body"]), 6)
    return (h > 0 or b > 0), h * 4 + b


def search(query: str) -> list[dict]:
    terms = list(dict.fromkeys(_words(query)))
    if not terms:
        return []
    scored = []
    for part in _library():
        cover, score = 0, 0
        for q in terms:
            found, s = _hits(q, part)
            cover += found
            score += s
        if cover:
            scored.append((cover, score, part))
    if not scored:
        return []
    best_cover = max(c for c, _s, _p in scored)
    top = [x for x in scored if x[0] == best_cover]
    best = max(s for _c, s, _p in top)
    top = [x for x in top if x[1] >= best * 0.4]
    top.sort(key=lambda x: (-x[1], x[2]["file"], x[2]["title"]))
    return [p for _c, _s, p in top[:MAX_RESULTS]]


def _names() -> list[str]:
    return [Path(rel).with_suffix("").as_posix() for _p, rel in _files()]


def _empty_text() -> str:
    try:
        PUSTAKA_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:
        pass
    return (f"Your Pustaka is empty. Put your notes as .md files in {PUSTAKA_DIR} "
            "and I can look things up in them.")


def _do_search(query: str) -> str:
    if not query:
        return "What should I look up in your Pustaka notes?"
    if not _files():
        return _empty_text()
    found = search(query)
    if not found:
        return ("Nothing in your Pustaka notes matches that. Answer from general "
                "knowledge if you can, and say it is not from the user's notes.")
    out = ["From the user's own Pustaka notes (answer from these, and say so):"]
    room = MAX_RESULT_CHARS - len(out[0])
    for p in found:
        head = f"\n\n[{p['title']}] ({p['file']}.md)\n"
        text = p["text"]
        if len(head) + len(text) > room:
            text = text[:max(0, room - len(head) - 1)]
            nl = text.rfind("\n")                        # end on a whole line / row
            if nl > 0:
                text = text[:nl]
            if len(text) < 80:                           # nothing useful left
                break
            text = text.rstrip() + "…"
        if room - len(head) < 80:
            break
        out.append(head + text)
        room -= len(head) + len(text)
    return "".join(out)


def _do_list() -> str:
    names = _names()
    if not names:
        return _empty_text()
    shown = ", ".join(names[:30]) + (f", and {len(names) - 30} more" if len(names) > 30 else "")
    return f"Your Pustaka has {len(names)} note{'s' if len(names) != 1 else ''}: {shown}."


def _description() -> str:
    try:
        names = _names()[:12]
    except Exception:
        names = []
    now = f" Notes there now: {', '.join(names)}." if names else ""
    return ("Look things up in the user's own Pustaka notes (their .md files: history, "
            "places, recipes, anything they wrote down). Use action='search' with the "
            "question's key words BEFORE answering from general knowledge or the web "
            "whenever the question could be in those notes, and say the answer comes "
            "from their notes. action='list' names the notes." + now)


PLUGIN = {
    "name": "pustaka",
    "description": _description(),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["search", "list"]},
            "query": {"type": "STRING", "description": "Key words to look up, e.g. 'Kesultanan Melaka diasaskan'"},
        },
        "required": ["action"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        action = str(p.get("action") or "search").strip().lower()
        q = p.get("query")
        query = q.strip() if isinstance(q, str) else ""
        if action == "list":
            return _do_list()
        if action == "search":
            return _do_search(query)
        return "I can search your Pustaka notes or list them."
    except Exception as e:                                   # never raise
        return f"Sorry, I couldn't read your Pustaka notes ({type(e).__name__})."
