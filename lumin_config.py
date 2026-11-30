import os
from dotenv import load_dotenv

load_dotenv()


def _int(name, default):
    value = os.environ.get(name)
    return int(value) if value not in (None, "") else default


def _float(name, default):
    value = os.environ.get(name)
    return float(value) if value not in (None, "") else default


class LuminConfig:
    GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")

    LLM_MODEL = os.environ.get("LLM_MODEL", "openai/gpt-oss-120b")
    STT_MODEL = os.environ.get("STT_MODEL", "whisper-large-v3-turbo")
    TTS_VOICE = os.environ.get("TTS_VOICE", "")
    TTS_RATE = os.environ.get("TTS_RATE", "")
    TTS_PITCH = os.environ.get("TTS_PITCH", "")

    PERSONALITY = os.environ.get("LUMIN_PERSONALITY", "witty_co_pilot")
    USER_NAME = os.environ.get("LUMIN_USER_NAME", "Stephen")
    MEMORY_ENABLED = os.environ.get("MEMORY_ENABLED", "true").lower() in (
        "1",
        "true",
        "yes",
    )
    MEMORY_FILE = os.environ.get("MEMORY_FILE", "data/user_profile.json")

    TEMPERATURE = _float("TEMPERATURE", 0.0)
    MAX_TOKENS = _int("MAX_TOKENS", 1000)
    MAX_HISTORY_MESSAGES = _int("MAX_HISTORY_MESSAGES", 20)
    API_MAX_RETRIES = _int("API_MAX_RETRIES", 3)

    MIC_INDEX = os.environ.get("MIC_INDEX")
    MIC_INDEX = int(MIC_INDEX) if MIC_INDEX not in (None, "") else None
    LISTEN_TIMEOUT = _int("LISTEN_TIMEOUT", 10)
    PHRASE_TIME_LIMIT = _int("PHRASE_TIME_LIMIT", 15)
    AMBIENT_NOISE_DURATION = _float("AMBIENT_NOISE_DURATION", 0.5)
    LISTEN_CHIME = os.environ.get("LISTEN_CHIME", "true").lower() in ("1", "true", "yes")

    TIMEZONE = os.environ.get("TIMEZONE", "America/Phoenix")
    LOG_DIR = os.environ.get("LOG_DIR", "logs")

    # Written by the launcher's Stop button so the voice loop can exit
    # gracefully (saving memory) instead of being killed mid-session.
    # A filename relative to the app dir; ".lumin_stop" by default.
    STOP_FILE = os.environ.get("STOP_FILE", ".lumin_stop")

    # Transcript-based wake word (off by default). When enabled, Lumin
    # only answers input that contains one of these phrases.
    WAKE_WORD_ENABLED = os.environ.get("WAKE_WORD_ENABLED", "false").lower() in (
        "1",
        "true",
        "yes",
    )
    WAKE_WORDS = os.environ.get("WAKE_WORDS", "hey lumin,lumin")

    # Home Assistant (REST API; off by default). HA_TOKEN is a long-lived
    # access token created in HA and pasted into .env — never commit it.
    HA_ENABLED = os.environ.get("HA_ENABLED", "false").lower() in (
        "1",
        "true",
        "yes",
    )
    HA_URL = os.environ.get("HA_URL", "http://homeassistant.local:8123")
    HA_TOKEN = os.environ.get("HA_TOKEN", "")

    WEB_SEARCH_ENABLED = os.environ.get("WEB_SEARCH_ENABLED", "true").lower() in (
        "1",
        "true",
        "yes",
    )
    WEB_SEARCH_MAX_RESULTS = _int("WEB_SEARCH_MAX_RESULTS", 5)
    WEB_FETCH_MAX_CHARS = _int("WEB_FETCH_MAX_CHARS", 4000)
    WEB_FETCH_TIMEOUT = _float("WEB_FETCH_TIMEOUT", 12.0)
    WEB_USER_AGENT = os.environ.get(
        "WEB_USER_AGENT",
        "Mozilla/5.0 (compatible; LuminVoiceAssistant/1.0)",
    )

    CUSTOM_SYSTEM_PROMPT = os.environ.get("LUMIN_SYSTEM_PROMPT", "")

    # Phone server mode (lumin_server.py). Listens for the phone page:
    # hold-to-talk audio in, spoken answer back. No new dependencies.
    # The phone microphone needs HTTPS — point these at Tailscale certs
    # (tailscale cert <machine>.<tailnet>.ts.net) or pass --tls-cert/--tls-key.
    SERVER_PORT = _int("LUMIN_SERVER_PORT", 8100)
    SERVER_TOKEN = os.environ.get("LUMIN_SERVER_TOKEN", "")
    SERVER_TLS_CERT = os.environ.get("LUMIN_SERVER_TLS_CERT", "")
    SERVER_TLS_KEY = os.environ.get("LUMIN_SERVER_TLS_KEY", "")
