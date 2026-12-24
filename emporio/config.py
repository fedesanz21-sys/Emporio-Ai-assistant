"""Settings for Emporio, read from the .env file next to the app."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
IS_MAC = sys.platform == "darwin"
# Helper scripts are .command files on a Mac and .bat files on Windows.
SCRIPT_EXT = "command" if IS_MAC else "bat"
DEVICE = "Mac" if IS_MAC else "Windows PC" if sys.platform == "win32" else "computer"
DATA_DIR = ROOT / "data"
UI_DIR = Path(__file__).resolve().parent / "ui"

load_dotenv(ROOT / ".env")
# Whisper's maths library warns when the voice player starts during a transcription.
# That's harmless here, so keep the log readable.
os.environ.setdefault("KMP_WARNINGS", "0")


def _migrate_settings() -> None:
    """One-time changes to an existing .env when an update changes a default. Only a value
    that is still the old default is changed, and only once, so a later choice of yours
    is kept."""
    _migrate("v4", "WHISPER_MODEL", "base", "tiny")  # speed
    _migrate("v6", "FOLLOW_UP_SECONDS", "8", "0")  # only his name wakes him
    _migrate("v7", "VOICE_ENGINE", "edge", "auto")  # Leo is his voice now
    _migrate("v7-mac", "VOICE_ENGINE", "mac", "auto")


def _migrate(version: str, name: str, old: str, new: str) -> None:
    env_file, marker = ROOT / ".env", DATA_DIR / f".migrated-{version}"
    if marker.exists() or not env_file.exists():
        return
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
        if f"{name}={old}" in [line.strip() for line in lines]:
            lines = [f"{name}={new}" if line.strip() == f"{name}={old}" else line for line in lines]
            env_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            os.environ[name] = new
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        marker.write_text("done\n", encoding="utf-8")
    except OSError:
        pass


_migrate_settings()


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _bool(name: str, default: bool) -> bool:
    raw = _get(name)
    if not raw:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}


def _float(name: str, default: float) -> float:
    try:
        return float(_get(name) or default)
    except ValueError:
        return default


def _has_claude_key() -> bool:
    return bool(_get("ANTHROPIC_API_KEY") or _get("ANTHROPIC_AUTH_TOKEN"))


@dataclass
class Settings:
    user_name: str = field(default_factory=lambda: _get("EMPORIO_USER_NAME", "Fede"))
    assistant_name: str = field(default_factory=lambda: _get("EMPORIO_NAME", "Emporio"))
    # Extra spellings the speech recognizer may produce for the name.
    wake_words: list[str] = field(
        default_factory=lambda: [
            w.strip().lower()
            for w in _get(
                "EMPORIO_WAKE_WORDS",
                "emporio,emporium,emporia,imperio,empório,emporio's,amporio,emperio,imporio,emporios,amporium",
            ).split(",")
            if w.strip()
        ]
    )

    # A soft sound the moment he hears a question, so you know he got it.
    ack_sound: bool = field(default_factory=lambda: _bool("ACK_SOUND", True))

    # Brain. "auto" uses Gemini (free) if GEMINI_API_KEY is set, then Groq (free), then Claude.
    brain_provider: str = field(default_factory=lambda: _get("BRAIN_PROVIDER", "auto").lower())
    gemini_api_key: str = field(default_factory=lambda: _get("GEMINI_API_KEY") or _get("GOOGLE_API_KEY"))
    gemini_model: str = field(default_factory=lambda: _get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    # Tried when the main Gemini model is busy or over its free daily limit.
    gemini_backup_model: str = field(default_factory=lambda: _get("GEMINI_BACKUP_MODEL", "gemini-3.8-flash"))
    groq_api_key: str = field(default_factory=lambda: _get("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: _get("GROQ_MODEL", "openai/gpt-oss-120b"))
    groq_backup_model: str = field(default_factory=lambda: _get("GROQ_BACKUP_MODEL", "qwen/qwen3.8-27b"))

    # Claude (paid)
    claude_model: str = field(default_factory=lambda: _get("CLAUDE_MODEL", "claude-opus-5-5"))
    # Low effort keeps voice replies fast. Raise to "medium" for deeper answers.
    claude_effort: str = field(default_factory=lambda: _get("CLAUDE_EFFORT", "low"))

    # Ears (speech to text)
    # "auto": Parakeet (accurate; a one-time 490 MB download), or Whisper until it's there
    # and on computers too slow for it. "parakeet" or "whisper" to force one.
    speech_model: str = field(default_factory=lambda: _get("SPEECH_MODEL", "auto").lower())
    # The stand-in Whisper's size. tiny is fastest; base or small are better but slower.
    whisper_model: str = field(default_factory=lambda: _get("WHISPER_MODEL", "tiny"))
    # Language the local transcript is made in. "en" skips language guessing (much faster);
    # Gemini still hears Spanish fine. "auto" guesses each time.
    whisper_language: str = field(default_factory=lambda: _get("WHISPER_LANGUAGE", "en").lower())
    whisper_device: str = field(default_factory=lambda: _get("WHISPER_DEVICE", "cpu"))
    # "auto" detects English or Spanish per sentence. Set "en" or "es" to force one.
    language: str = field(default_factory=lambda: _get("EMPORIO_LANGUAGE", "auto"))
    mic_device: str = field(default_factory=lambda: _get("MIC_DEVICE", ""))
    # Seconds after Emporio speaks during which you can answer without saying his name.
    # 0: he only ever answers to his name.
    follow_up_seconds: float = field(default_factory=lambda: _float("FOLLOW_UP_SECONDS", 0.0))
    # Take what the Mac itself is playing out of what the microphone hears (macOS 14.2+).
    cancel_music: bool = field(default_factory=lambda: _bool("CANCEL_MUSIC", True))
    # Turn Spotify / Music down the moment he hears his name, so the song's lyrics don't
    # get mixed into what you say. The music comes back when he's done.
    duck_music: bool = field(default_factory=lambda: _bool("DUCK_MUSIC", True))
    # How loud the music stays while he listens (0.15 = 15% of its volume).
    duck_level: float = field(default_factory=lambda: min(1.0, max(0.0, _float("DUCK_LEVEL", 0.15))))
    # Names the speech model may misspell (friends, artists): the AI is told to expect them.
    extra_words: str = field(default_factory=lambda: _get("EXTRA_WORDS"))

    # Voice (text to speech)
    # "auto" is Leo: free, natural and made on this computer. "mac", "edge" (Microsoft,
    # online) or "elevenlabs" (needs a key) to choose another.
    voice_engine: str = field(default_factory=lambda: _get("VOICE_ENGINE", "auto").lower())
    # A specific Mac voice, e.g. "Evan (Enhanced)". Empty: the best one installed.
    mac_voice: str = field(default_factory=lambda: _get("MAC_VOICE"))
    mac_voice_es: str = field(default_factory=lambda: _get("MAC_VOICE_ES"))
    elevenlabs_api_key: str = field(default_factory=lambda: _get("ELEVENLABS_API_KEY"))
    # Empty: "Brian", a deep, warm American man's voice.
    elevenlabs_voice_id: str = field(
        default_factory=lambda: _get("ELEVENLABS_VOICE_ID") or ("nPczCjzI2devNBz1zQrb" if _get("ELEVENLABS_API_KEY") else "")
    )
    elevenlabs_model: str = field(
        default_factory=lambda: _get("ELEVENLABS_MODEL", "eleven_flash_v2_5")
    )
    edge_voice: str = field(
        default_factory=lambda: _get("EDGE_TTS_VOICE", "en-US-AndrewMultilingualNeural")
    )
    # Voice used when Emporio answers in Spanish (free voice only).
    edge_voice_es: str = field(default_factory=lambda: _get("EDGE_TTS_VOICE_ES", "es-ES-AlvaroNeural"))

    # Where you are: weather and the Space theme's sky.
    city: str = field(default_factory=lambda: _get("EMPORIO_CITY", "Madrid"))
    latitude: float = field(default_factory=lambda: _float("EMPORIO_LATITUDE", 40.4168))
    longitude: float = field(default_factory=lambda: _float("EMPORIO_LONGITUDE", -3.7038))

    # Investments
    currency: str = field(default_factory=lambda: _get("EMPORIO_CURRENCY", "EUR").upper())

    # Spotify Premium control (optional): client ID of your own Spotify developer app.
    spotify_client_id: str = field(default_factory=lambda: _get("SPOTIFY_CLIENT_ID"))
    # "Emporio, concentrate mode": this playlist starts and the app switches to this theme.
    focus_playlist: str = field(default_factory=lambda: _get("FOCUS_PLAYLIST", "Lock In") or "Lock In")
    # Optional: the playlist's share link (Spotify: ... > Share > Copy link to playlist).
    # With it, the playlist plays even without connect_spotify.
    focus_playlist_link: str = field(default_factory=lambda: _get("FOCUS_PLAYLIST_LINK"))
    focus_theme: str = field(default_factory=lambda: _get("FOCUS_THEME", "midnight").lower() or "midnight")

    # Show an alert when new homework or new important email arrives.
    announce_homework: bool = field(default_factory=lambda: _bool("ANNOUNCE_HOMEWORK", True))
    announce_email: bool = field(default_factory=lambda: _bool("ANNOUNCE_EMAIL", True))
    # Also say those alerts out loud. Off: he stays quiet until you call him.
    speak_alerts: bool = field(default_factory=lambda: _bool("SPEAK_ALERTS", False))
    # Where homework comes from: "auto" (Classroom itself, or Classroom's notification
    # emails in Gmail when the school blocks it), "classroom" or "email".
    # "Emporio, check my Classroom" only reads classes whose name contains this
    # (written any way: "4º ESO", "4 ESO", "4º de ESO"). Empty reads every class.
    classroom_classes: str = field(default_factory=lambda: _get("CLASSROOM_CLASSES", "4º ESO"))
    classroom_source: str = field(default_factory=lambda: (_get("CLASSROOM_SOURCE", "auto") or "auto").lower())
    # Hours when he stays quiet (24h clock, "start-end"). Alerts still show on screen.
    quiet_hours: str = field(default_factory=lambda: _get("QUIET_HOURS", "23-8"))

    # App
    port: int = field(default_factory=lambda: int(_get("EMPORIO_PORT", "8765") or 8765))
    startup_greeting: bool = field(default_factory=lambda: _bool("STARTUP_GREETING", True))
    voice_enabled: bool = field(default_factory=lambda: _bool("VOICE_ENABLED", True))

    @property
    def active_brain(self) -> str:
        """Which brain runs: 'gemini', 'groq', 'claude', or '' when no key is set."""
        keys = {
            "gemini": bool(self.gemini_api_key),
            "groq": bool(self.groq_api_key),
            "claude": _has_claude_key(),
        }
        if self.brain_provider in keys:
            return self.brain_provider if keys[self.brain_provider] else ""
        for name in ("gemini", "groq", "claude"):
            if keys[name]:
                return name
        return ""

    @property
    def google_credentials_file(self) -> Path:
        return ROOT / "credentials.json"

    @property
    def google_token_file(self) -> Path:
        return DATA_DIR / "google_token.json"

    @property
    def memory_file(self) -> Path:
        return DATA_DIR / "memory.json"

    @property
    def investments_file(self) -> Path:
        return DATA_DIR / "investments.json"

    @property
    def projects_file(self) -> Path:
        return DATA_DIR / "projects.json"

    @property
    def ui_state_file(self) -> Path:
        return DATA_DIR / "ui_state.json"

    @property
    def seen_file(self) -> Path:
        return DATA_DIR / "seen.json"

    @property
    def spotify_token_file(self) -> Path:
        return DATA_DIR / "spotify_token.json"

    def is_quiet_time(self, hour: int) -> bool:
        try:
            start, end = (int(x) for x in self.quiet_hours.split("-"))
        except ValueError:
            return False
        if start == end:
            return False
        return start <= hour < end if start < end else hour >= start or hour < end

    @property
    def log_file(self) -> Path:
        return DATA_DIR / "emporio.log"


settings = Settings()
DATA_DIR.mkdir(parents=True, exist_ok=True)
