# Pak Abu / Limah — a Malaysian personal assistant for your PC

Pak Abu (or Limah, if you prefer her) lives on your Windows PC. You talk to him
in English or Bahasa Melayu, by voice or by typing, and he answers out loud. He
opens your apps and folders, reads your email, checks prayer times and traffic,
looks things up and keeps working in the background while you do something else.

His window is a night view of Kuala Lumpur: the Twin Towers, moving traffic,
billboards, and glass panels in teal and gold.

> Based on **MARK LVIII by [FatihMakes](https://github.com/FatihMakes/Mark-LVIII)** —
> see [Credits](#credits). For personal, non-commercial use only
> ([CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)).

---

## Two assistants, one app

| | Voice | Manner |
|---|---|---|
| **Pak Abu** | deep, calm | a warm, polite Malaysian uncle: practical, brief, a light touch of humour |
| **Limah** | soft, gentle | a caring *kakak* looking out for the family: polite, practical, a little playful |

Pick one in **Setup**. The name, voice and manner always change together.

---

## What Pak Abu can do

### Talk with you
- Real-time voice conversation in any language; he answers in the language you spoke.
- Type instead of talking at any time, in the ask bar at the bottom of the window.
- An **EN / BM** switch for the window's own text.
- Hold **Ctrl+Space** to talk only while the keys are down, or let him listen all the time.
- He never answers his own voice coming back through your speakers.
- An optional wake word (**Setup → WAKE WORD**), so he sleeps until called.

### Malaysia
- **Prayer times** (waktu solat) from JAKIM, for your town or zone.
- **Public holidays** (cuti umum) for your state.
- **Traffic:** *"jalan jam tak ke KLCC?"* gives the drive time now, how much slower than usual, and when you'll arrive.
- **Pustaka:** a library of notes he looks things up in. It ships with notes on Malaysian history, states, food, places, sport and leaders. Add your own `.md` notes to `pustaka/` and he reads them too.
- Malaysian news sources and local time.

### Your PC
- **Open apps** by their real names, in any language; if one is already open it comes to the front.
- **Windows:** minimise, maximise, snap, move to another screen, or close one named app.
- **Settings:** volume, brightness, Wi-Fi, shortcuts, shut down and restart. Anything risky waits for you to press **CONFIRM** on screen.
- **Files:** find, read, summarise and answer questions about your files. **Undo** takes back files he moved, renamed or wrote.
- **Screen and webcam:** *"what's on my screen?"* — he looks only when you ask.
- **Browser:** open sites and work through pages by voice.
- **Clipboard:** copy some text and a small panel offers Translate, Summarise, Explain or Fix.
- **Video:** play YouTube, a video link or a file right inside his window.
- Watches your CPU, memory and temperature, and warns you when something runs hot.

### Folder hologram
Say *"buka folder Downloads"* or *"show my D drive"*. The folder opens as floating
3D tiles and the rest of the window dims.

- 12 files per page: say *next* / *previous*, scroll the mouse wheel, press the arrow keys, or swipe your hand.
- Say *pick 3* (or point and pinch) to preview a file: PDFs page by page, pictures, videos, text, Word, PowerPoint and Excel.
- *"Open it"* opens the file in its own app.
- *back* goes up a folder; *close*, **Esc** or a peace sign closes it.
- Your own folders only: home, Downloads, Documents and the rest, and other hard drives such as D:.
- It only browses, previews and opens. It never moves, copies, renames or deletes, never runs programs or scripts, and never shows files holding keys or passwords.

### Hand gestures (optional webcam)
- Open palm = stop talking, fist = mute, peace sign = clear the screen.
- In the folder hologram: point to aim, pinch to pick, swipe to turn the page.
- The camera stays off until you turn on **Setup → GESTURES**.

### Email (Gmail)
- *"Any new email?"*, *"Read the email from Ali"*, *"Summarise my inbox"*.
- He can reply or send, but only after you press **CONFIRM**. He never deletes anything, and reading doesn't mark mail as read.

### Messages and other AI apps
- **Send messages** through WhatsApp, Telegram and others, after you confirm.
- **Ask Claude or ChatGPT** for you, with your own subscription: *"ask Claude …"*, *"tanya ChatGPT …"*.
- **Type a prompt into the ChatGPT, Claude or Grok Bot desktop app.** ChatGPT and Grok Bot send only after CONFIRM; in Claude he types it and leaves you to send. He reads a Grok bot's reply back to you.
- **Agent skills:** search and add skill guides from Hermes, ClawHub (OpenClaw) or a GitHub repo you choose.

### Research and background work
- **Web search:** news, prices, comparisons, quick answers.
- **Deep research:** he plans the questions, reads the sources in full, checks every quote, and writes a report with its sources (`reports/`).
- **Background tasks:** long jobs run while you keep talking. They survive a restart, and you can stop or redirect them by voice.
- **Routines:** things he does unasked — once, daily, weekly or every few minutes — such as a morning briefing.
- **Quiet hours:** a time when he stays silent, except for anything you set for that exact time.
- **Reminders** that pop up in Windows and are said aloud.
- **Weather** for any place.

### Trading (read-only)
- **MT5 analyst:** trend, RSI, ATR, support and resistance for a pair, from your own MetaTrader 5. It only reads: it never places or closes a trade.
- Saved trading strategies, and market questions answered with live MT5 data.
- Read-only reports from your own trading bot: trades, profit and health.
- Analysis only, never financial advice.

### Memory
- Remembers your preferences, projects and people across days.
- The **MEMORY** page shows everything he has stored, and you can delete any of it.
- Recaps what you talked about last time.

### Phone remote
- Use Pak Abu from your phone's browser: talk, type and hear his answers.
- Pair it with an 8-character key. Works on your Wi-Fi, or anywhere through Tailscale (below).

### Tray icon
Closing the window keeps him in the system tray. Right-click the icon for
**Show**, **Mute / Unmute**, **Restart** and **Quit**.

### Choose the brain
Gemini Live by default. In **Setup → ENGINE & PROVIDERS** you can switch to another
provider (OpenAI, Groq, DeepSeek, Mistral, xAI, OpenRouter) or run fully offline with
Ollama or LM Studio, Whisper for hearing and Piper for speaking.

---

## Quick start

You need Windows 10 or 11, Python 3.11, 3.12 or 3.13, a microphone and speakers.

```bash
git clone https://github.com/grympha/Pak-Abu-Limah-Jarvis-.git
cd Pak-Abu-Limah-Jarvis-
python setup.py
python main.py
```

On first launch, paste a free Gemini API key from
[aistudio.google.com](https://aistudio.google.com/app/apikey). A fully local setup
needs no key.

To update later: `git pull`, then **Restart** from the tray icon.

---

## Optional setup

### Claude and ChatGPT
Pak Abu asks them through each company's official app, with **your own** subscription.
No API key, and Pak Abu never sees your password.

1. Open **Setup → AI ACCOUNTS**.
2. **INSTALL** — Claude installs Claude Code; ChatGPT installs the Codex CLI (needs [Node.js](https://nodejs.org)).
3. **SIGN IN** opens the app's own sign-in in your browser.
4. Press **CHECK AGAIN** until both say *signed in ✓*.

They answer questions only: they cannot run commands or change files.

### Gmail
1. Turn on **2-step verification** in your Google account.
2. Make an **app password** at https://myaccount.google.com/apppasswords.
3. In Pak Abu: **Setup → PLUGIN SETTINGS → Email (Gmail)**, then paste your Gmail address and the app password.

To disconnect, delete the app password in your Google account.

### Phone remote, from anywhere
**Setup → REMOTE CONTROL** gives a key for the phone page. On the same Wi-Fi, use
the address it shows. Away from home, install [Tailscale](https://tailscale.com)
on the PC and the phone, then run this on the PC:

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:8000
```

Open `https://<your-pc-name>.<your-tailnet>.ts.net:8443` on the phone. Only your own
devices can reach it. The PC must stay on with Pak Abu running.

### Your own plugins
Drop one `.py` file into `plugins/` and Pak Abu learns a new skill on the next start.
Start from `plugins/_template.py`, and read `AGENTS.md` first.

---

## Your data

Everything stays on your PC. There is no server, no telemetry and no account.

| What | Where |
|---|---|
| API keys and settings (**plain text — treat it like a password file**) | `config/api_keys.json` |
| What he remembers about you | `memory/long_term.json` |
| Background tasks and routines | `memory/tasks/`, `memory/routines.json` |
| Research reports | `reports/` |
| Restart log | `logs/restart.log` |

These are all in `.gitignore`, so they are never pushed. **`pustaka/` is pushed**,
so don't put private notes there.

With the Gemini engine, your voice goes to Google while a conversation is open. With
a local engine, nothing leaves your PC.

---

## Credits

Pak Abu / Limah is a modified copy of **MARK LVIII** by **FatihMakes**. The voice
engine, tools, memory, task engine, phone dashboard and much more come from that
project. All credit for the original assistant goes to FatihMakes.

- Original project: [github.com/FatihMakes/Mark-LVIII](https://github.com/FatihMakes/Mark-LVIII)
- YouTube: [@FatihMakes](https://www.youtube.com/@FatihMakes) · Instagram: [@fatihmakes](https://www.instagram.com/fatihmakes)

**Added or changed in this copy:**
- The Pak Abu and Limah personas, and the KL city window.
- The folder hologram, hand-pointer gestures and the tray Restart.
- The Malaysia, traffic and Pustaka plugins.
- Gmail, app prompts, agent skills, and the MT5 and trading-bot reports.

### Third-party models

| File | Source | Licence |
|---|---|---|
| `core/face_model.obj` | [MediaPipe](https://github.com/google-ai-edge/mediapipe) canonical face model | Apache 2.0 |
| `models/face/face_detection_yunet_2023mar.onnx` | [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo) — YuNet | MIT |
| `models/face/face_recognition_sface_2021dec_int8.onnx` | [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo) — SFace | Apache 2.0 |
| `models/hands/*.onnx` | [OpenCV Model Zoo](https://github.com/opencv/opencv_zoo) — palm detection and hand pose | Apache 2.0 |

---

## Licence

Personal and non-commercial use only, under
**[Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)**,
the same licence as the original.
