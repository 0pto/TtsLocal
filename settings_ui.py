"""The Settings window (tray icon -> Settings…). Plain Tkinter, no extra deps."""

import tkinter as tk
from tkinter import messagebox, ttk

import config as configmod
import hotkeys as hotkeysmod

SAMPLE_TEXT = "This is a preview of your Read Aloud voice settings."
AUTO = "(automatic)"
SYSTEM_DEFAULT = "(system default)"


class SettingsWindow(tk.Toplevel):
    def __init__(self, master, cfg, voices, reader, on_saved):
        super().__init__(master)
        self.title("Read Aloud — Settings")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.cfg = cfg
        self.voices = voices
        self.reader = reader
        self.on_saved = on_saved

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)
        speech = ttk.Frame(notebook, padding=10)
        keys = ttk.Frame(notebook, padding=10)
        notebook.add(speech, text="Speech")
        notebook.add(keys, text="Hotkeys")
        self._build_speech_tab(speech)
        self._build_hotkey_tab(keys)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(buttons, text="Preview voice", command=self._preview).pack(side="left")
        self.status_var = tk.StringVar(value="")
        ttk.Label(buttons, textvariable=self.status_var,
                  foreground="#2e7d32").pack(side="left", padx=10)
        ttk.Button(buttons, text="Close", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Save", command=self._save).pack(side="right", padx=(0, 6))

    # ---- Speech tab ----
    def _build_speech_tab(self, parent):
        parent.columnconfigure(1, weight=1)
        names = [SYSTEM_DEFAULT] + [v["name"] for v in self.voices]

        ttk.Label(parent, text="Default voice:").grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.voice_var = tk.StringVar(value=self.cfg.get("voice") or SYSTEM_DEFAULT)
        ttk.Combobox(parent, textvariable=self.voice_var, values=names,
                     state="readonly", width=44).grid(row=0, column=1, sticky="we", pady=2)

        self.rate_var = tk.IntVar(value=int(self.cfg.get("rate", 0)))
        self.volume_var = tk.IntVar(value=int(self.cfg.get("volume", 100)))
        self.pitch_var = tk.IntVar(value=int(self.cfg.get("pitch", 0)))
        self._slider(parent, 1, "Speed:", self.rate_var, -10, 10)
        self._slider(parent, 2, "Volume:", self.volume_var, 0, 100)
        self._slider(parent, 3, "Pitch (if the voice supports it):", self.pitch_var, -10, 10)

        self.auto_var = tk.BooleanVar(value=bool(self.cfg.get("auto_detect_language", True)))
        ttk.Checkbutton(parent, text="Auto-detect language and switch to a matching voice",
                        variable=self.auto_var).grid(row=4, column=0, columnspan=2,
                                                     sticky="w", pady=(10, 2))

        self.speak_urls_var = tk.BooleanVar(value=bool(self.cfg.get("speak_urls", False)))
        ttk.Checkbutton(parent,
                        text='Read web addresses in full (off: just says "%s")'
                             % (self.cfg.get("url_replacement") or "https link"),
                        variable=self.speak_urls_var).grid(row=5, column=0, columnspan=2,
                                                           sticky="w", pady=(0, 2))

        # one preferred-voice picker per language you have voices installed for
        self.lang_vars = {}
        langs = sorted({t.split("-")[0].lower() for v in self.voices for t in v["langs"] if t})
        if langs:
            box = ttk.LabelFrame(parent, text="Preferred voice per language", padding=8)
            box.grid(row=6, column=0, columnspan=2, sticky="we", pady=(8, 0))
            box.columnconfigure(1, weight=1)
            for i, lang in enumerate(langs):
                ttk.Label(box, text=lang).grid(row=i, column=0, sticky="w", padx=(0, 8))
                var = tk.StringVar(value=self.cfg.get("language_voices", {}).get(lang, AUTO))
                choices = [AUTO] + [v["name"] for v in self.voices
                                    if any(t.split("-")[0].lower() == lang for t in v["langs"])]
                ttk.Combobox(box, textvariable=var, values=choices, state="readonly",
                             width=42).grid(row=i, column=1, sticky="we", pady=1)
                self.lang_vars[lang] = var

    def _slider(self, parent, row, label, var, lo, hi):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 8))
        tk.Scale(parent, from_=lo, to=hi, orient="horizontal", variable=var,
                 length=280).grid(row=row, column=1, sticky="we", pady=2)

    # ---- Hotkeys tab ----
    def _build_hotkey_tab(self, parent):
        ttk.Label(parent, foreground="#555577",
                  text=("Type combinations like  alt+1,  ctrl+alt+p,  ctrl+shift+f9.\n"
                        "Leave a box empty to disable that hotkey.")
                  ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))
        self.hotkey_vars = {}
        current = self.cfg.get("hotkeys", {})
        for i, (action, label) in enumerate(configmod.HOTKEY_LABELS, start=1):
            ttk.Label(parent, text=label + ":").grid(row=i, column=0, sticky="w",
                                                     pady=2, padx=(0, 12))
            var = tk.StringVar(value=current.get(action, ""))
            ttk.Entry(parent, textvariable=var, width=26).grid(row=i, column=1, sticky="w")
            self.hotkey_vars[action] = var

    # ---- buttons ----
    def _preview(self):
        voice = self.voice_var.get()
        self.reader.preview(SAMPLE_TEXT, {
            "voice": "" if voice == SYSTEM_DEFAULT else voice,
            "rate": self.rate_var.get(),
            "volume": self.volume_var.get(),
            "pitch": self.pitch_var.get(),
        })

    def _save(self):
        labels = dict(configmod.HOTKEY_LABELS)
        seen = {}
        for action, var in self.hotkey_vars.items():
            combo = var.get().strip().lower()
            if not combo:
                continue
            error = hotkeysmod.validate(combo)
            if error:
                messagebox.showerror(
                    "Invalid hotkey",
                    'The hotkey for "%s" is not valid:\n%s' % (labels[action], error),
                    parent=self)
                return
            if combo in seen:
                messagebox.showerror(
                    "Duplicate hotkey",
                    '"%s" is used by both "%s" and "%s".' % (combo, labels[seen[combo]],
                                                             labels[action]),
                    parent=self)
                return
            seen[combo] = action

        voice = self.voice_var.get()
        self.cfg["voice"] = "" if voice == SYSTEM_DEFAULT else voice
        self.cfg["rate"] = self.rate_var.get()
        self.cfg["volume"] = self.volume_var.get()
        self.cfg["pitch"] = self.pitch_var.get()
        self.cfg["auto_detect_language"] = self.auto_var.get()
        self.cfg["speak_urls"] = self.speak_urls_var.get()
        self.cfg["language_voices"] = {lang: var.get() for lang, var in self.lang_vars.items()
                                       if var.get() != AUTO}
        self.cfg["hotkeys"] = {action: var.get().strip().lower()
                               for action, var in self.hotkey_vars.items()}
        configmod.save(self.cfg)
        self.on_saved()
        # Stay open so you can keep tweaking; just confirm the save.
        self.status_var.set("Saved ✓")
        self.after(2500, lambda: self.status_var.set(""))
