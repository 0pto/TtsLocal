"""Playback controller: owns the speech thread, the sentence list and the
reading position. Everything speech-related happens on one background thread
(a COM requirement); the public methods just post commands to it, so they are
safe to call from hotkey callbacks, the tray icon or the settings window.
"""

import logging
import queue
import re
import threading
import time

import pythoncom

import config as configmod
import lang as langmod
from tts_engine import SapiEngine

log = logging.getLogger(__name__)

_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+")
_MAX_CHUNK = 400  # even a wall of text without punctuation stays skippable

# Web addresses are miserable to listen to ("h t t p s colon slash slash..."),
# and the dots inside them also wreck sentence splitting, so they're collapsed
# to a short phrase before anything else happens. Emails are matched first and
# deliberately left alone, so "me@example.com" doesn't become "me@https link".
_LINK_RE = re.compile(r"""(?xi)
    (?P<email>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)
  | (?P<url>
        (?:https?|ftp)://[^\s<>"']+
      | www\.[^\s<>"']+
      | (?:[a-z0-9](?:[-a-z0-9]*[a-z0-9])?\.)+
        (?:com|org|net|edu|gov|mil|int|io|dev|app|ai|co|me|tv|info|biz|xyz
          |rs|ru|bg|ua|uk|de|fr|es|it|nl|pl|pt|se|no|fi|dk|cz|sk|hu|gr|tr
          |hr|si|ba|mk|me|ro)
        \b(?:/[^\s<>"']*)?
    )
""")
_TRAILING_PUNCT = ".,;:!?)]}\"'»”’"


def clean_for_speech(text, cfg=None):
    """Replace web addresses with a short spoken phrase (unless told not to)."""
    cfg = cfg or {}
    if cfg.get("speak_urls", False):
        return text
    phrase = (cfg.get("url_replacement") or "https link").strip() or "https link"

    def _swap(match):
        if match.group("email"):
            return match.group("email")
        url = match.group("url")
        # Keep punctuation that ends the sentence rather than swallowing it.
        trailing = ""
        while url and url[-1] in _TRAILING_PUNCT:
            trailing = url[-1] + trailing
            url = url[:-1]
        if not url:
            return match.group(0)
        return phrase + trailing

    cleaned = _LINK_RE.sub(_swap, text)
    # "link link link" for a wall of URLs is no better than reading them.
    escaped = re.escape(phrase)
    return re.sub(r"%s(?:[\s,;]+%s)+" % (escaped, escaped), phrase, cleaned)


def split_sentences(text):
    """Break text into speakable sentence-sized chunks."""
    chunks = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        for sentence in _SENTENCE_END.split(line):
            sentence = sentence.strip()
            while len(sentence) > _MAX_CHUNK:
                cut = sentence.rfind(",", 100, _MAX_CHUNK)
                if cut == -1:
                    cut = sentence.rfind(" ", 100, _MAX_CHUNK)
                if cut == -1:
                    cut = _MAX_CHUNK
                chunks.append(sentence[:cut + 1].strip())
                sentence = sentence[cut + 1:].strip()
            if sentence:
                chunks.append(sentence)
    return chunks


class Reader:
    IDLE = "idle"
    SPEAKING = "speaking"
    PAUSED = "paused"

    def __init__(self, cfg, on_state=None, on_notify=None):
        self.cfg = cfg
        self.on_state = on_state or (lambda state: None)
        self.on_notify = on_notify or (lambda message: None)
        self.state = self.IDLE
        self.voices = []  # filled by the reader thread once the engine is up
        self._cmds = queue.Queue()
        self._sentences = []
        self._index = 0
        self._quit = False
        self._preview_active = False
        self._thread = threading.Thread(target=self._run, name="ReaderThread", daemon=True)
        self._thread.start()

    # ---- public API (safe to call from any thread) ----
    def read_text(self, text):
        self._cmds.put(("play", text))

    def preview(self, text, overrides):
        """Speak `text` once with temporary settings (used by the settings window)."""
        self._cmds.put(("preview", (text, overrides)))

    def toggle_pause(self):
        self._cmds.put(("pause_resume", None))

    def stop(self):
        self._cmds.put(("stop", None))

    def next_sentence(self):
        self._cmds.put(("next", None))

    def prev_sentence(self):
        self._cmds.put(("prev", None))

    def change_rate(self, delta):
        self._cmds.put(("rate", delta))

    def change_volume(self, delta):
        self._cmds.put(("volume", delta))

    def apply_settings(self):
        self._cmds.put(("settings", None))

    def shutdown(self):
        self._cmds.put(("quit", None))
        self._thread.join(timeout=3)

    def is_alive(self):
        """False if the speech thread died — the watchdog restarts the reader then."""
        return self._thread.is_alive()

    # ---- the speech thread ----
    def _run(self):
        pythoncom.CoInitialize()
        try:
            self.engine = SapiEngine()
        except Exception as e:
            log.exception("Speech engine failed to start")
            self.on_notify("Speech engine failed to start: %s" % e)
            return
        self.voices = self.engine.voice_info()
        log.info("Speech engine ready, %d voices available", len(self.voices))
        self._apply_config()
        try:
            while not self._quit:
                cmd = self._cmds.get()
                self._handle(*cmd)
                self._playback_loop()
        except Exception:
            # Never die silently: log it so the watchdog's restart has a cause.
            log.exception("Speech thread crashed")
            raise
        finally:
            try:
                self.engine.stop()
            except Exception:
                pass
            log.info("Speech thread stopped")

    def _playback_loop(self):
        while not self._quit and self.state != self.IDLE:
            if self._index >= len(self._sentences):
                self._finish_session()
                return
            try:
                self.engine.speak(self._sentences[self._index])
            except Exception as e:
                self.on_notify("This voice could not speak the text (%s)." % e)
                self._safe_stop()
                self._finish_session()
                return
            interrupted = False
            while not self._quit:
                if self.state == self.PAUSED:
                    done = False
                    time.sleep(0.05)
                else:
                    done = self.engine.wait(50)
                try:
                    cmd = self._cmds.get_nowait()
                except queue.Empty:
                    if done and self.state == self.SPEAKING:
                        break  # sentence finished naturally
                    continue
                if self._handle(*cmd):
                    interrupted = True
                    break
            if interrupted:
                continue  # position/state changed; restart from the top
            if self.state == self.SPEAKING:
                self._index += 1

    def _handle(self, cmd, arg):
        """Execute one command. Returns True if the current sentence was cut off."""
        if cmd == "quit":
            self._quit = True
            self._safe_stop()
            return True

        if cmd == "play":
            self._safe_stop()
            spoken = clean_for_speech(arg, self.cfg)
            sentences = split_sentences(spoken)
            if not sentences:
                self.on_notify("Nothing to read.")
                self._finish_session()
                return True
            self._choose_voice(spoken)
            self._sentences = sentences
            self._index = 0
            self._set_state(self.SPEAKING)
            return True

        if cmd == "preview":
            text, overrides = arg
            self._safe_stop()
            self._preview_active = True
            self._apply_overrides(overrides)
            self._sentences = split_sentences(text) or [text]
            self._index = 0
            self._set_state(self.SPEAKING)
            return True

        if cmd == "stop":
            if self.state == self.IDLE:
                return False
            self._safe_stop()
            self._finish_session()
            return True

        if cmd == "pause_resume":
            if self.state == self.SPEAKING:
                self.engine.pause()
                self._set_state(self.PAUSED)
            elif self.state == self.PAUSED:
                self.engine.resume()
                self._set_state(self.SPEAKING)
            return False

        if cmd == "next":
            if self.state == self.IDLE:
                return False
            self._safe_stop()
            if self._index + 1 < len(self._sentences):
                self._index += 1
                self._set_state(self.SPEAKING)
            else:
                self._finish_session()
            return True

        if cmd == "prev":
            if self.state == self.IDLE:
                return False
            self._safe_stop()
            self._index = max(0, self._index - 1)
            self._set_state(self.SPEAKING)
            return True

        if cmd == "rate":
            new_rate = max(-10, min(10, int(self.cfg.get("rate", 0)) + arg))
            self.cfg["rate"] = new_rate
            configmod.save(self.cfg)
            self.engine.set_rate(new_rate)
            if self.state in (self.SPEAKING, self.PAUSED):
                self._safe_stop()
                self._set_state(self.SPEAKING)
                return True  # replay the current sentence at the new speed
            return False

        if cmd == "volume":
            new_volume = max(0, min(100, int(self.cfg.get("volume", 100)) + arg))
            self.cfg["volume"] = new_volume
            configmod.save(self.cfg)
            self.engine.set_volume(new_volume)  # SAPI applies volume live, no replay needed
            self.on_notify("Volume %d%%" % new_volume)
            return False

        if cmd == "settings":
            self._apply_config()
            if self.state in (self.SPEAKING, self.PAUSED):
                self._safe_stop()
                self._set_state(self.SPEAKING)
                return True
            return False

        return False

    # ---- helpers (reader thread only) ----
    def _finish_session(self):
        self._sentences = []
        self._index = 0
        self._set_state(self.IDLE)
        if self._preview_active:
            self._preview_active = False
            self._apply_config()

    def _safe_stop(self):
        try:
            self.engine.stop()
        except Exception:
            pass

    def _set_state(self, state):
        self.state = state
        try:
            self.on_state(state)
        except Exception:
            pass

    def _apply_config(self):
        self.engine.set_rate(self.cfg.get("rate", 0))
        self.engine.set_volume(self.cfg.get("volume", 100))
        self.engine.set_pitch(self.cfg.get("pitch", 0))
        self.engine.set_voice(self.cfg.get("voice") or None)

    def _apply_overrides(self, overrides):
        if "rate" in overrides:
            self.engine.set_rate(overrides["rate"])
        if "volume" in overrides:
            self.engine.set_volume(overrides["volume"])
        if "pitch" in overrides:
            self.engine.set_pitch(overrides["pitch"])
        if "voice" in overrides:
            self.engine.set_voice(overrides["voice"] or None)

    def _choose_voice(self, text):
        name = self.cfg.get("voice") or None
        if self.cfg.get("auto_detect_language", True):
            code = langmod.detect_language(text)
            match = langmod.pick_voice(code, self.voices, self.cfg)
            if match:
                name = match
        ok = self.engine.set_voice(name)  # None -> the Windows default voice
        if name and not ok:
            self.on_notify('Voice "%s" not found — using the default voice.' % name)
