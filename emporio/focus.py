"""Concentrate mode: "Emporio, concentrate mode" / "modo concentración".

The theme switches at once (midnight by default) and his focus playlist ("Lock In"
by default) starts on Spotify. Finding the playlist, in order:
  1. FOCUS_PLAYLIST_LINK in the settings (a share link: works with no setup at all),
  2. the one found last time (saved in data/focus_playlist.json),
  3. his own playlists through the Spotify connection (connect_spotify),
  4. otherwise Spotify opens on a search for the name and he says what's missing.

On a Mac the playlist is started through AppleScript, which works with free
Spotify too; elsewhere it needs the Spotify connection and Premium.
"""

from __future__ import annotations

import json
import logging
import subprocess
import sys
import time
from urllib.parse import quote

from . import bus
from .config import IS_MAC, SCRIPT_EXT, settings

log = logging.getLogger("emporio.focus")

THEMES = ("gold", "midnight", "silver", "space", "crimson", "music")

REPLY_EN = "Lock-in mode. Let's work."
REPLY_ES = "Modo concentración. A trabajar."


def theme() -> str:
    return settings.focus_theme if settings.focus_theme in THEMES else "midnight"


def _saved_file():
    from .config import DATA_DIR

    return DATA_DIR / "focus_playlist.json"


def _saved_uri() -> str | None:
    try:
        data = json.loads(_saved_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    from . import spotify as sp

    if data.get("name") == sp.squash(settings.focus_playlist):
        return data.get("uri") or None
    return None


def _save_uri(uri: str) -> None:
    from . import spotify as sp

    try:
        _saved_file().write_text(
            json.dumps({"name": sp.squash(settings.focus_playlist), "uri": uri}), encoding="utf-8"
        )
    except OSError:
        pass


def find_uri() -> tuple[str | None, str]:
    """(playlist URI or None, why it wasn't found)."""
    from . import spotify as sp

    if settings.focus_playlist_link:
        uri = sp.playlist_uri(settings.focus_playlist_link)
        if uri:
            return uri, ""
        log.warning("FOCUS_PLAYLIST_LINK isn't a Spotify playlist link: %s", settings.focus_playlist_link)
    uri = _saved_uri()
    if uri:
        return uri, ""
    if not sp.configured():
        return None, (
            f"To start '{settings.focus_playlist}' by itself, run connect_spotify.{SCRIPT_EXT}, "
            "or paste the playlist's share link as FOCUS_PLAYLIST_LINK in the settings."
        )
    try:
        found = sp.find_my_playlist(settings.focus_playlist)
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)
    if not found:
        return None, (
            f"I couldn't find a playlist called '{settings.focus_playlist}' in your Spotify library."
        )
    _save_uri(found["uri"])
    return found["uri"], ""


# ------------------------------------------------------------------ playback


def _mac_open_spotify() -> bool:
    from . import mac_control as mc

    if not mc.is_installed("Spotify"):
        return False
    was_running = mc.is_running("Spotify")
    subprocess.Popen(["open", "-a", "Spotify"])
    if not was_running:
        for _ in range(20):
            time.sleep(0.5)
            if mc.is_running("Spotify"):
                break
        time.sleep(2.5)  # the player needs a moment before it takes commands
    return True


def _mac_play(uri: str) -> bool:
    from . import mac_control as mc

    for attempt in range(3):
        try:
            mc.osascript(f'tell application "Spotify" to play track "{uri}"')
            return True
        except Exception as exc:  # noqa: BLE001
            log.info("Spotify wasn't ready to play (%s), try %d", exc, attempt + 1)
            time.sleep(1.5)
    return False


def play_playlist() -> str:
    """Start the focus playlist. Returns what happened, in plain English."""
    from . import spotify as sp

    name = settings.focus_playlist
    if IS_MAC:
        if not _mac_open_spotify():
            return "Spotify isn't installed on this Mac. It's free at spotify.com/download."
    elif sys.platform == "win32":
        from . import pc_control as pc

        pc._ensure_spotify_open()
    uri, why = find_uri()
    if uri:
        if IS_MAC and _mac_play(uri):
            return f"Playing your playlist {name}."
        if sp.configured():
            try:
                status = sp.play_uri(uri)
            except Exception as exc:  # noqa: BLE001
                status = -1
                log.warning("Spotify API failed: %s", exc)
            if status in (200, 202, 204):
                return f"Playing your playlist {name}."
            if status == 403:
                why = "Spotify refused: starting a playlist from here needs Spotify Premium."
        if not why:
            why = "Spotify didn't start it."
        _open(uri)  # at least show the playlist
        return f"Opened {name} on Spotify, but it isn't playing yet. {why}"
    _open("spotify:search:" + quote(name))
    return f"Opened a Spotify search for {name}. {why}"


def _open(target: str) -> None:
    if IS_MAC:
        subprocess.Popen(["open", target])
        return
    from . import pc_control as pc

    pc._launch(target)


def start() -> str:
    """Concentrate mode: theme now, music right after."""
    bus.emit({"type": "theme", "theme": theme()})
    return play_playlist()


def failed(out: str) -> bool:
    return not out.startswith("Playing your playlist")
