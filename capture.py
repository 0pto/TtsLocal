"""Grab the text to read: simulate Ctrl+C to copy the current selection,
falling back to whatever is already on the clipboard if nothing was selected."""

import time

import keyboard
import pyperclip

_MODIFIERS = ("ctrl", "alt", "shift", "windows")


def _clipboard_get():
    try:
        return pyperclip.paste() or ""
    except Exception:
        return ""


def _clipboard_set(text):
    try:
        pyperclip.copy(text)
    except Exception:
        pass


def _wait_for_modifier_release(timeout=1.0):
    """The read hotkey itself holds Alt down — wait so our Ctrl+C arrives clean."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        held = False
        for key in _MODIFIERS:
            try:
                if keyboard.is_pressed(key):
                    held = True
                    break
            except (ValueError, KeyError):
                pass
        if not held:
            return
        time.sleep(0.02)


def get_text_to_read(restore_clipboard=True, clipboard_only=False):
    """Returns (text, source) — source is "selection", "clipboard" or None."""
    previous = _clipboard_get()
    if clipboard_only:
        return previous, ("clipboard" if previous.strip() else None)

    _clipboard_set("")  # cleared so we can tell whether Ctrl+C copied anything
    _wait_for_modifier_release()
    time.sleep(0.05)
    keyboard.send("ctrl+c")

    copied = ""
    deadline = time.time() + 0.6  # slow apps get up to ~0.6 s to fill the clipboard
    while time.time() < deadline:
        time.sleep(0.05)
        copied = _clipboard_get()
        if copied.strip():
            break

    if copied.strip():
        if restore_clipboard and previous:
            _clipboard_set(previous)
        return copied, "selection"

    if previous:  # nothing was selected — put the old clipboard back and read that
        _clipboard_set(previous)
        return previous, "clipboard"
    return "", None
