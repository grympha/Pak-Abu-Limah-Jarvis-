# Folder Hologram Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Say "buka folder Downloads" and browse that folder as floating 3D hologram tiles in Pak Abu's window, previewing and opening files with hand gestures or voice, while the rest of Pak Abu dims.

**Architecture:** Pure logic with no Qt (`core/folder_view.py` for paths, listing and the open allowlist; `core/folder_preview.py` for PDF/text/Office previews) feeds a QPainter widget (`gui/folder_holo.py`) laid over the centre of the window. The gesture worker gains a pointer mode (point, pinch, swipes) that the window switches on only while the hologram is open. A voice plugin (`plugins/folder_holo.py`) drives the same hologram through thread-safe `JarvisUI` methods.

**Tech Stack:** Python 3.11, PyQt6 (QPainter, QtMultimedia QVideoSink), MediaPipe hand landmarks (already used), pypdfium2 (installed with pdfplumber), python-docx, python-pptx, openpyxl, Pillow.

**Spec:** `docs/superpowers/specs/2026-12-18-folder-hologram-design.md`

## Global Constraints

- Plugins and core modules never import or touch Qt widgets; window changes go through a `pyqtSignal` on `MainWindow` and a thin `JarvisUI` method that only emits it (pattern: `show_content` / `_content_sig` / `_show_content`).
- Colours only from `C` in `gui/theme.py`; fonts only from `gui/style.py` (`hud_font`, `mono_font`, `px_font`).
- Only libraries already in `requirements.txt`; no new package.
- Plugin `run()` returns a short string within seconds, never raises, works with `player=None`.
- Tests are scripts in `tools/` that print `ALL PASS`, run with `D:\Jarvis\PakAbu\.venv\Scripts\python.exe`, use `QT_QPA_PLATFORM=offscreen` for Qt, never open the real webcam, never write the user's settings or memory (patch `config_manager` writers as `tools/test_gesture_window.py` does).
- Browse, preview and open only: no move, copy, rename or delete anywhere in this feature.
- Only the user's own folders: `Path.home()` and below, plus the folders `core/user_dirs.find(name)` returns for desktop, documents, downloads, pictures, videos, music; network paths (`\\server\share`) always refused; paths checked after `Path.resolve()`.
- Open-in-app allowlist only (images, PDF, .docx .xlsx .pptx .doc .xls .ppt, text-like, audio, video); everything else refused with "I won't open that kind of file from here".
- Point, pinch and swipes fire only in pointer mode (hologram open). Gestures never approve CONFIRM.
- 12 tiles per page, folders first, then files newest first; hidden and system files skipped.
- The rest of the window dims to opacity 0.25 while the hologram is open and returns to 1.0 when it closes; the CONFIRM banner and quiz are never dimmed.
- Commit only when the user asks. Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A pinch held about a second while pointing must not also mute the mic** (the held-fist rule). Expected: in pointer mode, `fist` does not fire while a pinch is active. Test in Task 3.
2. **The hologram is open when Pak Abu is restarted or gestures are toggled.** Expected: turning gestures on while the hologram is open starts the worker already in pointer mode; turning them off leaves voice working. Test in Task 5.
3. **A folder holding thousands of files, or one Windows denies access to.** Expected: listing returns quickly with the first pages (cap 2000 entries) and a denied folder gives "I can't read that folder" rather than an exception. Test in Task 1.
4. **A PDF that is password-protected or broken.** Expected: the preview shows the file card ("can't preview this file") and nothing raises. Test in Task 2.
5. **Something else takes the centre (live camera, a video for another request, a picture) while the hologram is open.** Expected: the hologram closes and everything undims. Test in Task 5.

---

### Task 1: Folder rules and listing (`core/folder_view.py`)

**Files:**
- Create: `core/folder_view.py`
- Test: `tools/test_folder_view.py`

**Interfaces:**
- Produces:
  - `PAGE = 12`, `MAX_ENTRIES = 2000`
  - `class Entry(NamedTuple): name: str; path: str; is_dir: bool; kind: str; mtime: float; size: int`
  - `kind_of(path: str | Path, is_dir: bool = False) -> str` — one of `"folder" "image" "pdf" "video" "audio" "text" "office" "program" "other"`
  - `roots() -> list[Path]` — the allowed top folders, resolved, no duplicates
  - `resolve(spoken: str) -> Path | None` — "downloads" / "Documents" / "my pictures" / a path, to an allowed folder; None when not allowed or not a folder
  - `allowed(path: str | Path) -> bool`
  - `parent(path: str | Path) -> Path | None` — None at the top of an allowed root
  - `list_folder(path: str | Path) -> list[Entry]` — raises `PermissionError` / `FileNotFoundError` only; skips hidden/system; folders first (by name), then files newest first; at most `MAX_ENTRIES`
  - `page_of(entries: list, page: int) -> list` and `pages(entries: list) -> int` (at least 1)
  - `can_open_in_app(path: str | Path) -> bool`
  - `open_in_app(path: str | Path) -> str` — checks `allowed` and `can_open_in_app`, then `os.startfile`; returns a short sentence; never raises

- [ ] **Step 1: Write the failing test** `tools/test_folder_view.py` using a temp folder patched in as the only root (`FV._roots_override = [tmp]` seam, read by `roots()`):
  - `kind_of("a.PDF") == "pdf"`, `kind_of("x.jpg") == "image"`, `kind_of("s.exe") == "program"`, `kind_of("m.docm") == "program"`, `kind_of("p.lnk") == "program"`, `kind_of("d", True) == "folder"`
  - listing of a temp folder with `b_dir/`, `a_dir/`, `old.txt` (mtime 100), `new.pdf` (mtime 200), `.hidden` gives names `["a_dir","b_dir","new.pdf","old.txt"]`
  - `pages` of 25 entries == 3, `page_of(entries, 2)` has 1 item, `pages([]) == 1`
  - `allowed(tmp / "a_dir")` True; `allowed(Path("C:/Windows"))` False; `allowed(r"\\server\share")` False; `allowed(tmp / "a_dir" / ".." / "..")` False
  - `parent(tmp) is None`, `parent(tmp / "a_dir") == tmp`
  - `resolve("downloads")` returns `user_dirs.find("downloads")` when `_roots_override` is None (skip the check if that folder does not exist)
  - `can_open_in_app("x.pdf")` True, `("x.exe")` False, `("x.html")` False, `("x.xlsm")` False
  - `open_in_app` with `os.startfile` patched: `x.pdf` inside root calls it once; `x.exe` and a path outside the root do not, and return a sentence containing "won't" / "only show your own"
  - `list_folder` on a path whose `os.scandir` is patched to raise `PermissionError` raises `PermissionError` (the caller turns it into words)
  - 2500 files in a folder → `len(list_folder(...)) == MAX_ENTRIES`
  - source of `core/folder_view.py` contains none of `remove(`, `unlink(`, `rmtree`, `rename(`, `shutil.move`, `copy`

- [ ] **Step 2: Run it** — `.venv\Scripts\python.exe tools\test_folder_view.py` — Expected: fails with `ModuleNotFoundError: core.folder_view`.

- [ ] **Step 3: Implement `core/folder_view.py`.** Hidden/system via `st_file_attributes & (FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM)` on Windows, plus a leading dot. `allowed()` resolves with `Path.resolve()` and rejects anything starting `\\`; it is allowed when it equals or is inside one of `roots()` (`Path.is_relative_to`). `resolve(spoken)` strips filler words ("my", "folder", "the") and maps the six known names (English and Malay: "muat turun", "dokumen", "gambar", "video", "muzik", "desktop") through `user_dirs.find`. `open_in_app` is the only place that calls `os.startfile`.

- [ ] **Step 4: Run it** — Expected: `ALL PASS`.

---

### Task 2: Previews (`core/folder_preview.py`)

**Files:**
- Create: `core/folder_preview.py`
- Test: `tools/test_folder_preview.py`

**Interfaces:**
- Consumes: `kind_of` from Task 1.
- Produces (all run off the Qt thread; none import Qt; none raise):
  - `class Preview(NamedTuple): kind: str; title: str; info: str; png: bytes | None; text: str | None; page: int; pages: int`
    - `kind` is `"image" "pdf" "text" "video" "card"`; `info` is the caption ("6 pages · 412 KB", "4032×3024 · 3.1 MB")
  - `make(path: str | Path, page: int = 0, width: int = 900) -> Preview`
  - `pdf_page(path, page: int, width: int) -> tuple[bytes, int]` — PNG of that page and the page count (pypdfium2)
  - `text_of(path, limit: int = 6000) -> str` — plain text for text-like files; for .docx paragraphs, .pptx slide text ("— Slide 2 —" between slides), .xlsx first sheet as tab-separated rows (at most 60 rows)

- [ ] **Step 1: Write the failing test** `tools/test_folder_preview.py` making its own inputs in a temp folder: a 3-page PDF made with `pypdfium2.PdfDocument.new()` + `new_page` + `save`; a PNG made with Pillow (40×30); a .txt; a .docx (python-docx), .pptx (python-pptx, 2 slides), .xlsx (openpyxl); a .zip of random bytes; a "broken.pdf" of random bytes.
  - `make(pdf, 1).kind == "pdf"`, `.pages == 3`, `.page == 1`, `.png` starts with `b"\x89PNG"`, `"3 pages" in .info`
  - `make(pdf, 9).page == 2` (clamped)
  - `make(png).kind == "image"` and `"40×30" in .info`
  - `make(txt).kind == "text"` and the text is the file's
  - `.docx`, `.pptx` ("Slide 2" present), `.xlsx` (a cell value present) → `kind == "text"`
  - `make(zip).kind == "card"`; `make(broken.pdf).kind == "card"` and `"can't preview" in .info.lower()`
  - `make("missing.pdf").kind == "card"` (no exception)
  - `make(some .mp4 path).kind == "video"` with `png is None` (the window plays it)

- [ ] **Step 2: Run it** — Expected: fails with `ModuleNotFoundError: core.folder_preview`.

- [ ] **Step 3: Implement `core/folder_preview.py`.** PDF via `pypdfium2.PdfDocument(path)[page].render(scale=width / page_width).to_pil()` saved to PNG bytes; images: size read with Pillow, PNG bytes not needed (the window loads the file itself; return `png=None`, kind `"image"`); any exception → `card` with "Can't preview this file".

- [ ] **Step 4: Run it** — Expected: `ALL PASS`.

---

### Task 3: Pointer mode in the gesture worker (`core/gestures.py`)

**Files:**
- Modify: `core/gestures.py`
- Test: `tools/test_gestures.py` (extend; existing checks must still pass)

**Interfaces:**
- Produces:
  - Constants: `PINCH_ON = 0.28`, `PINCH_OFF = 0.42` (thumb-tip to index-tip distance ÷ wrist-to-middle-knuckle distance), `SWIPE_DIST = 0.22` (fraction of frame width or height), `SWIPE_TIME = 0.45` s, `SWIPE_GAP = 0.8` s, `SMOOTH = 0.35`
  - `class Pointer:` `feed(landmarks, t: float) -> list[tuple]` returning any of `("point", x, y)` (x, y in 0..1, **mirrored** so the user's right is +x, smoothed), `("pinch",)` once per pinch, `("swipe", "left" | "right" | "down")` once per swipe; `[]` with no hand; `pinching: bool` property
  - `Tracker.feed(landmarks, t, pinching: bool = False)` — while `pinching` is True, `"fist"` never fires
  - `Worker.__init__(..., on_pointer=None)` and `Worker.set_pointer_mode(on: bool)`; in pointer mode each frame also goes through a `Pointer` and its events go to `on_pointer(*event)`; out of pointer mode `on_pointer` is never called
- [ ] **Step 1: Write the failing tests** (add to `tools/test_gestures.py`), building landmarks with the file's `hand()` helper plus a `pinch_hand(dx)` (thumb tip moved onto the index tip) and moving `dx` over time:
  - pointing hand at `dx=0` then `dx=+0.1` → `point` x goes **down** (mirrored), values in 0..1
  - pinch_hand once → exactly one `("pinch",)` over 10 frames held; release then pinch again → a second one
  - hand moving `dx` from +0.15 to −0.15 within 0.3 s → one `("swipe", "right")` (mirrored: image-left is the user's right); the reverse → `"left"`; downward 0.25 in 0.3 s → `"down"`
  - the same movement over 1.0 s → no swipe; two swipes 0.3 s apart → only the first
  - `Tracker` fed a fist for 1.5 s with `pinching=True` → no `"mute"`; with `pinching=False` → `"mute"` (unchanged behaviour)
  - `Worker` built with `on_pointer=list.append` style recorder and its frame step driven by a fake (extract the per-frame body into `Worker._step(hands, tick)` so tests call it without a camera): pointer mode off → recorder empty; on → receives events
- [ ] **Step 2: Run** `tools/test_gestures.py` — Expected: new checks FAIL (`AttributeError: Pointer`), old ones PASS.
- [ ] **Step 3: Implement** `Pointer`, the `pinching` argument, `_step`, `set_pointer_mode`. Update the module docstring's list of gestures.
- [ ] **Step 4: Run** `tools/test_gestures.py` and `tools/test_gesture_window.py` — Expected: `ALL PASS` both.

---

### Task 4: The hologram widget (`gui/folder_holo.py`)

**Files:**
- Create: `gui/folder_holo.py`
- Test: `tools/test_folder_holo_widget.py`

**Interfaces:**
- Consumes: `Entry`, `PAGE`, `pages`, `page_of`, `kind_of` (Task 1); `Preview` (Task 2).
- Produces `class FolderHolo(QWidget)`:
  - Signals: `want_folder = pyqtSignal(str)`, `want_preview = pyqtSignal(str, int)` (path, page), `want_open = pyqtSignal(str)`, `closed = pyqtSignal()`
  - `set_listing(path: str, entries: list, crumb: str)` — tiles view, page 0
  - `set_preview(path: str, preview)` — preview view (`preview` is a Task 2 `Preview`)
  - `set_note(text: str)` — the short line at the bottom ("I won't open that kind of file from here")
  - `pointer(x: float, y: float)` — 0..1 in the widget; moves the ring, sets the hot tile
  - `pinch()` — tiles: on the hot tile → folder: `want_folder`; file: `want_preview(path, 0)`; preview: `want_open(path)`
  - `swipe(direction: str)` — tiles: left = next page, right = previous; preview: left/right = next/previous PDF page or text screen (`want_preview(path, page±1)` for PDF), down = back to tiles; tiles + down = `want_folder(parent)` handled by the window (emit `want_folder("..")`)
  - `pick(n: int)` — 1-based tile number on this page, same as pointing at it and pinching
  - `view() -> str` (`"tiles"` / `"preview"`), `hot() -> int` (−1 for none), `page() -> int`
  - `paintEvent`: dark veil over the whole widget (`C.BG` at alpha 0.74), then the beam, floor, scan lines, curved 3D tile wall (two rows of six, columns turned toward the centre by about 11° each, perspective projection drawn with `QTransform`/`QPolygonF`), gentle bob per tile out of step, hot tile lifted and in `C.PRI`; previews drawn tilted with caption. Animation on a `QTimer` (~30 fps) that stops when hidden and when `LOOK` reduces motion.
  - Video preview (plays muted in this first version, so it never talks over Pak Abu or into the mic): own `QMediaPlayer` + `QVideoSink`; each frame's `toImage()` drawn on the preview card; stopped on swipe down, close, or hide.
- [ ] **Step 1: Write the failing test** (offscreen, no painting checks beyond "paints without error"): build `FolderHolo`, resize 1100×560, `set_listing` with 27 fake entries (3 folders first) → `view()=="tiles"`, `page()==0`; `pointer` at the centre of tile 1's projected rect (expose `tile_rect(i) -> QRectF` for tests) → `hot()==0`; `pinch()` on a folder entry emits `want_folder(that path)`; on a file emits `want_preview(path, 0)`; `swipe("left")` → `page()==1`; `swipe("right")` → 0; `pick(3)` on a file → `want_preview`; `set_preview` → `view()=="preview"`; `pinch()` → `want_open(path)`; `swipe("down")` → `view()=="tiles"`; `swipe("down")` in tiles → `want_folder("..")`; `grab()` returns a non-null pixmap in both views; hiding the widget stops its timer.
- [ ] **Step 2: Run** — Expected: `ModuleNotFoundError: gui.folder_holo`.
- [ ] **Step 3: Implement** `gui/folder_holo.py`. Colours from `C`, fonts from `gui/style.py`. No file reads on the Qt thread except loading an image preview with `QImageReader` scaled to the card size.
- [ ] **Step 4: Run** — Expected: `ALL PASS`.

---

### Task 5: Window wiring, dimming and `JarvisUI` methods

**Files:**
- Modify: `gui/window.py`, `ui.py`
- Test: `tools/test_folder_holo_window.py`

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces:
  - `MainWindow._folder_sig = pyqtSignal(str, str)` (command, argument) connected to `_on_folder(cmd, arg)`; commands: `"open"` (path), `"next"`, `"previous"`, `"pick"` (n), `"back"`, `"open_app"`, `"close"`
  - `MainWindow._folder_data_sig = pyqtSignal(str, object)` — worker threads hand back `("listing", (path, entries, crumb))`, `("preview", (path, Preview))`, `("error", text)`
  - `JarvisUI.show_folder(path: str)`, `JarvisUI.folder_command(cmd: str, arg: str = "")`, `JarvisUI.hide_folder()` — emit only
  - `MainWindow.folder_open() -> bool` and `JarvisUI.folder_is_open() -> bool` (reads that flag; safe from any thread)
- Behaviour:
  - The `FolderHolo` is a child of `self._hud_cam_stack`, kept to its full rect by an event filter, raised on show. The CONFIRM banner (child of the central widget, raised by `_centre_overlay`) stays above it.
  - Open: list on a `threading.Thread` (`core.folder_view.list_folder`), result through `_folder_data_sig`; `PermissionError` → note "I can't read that folder"; show the widget; dim `self._content_panel` (and in the older layout `_left_panel`, `_right_panel`, `_header`, `_dock` when visible) with a `QGraphicsOpacityEffect` animated to 0.25 over ~400 ms; remember and restore any effect a panel already had.
  - Gestures off when a folder opens: the camera is not turned on; the note and log say "Hand gestures are off — voice works, or turn them on with the GESTURES button."
  - Gestures: if `self._gestures` exists → `set_pointer_mode(True)`; `_set_gestures(True)` while the hologram is open starts the worker in pointer mode; `on_pointer` from the worker goes through a new `_pointer_sig = pyqtSignal(object)` to the widget (`pointer` / `pinch` / `swipe`).
  - `_on_gesture("clear")` closes the hologram first when it is open.
  - `want_folder("..")` → `folder_view.parent()`; None → note "This is the top of your folders".
  - `want_open` → `folder_view.open_in_app` on a worker thread; its sentence → `set_note` and the activity log.
  - Close (peace, voice "close", or something else taking the centre: `_on_video_open`, `_on_image_open`, `start_camera_stream`, a code-job or review panel): hide the widget, stop its video, pointer mode off, undim to 1.0.
- [ ] **Step 1: Write the failing test** `tools/test_folder_holo_window.py` in the style of `tools/test_gesture_window.py` (offscreen, config writers patched, `FakeWorker` with `set_pointer_mode` recorder; `core.folder_view._roots_override = [tmp]`): build the window; `ui.show_folder(str(tmp))`; process events until the listing arrives (≤3 s) → hologram visible, content panel effect opacity ≤ 0.3 after the animation; `FakeWorker` got `set_pointer_mode(True)`; emit gesture `"clear"` → hologram hidden, opacity 1.0, `set_pointer_mode(False)`; open again then emit `_video_open_sig` → hologram hidden and undimmed; `show_folder("C:/Windows")` is never sent by the plugin, but the window also refuses it (stays closed, log says "only your own folders"); `_pointer_sig` with `("pinch",)` while a tile is hot emits a preview request; `folder_command("pick","2")` works without gestures; with gestures off, opening logs a line containing "GESTURES" and creates no worker.
- [ ] **Step 2: Run** — Expected: FAIL (`AttributeError: show_folder`).
- [ ] **Step 3: Implement** the signals, slots, dimming, pointer routing and close rules in `gui/window.py`, and the three thin methods in `ui.py`.
- [ ] **Step 4: Run** `tools/test_folder_holo_window.py`, `tools/test_gesture_window.py`, `tools/test_kl_window.py` — Expected: `ALL PASS` each.

---

### Task 6: Voice plugin (`plugins/folder_holo.py`)

**Files:**
- Create: `plugins/folder_holo.py`
- Test: `tools/test_folder_holo_plugin.py`

**Interfaces:**
- Consumes: `core.folder_view.resolve`, `allowed`; `JarvisUI.show_folder`, `folder_command`, `hide_folder`, `folder_is_open`.
- Produces: `PLUGIN = {"name": "folder_holo", "description": ..., "parameters": {"type": "OBJECT", "properties": {"action": {"type": "STRING", "enum": ["open", "next", "previous", "pick", "back", "open_app", "close"]}, "folder": {"type": "STRING"}, "number": {"type": "INTEGER"}}, "required": ["action"]}}` and `run(parameters, player=None, session_memory=None) -> str`.
- Description says: show one of the user's own folders as a hologram in Pak Abu's window; browse, preview, open only; never deletes or moves; "pick" previews tile N; works with hand gestures too.
- [ ] **Step 1: Write the failing test:** fake player recording calls; `run({"action":"open","folder":"downloads"})` (with `resolve` patched to a temp folder) → `show_folder(tmp)` called, reply mentions the folder; `open` of "C:\\Windows" → no call, reply contains "only" and "your own"; `open` with no folder → asks which; `pick` with number 3 when `folder_is_open()` is False → "Open a folder first"; when True → `folder_command("pick","3")`; `next`, `back`, `open_app`, `close` map to commands; `player=None` → a sentence, no exception; a player whose methods raise → a sentence, no exception; source has no `PyQt6` import and no delete/move calls.
- [ ] **Step 2: Run** — Expected: `ModuleNotFoundError: plugins.folder_holo`.
- [ ] **Step 3: Implement** `plugins/folder_holo.py`.
- [ ] **Step 4: Run** it and `tools/test_policy.py` — Expected: `ALL PASS` both (no CONFIRM gate is needed: nothing here sends, deletes or runs a program).

---

### Task 7: Live check and restart

- [ ] **Step 1:** Run every test touched: `test_folder_view`, `test_folder_preview`, `test_gestures`, `test_gesture_window`, `test_folder_holo_widget`, `test_folder_holo_window`, `test_folder_holo_plugin`, `test_kl_window`, `test_policy`, `test_app_prompt` — Expected: `ALL PASS` each.
- [ ] **Step 2:** Restart Pak Abu; in its window type "buka folder Downloads"; take a screenshot of the Pak Abu window; check tiles show and the rest is dimmed; type "pick 1" / "back" / "close". Do not open or change any of the user's files beyond previews; do not use the webcam unless the user has gestures on and is present.
- [ ] **Step 3:** Report results; commit only if the user asks.
