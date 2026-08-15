"""Grab the text to read: simulate Ctrl+C to copy the current selection,
falling back to whatever is already on the clipboard if nothing was selected.

Two things here are deliberate and worth not "simplifying" away:

* We never clear the clipboard to detect a copy. The old version did, which
  meant a failed copy left you with an empty clipboard and nothing read. We
  watch GetClipboardSequenceNumber() instead — Windows bumps it on every
  clipboard change — so your clipboard is only ever restored, never destroyed.

* The read hotkey is itself pressed with Alt held down. If Alt (or Ctrl/Shift)
  is still down when we synthesise Ctrl+C, the app sees Ctrl+Alt+C instead:
  nothing gets copied and the keystroke collapses your selection. So we wait
  for the modifiers to come up and force them up if they don't.
"""

import ctypes
import logging
import time
from ctypes import wintypes

import pyperclip

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short

VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12  # Alt
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_C = 0x43
# 0xFF is a virtual key with no mapping. Tapping it while Alt (or Win) is held
# marks that modifier as "used", which is the trick AutoHotkey uses to stop
# Windows treating the release as a bare Alt tap. See _neutralise_menu_tap().
VK_NONE = 0xFF

_MODIFIER_VKS = (VK_CONTROL, VK_MENU, VK_SHIFT, VK_LWIN, VK_RWIN)

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002


# The INPUT union must be laid out in full, or its size won't match what
# SendInput expects and every call fails.
class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", wintypes.WPARAM)]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", wintypes.WPARAM)]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT


def _key_event(vk, keyup=False):
    # Real scan codes matter: some apps (Chromium/Electron especially) ignore
    # synthetic keys that arrive with a zero scan code.
    scan = user32.MapVirtualKeyW(vk, 0)
    return _INPUT(type=INPUT_KEYBOARD,
                  union=_INPUTUNION(ki=_KEYBDINPUT(
                      wVk=vk, wScan=scan,
                      dwFlags=KEYEVENTF_KEYUP if keyup else 0,
                      time=0, dwExtraInfo=0)))


def _send(events):
    array = (_INPUT * len(events))(*events)
    sent = user32.SendInput(len(events), array, ctypes.sizeof(_INPUT))
    if sent != len(events):
        log.warning("SendInput sent %d of %d events (error %d)",
                    sent, len(events), ctypes.get_last_error())
    return sent == len(events)


def _is_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def _neutralise_menu_tap():
    """Stop the read hotkey from opening the focused app's menu bar.

    The user holds Alt, presses 1 - and Windows swallows the '1' because it
    completes our registered hotkey. The app therefore sees Alt press, then Alt
    release, with nothing in between: a bare Alt tap, which activates the menu
    bar in VS Code, Explorer, browsers and most Win32 apps. That moves keyboard
    focus off the text, so the Ctrl+C we send next copies nothing (and the
    selection appears to vanish).

    Tapping an unmapped virtual key while Alt is still down marks it as used,
    so the release is ignored and focus stays where it was.
    """
    if any(_is_down(vk) for vk in (VK_MENU, VK_LWIN, VK_RWIN)):
        _send([_key_event(VK_NONE), _key_event(VK_NONE, keyup=True)])


def _release_modifiers(timeout=0.6):
    """Wait for the hotkey's own modifiers to be let go; force any that stick."""
    _neutralise_menu_tap()
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not any(_is_down(vk) for vk in _MODIFIER_VKS):
            return
        time.sleep(0.015)

    stuck = [vk for vk in _MODIFIER_VKS if _is_down(vk)]
    if stuck:
        # Still held (the user is leaning on Alt). Tell Windows they're up; a
        # later real key-up is harmless. Neutralise again first, because this
        # synthetic Alt release would otherwise trip the menu bar itself.
        _neutralise_menu_tap()
        log.info("Forcing release of held modifiers: %s", stuck)
        _send([_key_event(vk, keyup=True) for vk in stuck])
        time.sleep(0.03)


def _clipboard_get(attempts=6):
    """Another app can hold the clipboard open, so retry briefly."""
    for _ in range(attempts):
        try:
            return pyperclip.paste() or ""
        except Exception:
            time.sleep(0.03)
    log.warning("Could not read the clipboard")
    return ""


def _clipboard_set(text, attempts=6):
    for _ in range(attempts):
        try:
            pyperclip.copy(text)
            return True
        except Exception:
            time.sleep(0.03)
    log.warning("Could not write to the clipboard")
    return False


def _send_copy():
    # Paced rather than sent as one atomic batch: Chromium/Electron apps drop
    # key sequences that arrive with no time between press and release.
    ok = _send([_key_event(VK_CONTROL)])
    time.sleep(0.02)
    ok &= _send([_key_event(VK_C)])
    time.sleep(0.03)
    ok &= _send([_key_event(VK_C, keyup=True)])
    time.sleep(0.02)
    ok &= _send([_key_event(VK_CONTROL, keyup=True)])
    return ok


def _copy_selection(sequence_before, attempts=2, window=0.9):
    """Press Ctrl+C and wait for the clipboard to actually change.

    Retried once, because a slow app (browsers, Office, Electron) can miss or
    lag the first keystroke — and a missed copy used to silently degrade into
    "read the old clipboard instead", which is confusing as hell.
    """
    for attempt in range(1, attempts + 1):
        _send_copy()
        deadline = time.time() + window
        while time.time() < deadline:
            time.sleep(0.03)
            if user32.GetClipboardSequenceNumber() != sequence_before:
                text = _clipboard_get()
                if text.strip():
                    return text
        log.info("Copy attempt %d/%d produced nothing (foreground window: %s)",
                 attempt, attempts, _foreground_window_name())
    return ""


def _foreground_window_name():
    """Which window our Ctrl+C went to — the first thing to check when it fails."""
    try:
        hwnd = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return "%s (hwnd %d)" % (buf.value or "<no title>", hwnd)
    except Exception:
        return "<unknown>"


# The clipboard sequence number as it was when we last finished a read. If it
# hasn't moved since, the user has not copied anything new, so falling back to
# the clipboard would just replay something they've already heard.
_last_seen_sequence = None


def _remember_sequence():
    global _last_seen_sequence
    _last_seen_sequence = user32.GetClipboardSequenceNumber()


def get_text_to_read(restore_clipboard=True, clipboard_only=False,
                     clipboard_fallback=True):
    """Returns (text, source) — source is "selection", "clipboard" or None."""
    previous = _clipboard_get()

    if clipboard_only:  # tray -> "Read clipboard" is explicit, always obeyed
        _remember_sequence()
        return previous, ("clipboard" if previous.strip() else None)

    sequence_before = user32.GetClipboardSequenceNumber()
    _release_modifiers()
    copied = _copy_selection(sequence_before)

    if copied.strip():
        if restore_clipboard and previous and copied != previous:
            _clipboard_set(previous)
        _remember_sequence()
        log.info("Read %d characters from the selection", len(copied))
        return copied, "selection"

    # Nothing was copied. Either nothing is selected, or the app ignored our
    # Ctrl+C. Only read the clipboard if it holds something the user copied
    # since we last ran — otherwise we'd replay stale text and look broken.
    unchanged = (_last_seen_sequence is not None
                 and sequence_before == _last_seen_sequence)

    if previous.strip() and clipboard_fallback and not unchanged:
        _remember_sequence()
        log.info("Nothing was selected — reading %d characters of newly copied "
                 "clipboard text", len(previous))
        return previous, "clipboard"

    if previous.strip() and unchanged:
        log.info("Copy produced nothing and the clipboard is unchanged — "
                 "refusing to replay it")
    else:
        log.info("Nothing to read: no selection and an empty clipboard")
    return "", None
