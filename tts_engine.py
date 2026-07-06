"""Thin wrapper around Windows' built-in SAPI5 speech engine (COM).

We talk to SAPI directly instead of going through pyttsx3 because SAPI natively
supports pause/resume, live rate/volume changes and per-utterance pitch — all of
which pyttsx3 hides.

COM rule: a SapiEngine instance must be created and used from ONE thread (the
reader thread does this). `list_voices()` is standalone and may be called from
any thread that has run pythoncom.CoInitialize().
"""

import ctypes

import pythoncom
import win32com.client

SVSF_ASYNC = 1     # Speak() returns immediately, audio plays in the background
SVSF_PURGE = 2     # cut off whatever is still playing first
SVSF_IS_XML = 8    # the text contains SAPI XML tags (we use this for pitch)
SVSF_NOT_XML = 16  # treat the text as plain text even if it contains '<'


def _lcid_to_tag(lcid_hex):
    """SAPI reports voice languages as hex LCIDs ('409'); turn that into 'en-US'."""
    try:
        lcid = int(lcid_hex.strip(), 16)
    except ValueError:
        return ""
    buf = ctypes.create_unicode_buffer(85)
    if ctypes.windll.kernel32.LCIDToLocaleName(lcid, buf, 85, 0):
        return buf.value
    return ""


def _xml_escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def list_voices():
    """[{'name': 'Microsoft Zira Desktop - ...', 'langs': ['en-US']}, ...]"""
    pythoncom.CoInitialize()
    return SapiEngine().voice_info()


class SapiEngine:
    def __init__(self):
        self._voice = win32com.client.Dispatch("SAPI.SpVoice")
        self._paused = False
        self.pitch = 0
        self._tokens = {}
        tokens = self._voice.GetVoices()
        for i in range(tokens.Count):
            token = tokens.Item(i)
            self._tokens[token.GetDescription()] = token
        try:
            self._default_name = self._voice.Voice.GetDescription()
        except pythoncom.com_error:
            self._default_name = next(iter(self._tokens), "")

    def voice_info(self):
        info = []
        for name, token in self._tokens.items():
            langs = []
            try:
                attr = token.GetAttribute("Language")  # e.g. "409" or "409;809"
                langs = [tag for tag in (_lcid_to_tag(x) for x in attr.split(";")) if tag]
            except pythoncom.com_error:
                pass
            info.append({"name": name, "langs": langs})
        return info

    # ---- settings ----
    def set_rate(self, rate):
        self._voice.Rate = max(-10, min(10, int(rate)))

    def set_volume(self, volume):
        self._voice.Volume = max(0, min(100, int(volume)))

    def set_pitch(self, pitch):
        # SAPI has no pitch property; speak() injects an XML tag per utterance instead.
        self.pitch = max(-10, min(10, int(pitch)))

    def set_voice(self, name):
        """Switch voice by name (None/'' = the Windows default voice). True on success."""
        wanted = name or self._default_name
        token = self._tokens.get(wanted)
        if token is None and wanted:
            for desc, candidate in self._tokens.items():
                if wanted.lower() in desc.lower():
                    token = candidate
                    break
        if token is None:
            return not name
        try:
            self._voice.Voice = token
            return True
        except pythoncom.com_error:
            return False

    # ---- speech ----
    def speak(self, text):
        """Start speaking asynchronously, replacing anything still playing."""
        self._ensure_resumed()
        if self.pitch:
            payload = '<pitch absmiddle="%d">%s</pitch>' % (self.pitch, _xml_escape(text))
            flags = SVSF_ASYNC | SVSF_PURGE | SVSF_IS_XML
        else:
            payload = text
            flags = SVSF_ASYNC | SVSF_PURGE | SVSF_NOT_XML
        self._voice.Speak(payload, flags)

    def wait(self, ms=50):
        """Wait up to `ms` for the current utterance; True once it has finished."""
        return bool(self._voice.WaitUntilDone(ms))

    def stop(self):
        self._ensure_resumed()
        self._voice.Speak("", SVSF_ASYNC | SVSF_PURGE)

    def pause(self):
        if not self._paused:
            self._voice.Pause()
            self._paused = True

    def resume(self):
        if self._paused:
            self._voice.Resume()
            self._paused = False

    def _ensure_resumed(self):
        # A paused SAPI voice silently queues new Speak() calls; un-pause first.
        self.resume()

    # ---- used by tests: render speech silently to a WAV file ----
    def render_to_wav(self, text, path):
        stream = win32com.client.Dispatch("SAPI.SpFileStream")
        stream.Open(path, 3, False)  # 3 = create for write
        previous = self._voice.AudioOutputStream
        self._voice.AudioOutputStream = stream
        try:
            self._voice.Speak(text)  # synchronous
        finally:
            self._voice.AudioOutputStream = previous
            stream.Close()
