# Folder hologram — design

Date: 2026-12-18 · Project: Pak Abu (D:\Jarvis\PakAbu, branch `pak-abu`)

## Intent

The user wants to browse a Windows folder hands-free, Iron Man style: say
"Pak Abu, buka folder Downloads", see the files as glowing hologram tiles in
Pak Abu's window, move through them with a hand in front of the webcam,
preview a file (picture, PDF page, video, text) in hologram style, and open it
in its normal Windows app when wanted. While a folder or file is showing, the
rest of Pak Abu dims so only the hologram is clear.

## Goals

- Show one folder at a time as hologram tiles in the centre of Pak Abu's window.
- Move, pick, preview and open with hand gestures; every gesture also has a
  voice equivalent.
- Hologram-style previews for images, PDF pages, videos and text; text and
  tables for Word, Excel and PowerPoint.
- Dim the rest of Pak Abu while the hologram is open; restore it on close.

## Non-goals

- No move, copy, rename or delete. Browse, preview and open only (user's choice).
- No folders outside the user's own (no C:\Windows, Program Files, other users, network).
- No see-through window to the desktop (option B, possible later).
- No overlay over the whole desktop (possible later).
- No true page rendering of Word/Excel/PowerPoint (needs a new package; only
  with the user's yes).

## Anti-goals (a failure even if it works)

- A stray hand movement opens or runs something.
- A gesture approves a CONFIRM.
- The hologram runs a program (.exe, script, shortcut) from a folder.
- Camera frames leave the PC, or the camera turns on without the user having
  turned hand gestures on.
- The rest of the window stays dim after the hologram closes, or breaks
  (video, 3D emblem, KL background, quiz, content panel).

## Constraints (from AGENTS.md and earlier rules)

- Plugins run on worker threads and never touch Qt. The window changes only
  through a `pyqtSignal` on `MainWindow` plus a thin `JarvisUI` method
  (pattern: `show_content` / `_content_sig` / `_show_content`).
- Colours from `C` in `gui/theme.py`; fonts from `gui/style.py`
  (`hud_font`, `mono_font`, `px_font`).
- Only libraries in `requirements.txt`. PDF pages render with pdfplumber's
  pypdfium2 (already installed; checked). Images with QPixmap/Pillow.
- Plugin `run()` returns a short string within seconds, never raises,
  treats `player` as possibly None.
- Tests are scripts in `tools/` that print ALL PASS, never touch the real
  webcam and never write the user's settings or memory.
- Gestures never approve CONFIRM (`core/confirm.py` takes only a press).

## Approaches considered

**Where it lives** — (1) in Pak Abu's window, centre stack; (2) a see-through
layer over the whole desktop; (3) a browser page with Three.js. The user picked
(1): it matches the window, leaves the mouse and other apps alone, and can grow
into (2) later. (2) blocks clicks to other apps; (3) needs gestures bridged into
a page and is a separate screen.

**How the rest fades** — (A) dim Pak Abu's own panels to about 25 %; (B) the
window goes see-through to the desktop except the hologram. The user picked
(A). (B) needs the whole window repainted translucent, risking the video
player, 3D emblem and KL background.

## Design

### What the user sees and does

| Do | Gesture (hologram open) | Voice |
|---|---|---|
| Open a folder | — | "buka folder Downloads" / "open my Documents" / a full path |
| Point at a tile | one finger up: a glowing ring follows the fingertip | — |
| Preview a file / enter a folder | pinch (thumb + index) on a tile | "buka fail ketiga" / "preview number 3" |
| Next / previous page of tiles, or PDF page | swipe left / right | "next" / "seterusnya" / "previous" |
| Back (preview → tiles, folder → parent) | swipe down | "back" / "balik" |
| Open in its Windows app | pinch again on the preview | "buka dalam app" |
| Close the hologram | peace sign (existing) | "tutup" / "close the folder" |

- Tiles: folders first, then files newest first; hidden and system files
  skipped; 12 per page in a curved arc; each tile shows an icon by type, the
  name (elided) and the date. A breadcrumb of the path and "page 2 of 5" sit
  above the arc.
- Previews (in the same centre area, hologram look: glow edge, scan lines,
  theme tint):
  - image: the picture, fitted;
  - PDF: the page as an image, "page 3 of 12", swipe to turn; rendered off the
    Qt thread, one page at a time, at most a few cached;
  - video: plays inside the hologram widget itself (Qt multimedia, the way
    the existing video page does), not by switching the centre stack, so the
    hologram stays open and dimmed around it; swipe down stops it and goes
    back to the tiles;
  - text / code / md / csv / json / log: the first part of the file in the mono
    font; swipe left / right moves a screenful, like PDF pages (voice: "next");
    swipe down is still "back";
  - docx / pptx / xlsx: their text or first table cells as text;
  - anything else: big icon, name, size, date, and "pinch again to open in its
    app".
- Opening in the app uses the Windows default (`os.startfile`), but only for
  an **allowlist** of document and media types: pictures, PDF, plain Word /
  Excel / PowerPoint (.docx .xlsx .pptx and old .doc .xls .ppt), text, csv,
  audio and video. Everything else (programs, scripts, shortcuts, .html,
  .url, macro files like .docm/.xlsm/.pptm, unknown types) gets "I won't open
  that kind of file from here" and can still be previewed as name/size/date.
  Folders are entered, never "opened in Explorer". (Builder's call, recorded:
  an allowlist cannot grow a hole the way a blocklist can.)
- A pinch on a tile only previews, which is harmless. Opening in the app
  needs a pinch on the preview itself, so one stray pinch never launches
  anything, and what it can launch is limited to the allowlist.

### Look (approved from the sample, 2026-12-18)

A clickable sample was approved: the hologram floats in 3D over Pak Abu's
current KL city scene. In the real build:

- Tiles stand on a curved wall that bends around the viewer (each column
  turned toward the centre, nearer at the middle), in two rows of six.
- Each tile bobs gently up and down, out of step with its neighbours, with a
  soft glow "shadow" on a hologram floor beneath.
- A light beam rises from a small glowing diamond at the bottom of the scene
  to the tiles; faint scan lines over the whole hologram.
- The pointed tile lifts toward the viewer and turns to the accent colour.
- The pointer moves the hologram's tilt slightly (parallax).
- Previews float tilted in the same space: a PDF page with the next pages
  faintly stacked behind it; a picture; captions under them.
- Colours come from the theme (`C`): the current teal and amber, following
  any re-theme. Motion stops when the user has animations reduced.
- Drawn with QPainter using a simple 3D projection (perspective per tile);
  no new library.

### Dimming

When the hologram page shows, the side columns, activity log, top bar and the
content panel fade (opacity effect, short animation) to about 25 %. The
hologram stays at full brightness. On close everything fades back to 100 %.
If Pak Abu needs the user (a CONFIRM banner, a quiz), those are never dimmed.

### Which folders

Only the user's own folders: the user's home folder (`Path.home()`) and
everything under it, plus the known folders from `core/user_dirs.py` wherever
Windows keeps them (OneDrive included). A path outside these is refused
("I can only show your own folders"). "Back" stops at the top of the
allowed folder it is in; it never climbs out. Paths are checked after
resolving `..` and links, so a junction or shortcut can't lead outside.
Network paths (\\server\share) are always refused. Listing still runs off
the plugin's `run()` thread so a slow folder never blocks the voice.
(User's choice, 2026-12-18.)

### When something else needs the centre

If something else takes the centre while the hologram is open (the live
camera, a video or picture for another request, a review or code-job panel),
the hologram closes and the panels undim, as if the user had closed it.
No "suspended" state to restore. The peace sign closes the hologram first
when it is open (before the content panel or video rules in `_on_gesture`).

### Gestures

`core/gestures.py` keeps the three held poses as they are. New, active only
while the folder hologram is open ("pointer mode", switched by the window):

- pointer: index fingertip position, mirrored so moving right moves right,
  smoothed so the ring does not shake; sent about 15 times a second;
- pinch: thumb tip and index tip close together, with hysteresis and once per
  pinch;
- swipe left / right / down: a quick hand movement across a good part of the
  frame, with a cooldown so one swipe is one step.

Outside pointer mode none of these fire. If hand gestures are off when a
folder opens, the camera is not turned on; Pak Abu says the hologram is
open and voice works, and that gestures can be turned on with the button.
The Worker still never touches Qt: it calls callbacks that the window turns
into signals.

### Pieces

- `plugins/folder_holo.py` (new): voice side. Actions: open (folder name like
  downloads/documents/desktop/pictures/videos/music via `core/user_dirs.py`,
  or a path), next, previous, pick (number), back, open_app, close. Reads
  folders with `os.scandir` only. Calls new `player` methods.
- `ui.py` (`JarvisUI`): thin thread-safe methods such as `show_folder(path)`,
  `folder_command(cmd, arg)`, `hide_folder()` that only emit signals.
- `gui/folder_holo.py` (new): the hologram widget (tiles, ring cursor,
  breadcrumb, previews), added as a new page of the centre stack in
  `gui/window.py`. Painted with QPainter in theme colours.
- `gui/window.py`: signals and slots, the dimming, pointer mode on/off, the
  peace sign closing the hologram.
- `core/gestures.py`: pointer, pinch and swipes in pointer mode.

### Tests

- `tools/test_folder_holo.py`: folder listing and order, hidden files skipped,
  paths outside the user's folders and network paths refused, back stops at the top,
  paging, folder names to paths, programs refused, plugin never raises and
  works with `player=None`, no write calls in the plugin.
- `tools/test_gestures.py` (extend): pinch, swipes and pointer from synthetic
  landmarks; nothing new fires outside pointer mode; held poses unchanged.
- An offscreen window test (like `tools/test_gesture_window.py`): opening dims
  the panels and closing restores them; peace closes the hologram.

## Left to the builder

Exact tile art and arc geometry, animation timings, smoothing and threshold
constants for pointer/pinch/swipe (tuned against the existing tests' style),
icon set (drawn, not new assets), how many PDF pages to cache, and the exact
text-preview length.
