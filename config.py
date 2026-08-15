"""Settings: defaults, plus load/save to %APPDATA%\\ReadAloud\\config.json."""

import copy
import json
import os

APP_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "ReadAloud")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")

DEFAULTS = {
    "rate": 0,                    # SAPI speed, -10 (slowest) .. 10 (fastest)
    "volume": 100,                # 0 .. 100
    "pitch": 0,                   # -10 .. 10; voices that don't support it just ignore it
    "voice": "",                  # default voice name; "" = the Windows default voice
    "auto_detect_language": True,
    "language_voices": {},        # per-language overrides, e.g. {"de": "Microsoft Hedda Desktop"}
    "speak_urls": False,          # False = say `url_replacement` instead of reading links
    "url_replacement": "https link",
    "restore_clipboard": True,    # put your old clipboard back after grabbing the selection
    "clipboard_fallback": True,   # read the clipboard when nothing is selected (never
                                  # replays clipboard text you've already been read)
    "suppress_hotkeys": True,     # stop hotkey presses from also reaching the focused app
    "hotkeys": {
        "read": "alt+1",
        "pause_resume": "alt+2",
        "stop": "alt+q",
        "prev_sentence": "ctrl+alt+left",
        "next_sentence": "ctrl+alt+right",
        "slower": "ctrl+alt+down",
        "faster": "ctrl+alt+up",
        "volume_down": "ctrl+alt+shift+down",
        "volume_up": "ctrl+alt+shift+up",
        "quit_app": "",
    },
}

VOLUME_STEP = 10  # how much the louder/quieter hotkeys move volume (0..100 scale)

HOTKEY_LABELS = [
    ("read", "Read selection"),
    ("pause_resume", "Pause / resume"),
    ("stop", "Stop reading"),
    ("prev_sentence", "Previous sentence"),
    ("next_sentence", "Next sentence"),
    ("slower", "Slower"),
    ("faster", "Faster"),
    ("volume_down", "Quieter"),
    ("volume_up", "Louder"),
    ("quit_app", "Quit Read Aloud"),
]


def load():
    """Read the config file, filling in defaults for anything missing."""
    cfg = copy.deepcopy(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return cfg
    if not isinstance(saved, dict):
        return cfg
    for key, value in saved.items():
        if key == "hotkeys" and isinstance(value, dict):
            cfg["hotkeys"].update(value)
        else:
            cfg[key] = value
    return cfg


def save(cfg):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp, CONFIG_PATH)
    except OSError:
        pass
