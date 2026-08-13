"""Global hotkeys via the Win32 RegisterHotKey API.

This deliberately does NOT use the `keyboard` library any more. That library
installs a low-level keyboard hook which inspects every keystroke on the system
in Python and, in suppress mode, *withholds* keys that might be the start of one
of our combos until it can decide — which added roughly a second of lag to
unrelated keys (very noticeable holding Ctrl to crouch in a game). The same hook
is also why hotkeys used to quietly stop working after a while: Windows silently
removes a low-level hook whose callback ever overruns LowLevelHooksTimeout
(~300 ms), and nothing tells the app it happened.

RegisterHotKey hands the matching to the OS instead: no hook, no per-keystroke
Python, nothing for Windows to time out, and zero effect on any other key. Our
own combos are still consumed, so they don't leak into the focused app.

Trade-offs: a hotkey needs at least one modifier (bare function keys excepted),
and if another program already owns a combo, registration fails loudly — which
is reported back to the settings window instead of failing silently.
"""

import ctypes
import logging
import queue
import threading
from ctypes import wintypes

log = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                               wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                      wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.VkKeyScanW.argtypes = [ctypes.c_wchar]
user32.VkKeyScanW.restype = ctypes.c_short

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000  # holding the combo fires once, not hundreds of times

WM_QUIT = 0x0012
WM_HOTKEY = 0x0312

ERROR_HOTKEY_ALREADY_REGISTERED = 1409

_MODIFIER_FLAGS = {
    "ctrl": MOD_CONTROL, "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN, "windows": MOD_WIN, "super": MOD_WIN, "cmd": MOD_WIN,
}

_NAMED_KEYS = {
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "space": 0x20, "spacebar": 0x20,
    "enter": 0x0D, "return": 0x0D,
    "esc": 0x1B, "escape": 0x1B,
    "tab": 0x09, "backspace": 0x08,
    "delete": 0x2E, "del": 0x2E,
    "insert": 0x2D, "ins": 0x2D,
    "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pgup": 0x21, "page up": 0x21,
    "pagedown": 0x22, "pgdn": 0x22, "page down": 0x22,
    "printscreen": 0x2C, "print screen": 0x2C,
    "pause": 0x13, "capslock": 0x14, "numlock": 0x90, "scrolllock": 0x91,
}
for _n in range(1, 25):
    _NAMED_KEYS["f%d" % _n] = 0x6F + _n  # VK_F1 == 0x70


def parse(combo):
    """'ctrl+alt+shift+up' -> (modifier flags, virtual key code). Raises ValueError."""
    parts = [p.strip().lower() for p in str(combo).split("+")]
    parts = [p for p in parts if p]
    if not parts:
        raise ValueError("empty hotkey")

    mods = 0
    key = None
    for part in parts:
        if part in _MODIFIER_FLAGS:
            mods |= _MODIFIER_FLAGS[part]
        elif key is None:
            key = part
        else:
            raise ValueError("only one non-modifier key allowed (found '%s' and '%s')"
                             % (key, part))
    if key is None:
        raise ValueError("needs a key after the modifiers, e.g. alt+1")

    vk = _NAMED_KEYS.get(key)
    if vk is None:
        if len(key) != 1:
            raise ValueError("unknown key '%s'" % key)
        scan = user32.VkKeyScanW(key)
        if scan == -1:
            raise ValueError("unknown key '%s'" % key)
        vk = scan & 0xFF

    is_function_key = 0x70 <= vk <= 0x87
    if not mods and not is_function_key:
        raise ValueError("needs at least one modifier (ctrl, alt, shift or win) — "
                         "a bare key would be swallowed everywhere in Windows")
    return mods, vk


def validate(combo):
    """Return an error string if the combo can't be used, else None."""
    try:
        parse(combo)
        return None
    except ValueError as e:
        return str(e)


class HotkeyManager:
    """Owns a thread that registers the hotkeys and pumps their messages."""

    def __init__(self):
        self._thread = None
        self._thread_id = None
        self._callbacks = {}
        self._dispatch = queue.Queue()
        self._worker = None

    # ---- public API ----
    def register(self, hotkey_map, callbacks, suppress=True):
        """(Re)register everything. Returns [(action, combo, error), ...] for failures.

        `suppress` is accepted for backwards compatibility; RegisterHotKey always
        consumes the combo, so there is nothing to configure.
        """
        self.unregister_all()

        wanted = []
        errors = []
        for action, combo in hotkey_map.items():
            combo = (combo or "").strip()
            callback = callbacks.get(action)
            if not combo or callback is None:
                continue
            try:
                mods, vk = parse(combo)
            except ValueError as e:
                errors.append((action, combo, str(e)))
                log.warning("Hotkey '%s' for %s is invalid: %s", combo, action, e)
                continue
            wanted.append((action, combo, mods, vk, callback))

        if not wanted:
            return errors

        self._worker = threading.Thread(target=self._dispatch_loop,
                                        name="HotkeyDispatch", daemon=True)
        self._worker.start()

        ready = threading.Event()
        failures = []
        self._thread = threading.Thread(target=self._run, args=(wanted, ready, failures),
                                        name="HotkeyThread", daemon=True)
        self._thread.start()
        if not ready.wait(5):
            log.error("Hotkey thread did not finish registering within 5 s")
        errors.extend(failures)
        log.info("Registered %d/%d hotkeys", len(wanted) - len(failures), len(wanted))
        return errors

    def unregister_all(self):
        if self._thread is not None and self._thread.is_alive() and self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(timeout=3)
        self._thread = None
        self._thread_id = None
        self._callbacks = {}
        if self._worker is not None and self._worker.is_alive():
            self._dispatch.put(None)
            self._worker.join(timeout=2)
        self._worker = None

    def is_alive(self):
        """False once the hotkey pump has died — the watchdog re-registers then."""
        return self._thread is not None and self._thread.is_alive()

    # ---- internals ----
    def _run(self, wanted, ready, failures):
        self._thread_id = kernel32.GetCurrentThreadId()
        registered = []
        try:
            for hotkey_id, (action, combo, mods, vk, callback) in enumerate(wanted, start=1):
                if user32.RegisterHotKey(None, hotkey_id, mods | MOD_NOREPEAT, vk):
                    registered.append(hotkey_id)
                    self._callbacks[hotkey_id] = (action, callback)
                    log.info("Hotkey %s -> %s", combo, action)
                else:
                    code = ctypes.get_last_error()
                    reason = ("already used by another program"
                              if code == ERROR_HOTKEY_ALREADY_REGISTERED
                              else "Windows error %d" % code)
                    failures.append((action, combo, reason))
                    log.warning("Hotkey '%s' for %s failed: %s", combo, action, reason)
        finally:
            ready.set()

        msg = wintypes.MSG()
        try:
            while True:
                got = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if got in (0, -1):  # WM_QUIT, or the queue broke
                    break
                if msg.message == WM_HOTKEY:
                    entry = self._callbacks.get(int(msg.wParam))
                    if entry is not None:
                        self._dispatch.put(entry)
        except Exception:
            log.exception("Hotkey message loop crashed")
        finally:
            for hotkey_id in registered:
                user32.UnregisterHotKey(None, hotkey_id)

    def _dispatch_loop(self):
        """Callbacks run here so a slow one can never stall the message pump."""
        while True:
            item = self._dispatch.get()
            if item is None:
                return
            action, callback = item
            try:
                callback()
            except Exception:
                log.exception("Hotkey action '%s' failed", action)
