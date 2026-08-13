"""File logging, so a problem that happened an hour ago can still be diagnosed.

Everything lands in %APPDATA%\\ReadAloud\\readaloud.log (rotated, ~1.5 MB total).
Tray menu -> "Open log file" opens it.
"""

import logging
import logging.handlers
import os
import sys
import threading

import config as configmod

LOG_PATH = os.path.join(configmod.APP_DIR, "readaloud.log")

_FORMAT = "%(asctime)s %(levelname)-7s [%(threadName)s] %(name)s: %(message)s"


def setup(level=logging.INFO):
    """Install the file handler and route uncaught exceptions into it."""
    logging.raiseExceptions = False  # a broken logger must never kill the app
    try:
        os.makedirs(configmod.APP_DIR, exist_ok=True)
    except OSError:
        pass

    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    try:
        handler = logging.handlers.RotatingFileHandler(
            LOG_PATH, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
        handler.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(handler)
    except OSError:
        pass  # read-only location: carry on without a log rather than not starting

    # pythonw.exe / --noconsole builds have no stderr, so only add a console
    # handler when there is a console to write to.
    if sys.stderr is not None:
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(console)

    sys.excepthook = _excepthook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_excepthook


def _excepthook(exc_type, exc, tb):
    logging.getLogger("crash").critical("Unhandled exception",
                                        exc_info=(exc_type, exc, tb))


def _thread_excepthook(args):
    logging.getLogger("crash").critical(
        "Unhandled exception in thread %s",
        getattr(args.thread, "name", "?"),
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback))


def open_log_file():
    """Show the log to the user (tray menu)."""
    try:
        if os.path.exists(LOG_PATH):
            os.startfile(LOG_PATH)  # noqa: S606 - intentional, opens the user's editor
        else:
            os.startfile(configmod.APP_DIR)
        return True
    except OSError:
        logging.getLogger(__name__).exception("Could not open the log file")
        return False
