# 🔊 Read Aloud — system-wide offline text-to-speech for Windows

Select text in **any** app — browser, Word, PDF reader, Electron app, a web app,
anything — press **Alt + 1**, and it's read aloud. Runs quietly in your system
tray. **100% local and offline:** no cloud, no account, no internet, no telemetry.

![Platform](https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-0078D6)
![Python](https://img.shields.io/badge/python-3.9%2B-3776AB)
![License](https://img.shields.io/badge/license-MIT-green)
![Offline](https://img.shields.io/badge/100%25-offline-success)

**How it works:** the read hotkey simulates `Ctrl+C` to copy your current
selection, speaks the copied text with a built-in Windows voice, then quietly
restores whatever was on your clipboard before. If nothing is selected, it reads
whatever you most recently copied — but never the same clipboard text twice, so
it can't surprise you by replaying something old. Because it relies only on
"select + copy", it works in effectively **every** application — no per-app
integration needed.

---

## ✨ Features

- **Works everywhere** — any app you can select-and-copy from
- **Fully offline** — uses the Windows SAPI5 voices already on your PC
- **Global hotkeys** — play, pause/resume, stop, skip sentence, speed, volume
- **Stays out of your way** — hotkeys use the native Windows `RegisterHotKey`
  API, so unlike hook-based tools it adds **no input lag to any other key**
  (safe to leave running while gaming)
- **Skips web addresses** — says "https link" instead of spelling out
  `h-t-t-p-s-colon-slash-slash…` (emails are left alone; switch it off in Settings)
- **Multi-language** — auto-detects the language and picks a matching voice
- **Adjustable** voice, speed, volume, and pitch
- **Settings window** with a live "Preview voice" button
- **Self-healing** — a watchdog restarts the speech engine or re-registers
  hotkeys if either ever fails, and everything is written to a log file
- **Remembers** everything between runs
- **Lightweight** — sits in the tray, no window in your way

---

## ⬇️ Download & run

### Option A — the ready-made app (easiest, no Python needed)

1. Go to the **[Releases page](https://github.com/0pto/TtsLocal/releases/latest)**
   and download **`ReadAloud.exe`**.
2. Double-click it. A blue play-button icon appears in your system tray.
3. Select any text, press **Alt + 1**. Done.

> **Windows SmartScreen warning?** Because the app isn't code-signed (signing
> costs money), Windows may show *"Windows protected your PC"*. Click
> **More info → Run anyway**. The full source is in this repo if you'd rather
> build it yourself (below). Some antivirus tools also flag *any* program that
> listens for global hotkeys — that's a false positive; add an exclusion if needed.

To start it automatically at login, see [Auto-start with Windows](#-auto-start-with-windows-no-terminal-ever).

### Option B — run from source

Requires **Python 3.9+** on Windows.

```
git clone https://github.com/0pto/TtsLocal.git
cd TtsLocal
pip install --user -r requirements.txt
pythonw main.py
```

(`pythonw` = no console window. Use `python main.py` if you want to see logs
while testing.)

---

## ⌨️ Default hotkeys (all changeable in Settings)

| Key | Action |
|---|---|
| **Alt + 1** | Read selection (falls back to clipboard) |
| **Alt + 2** | Pause / resume |
| **Alt + Q** | Stop reading |
| **Ctrl + Alt + ← / →** | Previous / next sentence |
| **Ctrl + Alt + ↓ / ↑** | Slower / faster (persists) |
| **Ctrl + Alt + Shift + ↓ / ↑** | Quieter / louder (persists) |
| *(unbound)* | Quit the app — set a key for it in Settings if you want one |

Hotkeys need at least one modifier (`ctrl`, `alt`, `shift` or `win`) — a bare
key would be swallowed system-wide. Function keys are the exception.

Tray icon: **double-click** reads the clipboard; **right-click** gives
Pause / Stop / Settings / **Restart Read Aloud** / **Open log file** / Quit.

---

## ⚙️ Settings

Right-click the tray icon → **Settings…**

- **Speech tab:** default voice, speed, volume, pitch (voices that don't support
  pitch simply ignore it), language auto-detection on/off, and a preferred voice
  per language. **Save** applies your changes and keeps the window open so you
  can keep tweaking; **Close** dismisses it.
- **Hotkeys tab:** type combos like `alt+1`, `ctrl+alt+p`, `ctrl+shift+f9`.
  Leave a box empty to disable that action. Conflicts and invalid combos are
  rejected with a message.

Everything is saved to `%APPDATA%\ReadAloud\config.json`.

## 🩺 If something goes wrong

- **Tray → Restart Read Aloud** restarts the app in place, no terminal needed.
- **Tray → Open log file** opens `%APPDATA%\ReadAloud\readaloud.log`, which
  records startup, every hotkey registration, each read, and any crash with a
  full traceback. Attach it to a bug report.
- A built-in watchdog checks every 5 seconds that the speech thread and the
  hotkey listener are alive, and restarts whichever isn't.

---

## 🌍 Adding more languages

The app auto-detects the language of each text and switches to a matching voice
automatically — Russian, Bulgarian, German, Greek, whatever you have installed.
Windows ships voices for most European languages but **installs none of them by
default**, which is why a fresh PC only offers English.

### The easy way (recommended)

Right-click **`tools\install_voices.ps1`** → **Run with PowerShell** (approve the
administrator prompt). It downloads the voices *and* applies the registry fix
below in one go:

```powershell
.\install_voices.ps1                        # a broad European set
.\install_voices.ps1 -List                  # see everything Windows offers
.\install_voices.ps1 -Languages ru-RU,bg-BG # just these two
.\install_voices.ps1 -All                   # every language Microsoft has
```

Then **tray → Restart Read Aloud** and the new voices appear in Settings.

### The manual way

1. **Windows Settings → Time & Language → Speech → Manage voices → Add voices.**
2. Pick your languages and let them download.
3. **Important Windows quirk:** these install as "OneCore" voices, which classic
   desktop apps often can't see. If a newly added voice doesn't show up in Read
   Aloud, run `tools\enable_onecore_voices.ps1` **as administrator**. It copies
   the voice registrations to where desktop apps look — it only adds registry
   keys and is reversible. Then restart Read Aloud.

> **Serbian** (and other languages Microsoft doesn't ship) have no SAPI voice at
> all. Adding them — and much more natural-sounding voices generally — is planned
> via the [Piper](https://github.com/rhasspy/piper) neural TTS engine; the code
> is structured so a second engine can slot in later.

---

## 🛠️ Build your own .exe

```
pip install --user pyinstaller
python -m PyInstaller --noconsole --onefile --name ReadAloud --collect-data langdetect --hidden-import win32timezone main.py
```

The result is `dist\ReadAloud.exe`. The `--collect-data langdetect` flag bundles
the language-detection data — don't drop it.

---

## 🚀 Auto-start with Windows (no terminal, ever)

1. Press **Win + R**, type `shell:startup`, press Enter — a folder opens.
2. Right-click inside it → **New → Shortcut** → browse to `ReadAloud.exe`
   (or `dist\ReadAloud.exe` if you built from source).
3. Done. It starts in the tray at every login.

*(Running from source instead? Point the shortcut at your `pythonw.exe` with the
full path to `main.py` as its argument.)*

---

## 🧯 Troubleshooting

- **Hotkeys do nothing in one specific window** — if that window runs as
  administrator (an elevated terminal, some installers), a normal-user Read Aloud
  can't see keystrokes there. Everything else keeps working. If you need this,
  run Read Aloud elevated via Task Scheduler ("run with highest privileges").
- **Don't use the read hotkey inside a terminal** — `Ctrl+C` means "kill the
  program" there. Copy the text with the terminal's own copy, then press the
  hotkey anywhere else and the clipboard fallback reads it.
- **A hotkey doesn't register at startup** — another app already owns that
  combo (Windows allows only one owner). You'll get a tray notification saying
  which; pick a different one in Settings.
- **It stopped responding to hotkeys** — this should no longer happen since
  v1.1 (see below), but Tray → Restart Read Aloud fixes it instantly, and the
  log will say why.
- **Wrong voice for a text** — language detection needs a sentence or two to be
  reliable; very short snippets can misdetect. Set a per-language preferred voice
  in Settings, or turn auto-detection off to always use your default voice.
- **Pitch slider does nothing** — that voice ignores SAPI's pitch tag; speed and
  volume still work.
- **Nothing was read + a beep** — nothing was selected and there's nothing
  *new* on the clipboard. The app deliberately won't re-read clipboard text
  it has already read to you (see below). Some apps (DRM-protected PDF
  viewers, password fields) also block copying entirely.
- **"Nothing new to read" even though text IS selected** — fixed in v1.4. An
  Alt-based hotkey used to leave the focused app seeing a bare "Alt tap", which
  activates its menu bar and moves keyboard focus off your text, so the Ctrl+C
  copied nothing. The app now marks the Alt press as used so the menu never
  opens. If it still happens, check the log: it records which window the copy
  went to.
- **It read my old text instead of what I selected** — fixed in v1.3. A copy
  that failed used to fall back to the clipboard silently, so you'd hear
  whatever you copied earlier. Now the fallback only fires for clipboard text
  you copied *since the last read*, so stale text is never replayed; you get a
  beep instead. The Ctrl+C is also retried, so failures are much rarer.

---

## 📁 Project layout

| File | What it does |
|---|---|
| `main.py` | Entry point — tray icon, watchdog, restart, wires everything together |
| `tts_engine.py` | Talks to Windows SAPI5: speak, pause, rate / volume / pitch, voices |
| `reader.py` | Playback controller — sentence queue, skip, pause state |
| `capture.py` | Simulates `Ctrl+C` via `SendInput`, grabs and restores the clipboard |
| `hotkeys.py` | Global hotkeys via the Win32 `RegisterHotKey` API |
| `lang.py` | Detects text language, matches it to an installed voice |
| `settings_ui.py` | The settings window (Tkinter) |
| `config.py` | Loads / saves `%APPDATA%\ReadAloud\config.json` |
| `applog.py` | Rotating log file + crash logging |
| `tools/install_voices.ps1` | Downloads Microsoft voices for extra languages |
| `tools/enable_onecore_voices.ps1` | Unlocks newly installed Windows voices for desktop apps |

## 🧠 Design note: why not a keyboard hook?

Most Windows hotkey tools (and this app, before v1.1) use a **low-level keyboard
hook** — typically via Python's `keyboard` library. That approach has two
serious problems this project hit in practice:

1. **It slows down your other keys.** To decide whether a keystroke begins one
   of its combos, the hook withholds the key and replays it a moment later.
   With combos starting on Ctrl, holding Ctrl to crouch in a game was delayed
   by roughly a second.
2. **Windows silently kills it.** If a hook callback ever overruns
   `LowLevelHooksTimeout` (~300 ms) — easy on a throttling laptop — Windows
   removes the hook without telling the app, and hotkeys stop working until a
   restart.

v1.1 uses the OS's own `RegisterHotKey` API instead. Windows does the matching
itself, so there's no hook, no per-keystroke code, nothing to time out, and
**zero** effect on keys that aren't ours. The `keyboard` dependency is gone
entirely (which also removes a common antivirus false-positive trigger).

---

## 🤝 Contributing & license

Contributions welcome — open an issue or a pull request. Ideas that would help
most: the Piper neural-voice engine (for Serbian and higher quality), and code
signing for the released `.exe`.

Released under the **[MIT License](LICENSE)** — free to use, modify, and
redistribute. Built with Python, Windows SAPI5, `pystray`, `keyboard`,
`pyperclip`, `Pillow`, and `langdetect`.
