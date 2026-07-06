"""Language detection and matching a detected language to an installed voice."""

from langdetect import DetectorFactory, detect

DetectorFactory.seed = 0  # langdetect is randomized by default; make it deterministic


def detect_language(text):
    """Return an ISO code like 'en', 'de', 'sr' — or None if detection fails."""
    try:
        return detect(text)
    except Exception:
        return None


def pick_voice(lang_code, voices, cfg):
    """Choose an installed voice for a language. Manual overrides win; None = no match.

    `voices` is the list produced by tts_engine.voice_info().
    """
    if not lang_code:
        return None
    lang_code = lang_code.split("-")[0].lower()  # langdetect says 'zh-cn'; voices say 'zh-CN'
    override = cfg.get("language_voices", {}).get(lang_code)
    if override:
        return override
    for voice in voices:
        for tag in voice.get("langs", []):
            if tag.split("-")[0].lower() == lang_code:
                return voice["name"]
    return None
