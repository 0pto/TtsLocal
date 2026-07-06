"""Read Aloud — a system-wide, fully offline "read my selection aloud" tool
for Windows.

Press the read hotkey (default Alt+1) in ANY app: the current selection is
copied via a simulated Ctrl+C and spoken with a Windows voice. If nothing is
selected, the current clipboard is read instead.

Run without a console window:  pythonw main.py
"""

import ctypes
import queue
import sys
import threading
import tkinter as tk
import winsound
from tkinter import messagebox

import pystray
import pythoncom
from PIL import Image, ImageDraw

import capture
import config as configmod
import hotkeys as hotkeysmod
import tts_engine
from reader import Reader
from settings_ui import SettingsWindow

MUTEX_NAME = "ReadAloudTTS_SingleInstance"


def ensure_single_instance():
    """Refuse to start twice — two instances would fight over the hotkeys."""
    import win32api
    import win32event
    import winerror
    handle = win32event.CreateMutex(None, False, MUTEX_NAME)
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        ctypes.windll.user32.MessageBoxW(
            0, "Read Aloud is already running — look for its icon in the system tray.",
            "Read Aloud", 0x40)
        sys.exit(0)
    return handle


def tray_image():
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((2, 2, 62, 62), fill=(28, 110, 216, 255))
    draw.polygon([(24, 19), (24, 45), (46, 32)], fill=(255, 255, 255, 255))
    return img


class App:
    def __init__(self):
        pythoncom.CoInitialize()  # the settings window lists voices on this thread
        self.cfg = configmod.load()
        self.root = tk.Tk()
        self.root.withdraw()  # no main window — we live in the tray
        self.ui_calls = queue.Queue()  # runs callables on the Tk thread (Tk isn't thread-safe)
        self.settings_window = None
        self.reader = Reader(self.cfg, on_state=self._on_reader_state, on_notify=self.notify)
        self.hotkeys = hotkeysmod.HotkeyManager()
        self.icon = pystray.Icon("ReadAloud", tray_image(), "Read Aloud", menu=self._menu())
        errors = self._register_hotkeys()
        self.icon.run_detached()
        if errors:
            self.notify("Some hotkeys could not be registered: "
                        + ", ".join(combo for _, combo, _ in errors))
        self.root.after(100, self._pump)

    # ---- tray menu ----
    def _menu(self):
        return pystray.Menu(
            pystray.MenuItem("Read clipboard", self._menu_read, default=True),
            pystray.MenuItem(lambda item: "Resume" if self.reader.state == Reader.PAUSED
                             else "Pause", self._menu_pause),
            pystray.MenuItem("Stop", self._menu_stop),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Settings…", self._menu_settings),
            pystray.MenuItem("Quit", self._menu_quit),
        )

    def _menu_read(self, icon, item):
        # Clicking the tray steals focus, so a simulated Ctrl+C would hit the
        # wrong window — the menu entry reads the clipboard as-is instead.
        threading.Thread(target=self._read_action, kwargs={"clipboard_only": True},
                         daemon=True).start()

    def _menu_pause(self, icon, item):
        self.reader.toggle_pause()

    def _menu_stop(self, icon, item):
        self.reader.stop()

    def _menu_settings(self, icon, item):
        self.ui_calls.put(self._open_settings)

    def _menu_quit(self, icon, item):
        self.request_quit()

    # ---- the read action ----
    def _read_action(self, clipboard_only=False):
        try:
            text, source = capture.get_text_to_read(
                restore_clipboard=self.cfg.get("restore_clipboard", True),
                clipboard_only=clipboard_only)
        except Exception as e:
            self.notify("Could not grab the selection: %s" % e)
            return
        if not text.strip():
            winsound.MessageBeep()
            self.notify("Nothing to read — select some text first, or copy something.")
            return
        self.reader.read_text(text)

    # ---- hotkeys ----
    def _register_hotkeys(self):
        callbacks = {
            # the clipboard grab takes ~0.5 s, too slow for the keyboard hook
            # thread — hand it off to a worker thread
            "read": lambda: threading.Thread(target=self._read_action, daemon=True).start(),
            "pause_resume": self.reader.toggle_pause,
            "stop": self.reader.stop,
            "prev_sentence": self.reader.prev_sentence,
            "next_sentence": self.reader.next_sentence,
            "slower": lambda: self.reader.change_rate(-1),
            "faster": lambda: self.reader.change_rate(+1),
            "volume_down": lambda: self.reader.change_volume(-configmod.VOLUME_STEP),
            "volume_up": lambda: self.reader.change_volume(+configmod.VOLUME_STEP),
            "quit_app": self.request_quit,
        }
        return self.hotkeys.register(self.cfg.get("hotkeys", {}), callbacks,
                                     suppress=self.cfg.get("suppress_hotkeys", True))

    # ---- Tk thread plumbing ----
    def _pump(self):
        try:
            while True:
                fn = self.ui_calls.get_nowait()
                fn()
        except queue.Empty:
            pass
        self.root.after(100, self._pump)

    def _open_settings(self):
        if self.settings_window is not None and self.settings_window.winfo_exists():
            self.settings_window.lift()
            self.settings_window.focus_force()
            return
        try:
            voices = tts_engine.list_voices()
        except Exception:
            voices = list(self.reader.voices)
        self.settings_window = SettingsWindow(self.root, self.cfg, voices, self.reader,
                                              on_saved=self._settings_saved)

    def _settings_saved(self):
        self.reader.apply_settings()
        errors = self._register_hotkeys()
        if errors:
            messagebox.showerror(
                "Hotkey problem",
                "These hotkeys could not be registered:\n"
                + "\n".join("%s (%s): %s" % (a, c, e) for a, c, e in errors),
                parent=self.root)

    # ---- feedback from the reader thread ----
    def _on_reader_state(self, state):
        try:
            self.icon.title = "Read Aloud — " + state
            self.icon.update_menu()  # flips the Pause/Resume label
        except Exception:
            pass

    def notify(self, message):
        try:
            self.icon.notify(message, "Read Aloud")
        except Exception:
            pass

    # ---- shutdown ----
    def request_quit(self):
        """Safe to call from any thread."""
        self.ui_calls.put(self._do_quit)

    def _do_quit(self):
        self.hotkeys.unregister_all()
        self.reader.shutdown()
        try:
            self.icon.stop()
        except Exception:
            pass
        self.root.destroy()


def main():
    mutex = ensure_single_instance()  # noqa: F841 — must stay alive for the whole run
    app = App()
    if "--smoke-test" in sys.argv:
        app.root.after(2500, app.request_quit)
    app.root.mainloop()
    if "--smoke-test" in sys.argv:
        print("SMOKE_OK")


if __name__ == "__main__":
    main()
