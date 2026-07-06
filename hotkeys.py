"""Global hotkey registration (via the `keyboard` library) and validation."""

import keyboard


def validate(combo):
    """Return an error string if the combo can't be parsed, else None."""
    try:
        keyboard.parse_hotkey(combo)
        return None
    except (ValueError, KeyError) as e:
        return str(e)


class HotkeyManager:
    def __init__(self):
        self._handles = []

    def register(self, hotkey_map, callbacks, suppress=True):
        """(Re)register everything. Returns [(action, combo, error), ...] for failures.

        Callbacks run on the keyboard hook thread, so they must return fast —
        anything slow (like the clipboard grab) gets its own thread in main.py.
        """
        self.unregister_all()
        errors = []
        for action, combo in hotkey_map.items():
            combo = (combo or "").strip()
            callback = callbacks.get(action)
            if not combo or callback is None:
                continue
            try:
                handle = keyboard.add_hotkey(combo, callback, suppress=suppress)
                self._handles.append(handle)
            except Exception as e:
                errors.append((action, combo, str(e)))
        return errors

    def unregister_all(self):
        for handle in self._handles:
            try:
                keyboard.remove_hotkey(handle)
            except (KeyError, ValueError):
                pass
        self._handles = []
