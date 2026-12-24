"""What's playing right now, for the Music theme: song, artist, cover and lyrics.

Where the song comes from, best first:
1. The Spotify app on a Mac, through AppleScript (no sign-in needed, answers at once).
2. Spotify's Web API, when connect_spotify was run (any computer; also sees music
   playing on a phone, and knows the next song).
3. Windows' media controls (song and artist; the cover is looked up).

Lyrics come from LRCLIB (free, no account), with timestamps when it has them so
the line being sung can be highlighted."""

from __future__ import annotations

import logging
import re
import threading
from typing import Any

import requests

from .config import IS_MAC

log = logging.getLogger("emporio.music")

_UA = {"User-Agent": "Emporio/1.0 (personal assistant)"}
_SEP = "|~|"


# ---------------------------------------------------------------- now playing


def from_web_api(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Spotify's /me/player/currently-playing answer -> a track."""
    if not data or not data.get("item"):
        return None
    item = data["item"]
    album = item.get("album") or {}
    images = sorted(album.get("images") or [], key=lambda i: -(i.get("width") or 0))
    return {
        "id": item.get("uri") or item.get("id") or item.get("name", ""),
        "title": item.get("name", ""),
        "artist": ", ".join(a.get("name", "") for a in item.get("artists") or []) or
                  (item.get("show") or {}).get("name", ""),
        "album": album.get("name", ""),
        "art_url": images[0]["url"] if images else "",
        "duration_ms": int(item.get("duration_ms") or 0),
        "position_ms": int(data.get("progress_ms") or 0),
        "playing": bool(data.get("is_playing")),
        "source": "spotify",
    }


def _web_api() -> dict[str, Any] | None | bool:
    """A track, None when nothing plays, or False when the Web API can't tell."""
    from . import spotify

    if not spotify.configured():
        return False
    try:
        resp = spotify._call("GET", "/me/player/currently-playing")
    except Exception as exc:
        log.debug("Web API now playing failed: %s", exc)
        return False
    if resp.status_code == 204:
        return None
    if resp.status_code != 200:
        return False
    return from_web_api(resp.json())


_MAC_SCRIPT = (
    'tell application "Spotify"\n'
    "  set t to current track\n"
    '  set s to "' + _SEP + '"\n'
    "  return (player state as string) & s & (name of t) & s & (artist of t) & s & (album of t) & s & "
    "(duration of t as string) & s & (player position as string) & s & (id of t) & s & (artwork url of t)\n"
    "end tell"
)


def parse_mac(out: str) -> dict[str, Any] | None:
    parts = (out or "").split(_SEP)
    if len(parts) < 8 or parts[0] not in ("playing", "paused"):
        return None

    def num(text: str) -> float:
        try:
            return float(text.replace(",", "."))  # Macs set to Spanish write 12,5
        except ValueError:
            return 0.0

    return {
        "id": parts[6] or parts[1],
        "title": parts[1],
        "artist": parts[2],
        "album": parts[3],
        "art_url": parts[7] if parts[7].startswith("http") else "",
        "duration_ms": int(num(parts[4])),
        "position_ms": int(num(parts[5]) * 1000),
        "playing": parts[0] == "playing",
        "source": "spotify",
    }


def _mac() -> dict[str, Any] | None:
    from . import mac_control as mc

    if not mc.is_running("Spotify"):  # asking a closed app would open it
        return None
    try:
        return parse_mac(mc.osascript(_MAC_SCRIPT, timeout=5))
    except Exception as exc:
        log.debug("Spotify AppleScript failed: %s", exc)
        return None


def _windows() -> dict[str, Any] | None:
    from . import pc_control as pc

    if not pc.IS_WINDOWS:
        return None
    try:
        sessions = pc._sessions()
    except Exception:
        return None
    best = None
    for s in sessions:
        app = (s.source_app_user_model_id or "").lower()
        try:
            props = pc._run_async(s.try_get_media_properties_async())
            status = int(s.get_playback_info().playback_status)  # 4 playing, 5 paused
            line = s.get_timeline_properties()
            pos = int(line.position.total_seconds() * 1000) if line else 0
            end = int(line.end_time.total_seconds() * 1000) if line else 0
        except Exception:
            continue
        if not props.title:
            continue
        track = {
            "id": f"{props.title}|{props.artist}", "title": props.title, "artist": props.artist or "",
            "album": props.album_title or "", "art_url": "", "duration_ms": end, "position_ms": pos,
            "playing": status == 4, "source": "spotify" if "spotify" in app else "media",
        }
        if "spotify" in app:
            return track
        best = best or track
    return best


def up_next() -> dict[str, Any] | None:
    """The song after this one, when Spotify is connected and tells us. None if not."""
    from . import spotify

    if not spotify.configured():
        return None
    resp = spotify._call("GET", "/me/player/queue")
    if resp.status_code != 200:
        return None
    queue = resp.json().get("queue") or []
    return from_web_api({"item": queue[0], "is_playing": True}) if queue else None


def now_playing() -> dict[str, Any] | None:
    """The song playing (or paused) right now, or None."""
    # The Spotify app on this Mac answers at once; the website is only needed when
    # the music is playing somewhere else (a phone, a speaker).
    here = _mac() if IS_MAC else None
    if here and here["playing"]:
        track: Any = here
    else:
        track = _web_api()
        if track is False:
            track = here if IS_MAC else _windows()
        track = track or here
    if track and track is here:
        track["local"] = True
    if track and not track.get("art_url"):
        track["art_url"] = find_cover(track["title"], track["artist"])
    return track or None


# --------------------------------------------------------------------- covers

_covers: dict[str, str] = {}


def find_cover(title: str, artist: str) -> str:
    """A cover for a song when the player didn't give one (Apple's free search)."""
    key = f"{title}|{artist}".lower()
    if key in _covers:
        return _covers[key]
    url = ""
    try:
        resp = requests.get("https://itunes.apple.com/search", timeout=5, headers=_UA,
                            params={"term": f"{artist} {title}", "entity": "song", "limit": 1})
        hits = resp.json().get("results") or []
        if hits and hits[0].get("artworkUrl100"):
            url = hits[0]["artworkUrl100"].replace("100x100bb", "640x640bb")
    except Exception as exc:
        log.debug("Cover search failed: %s", exc)
    _covers[key] = url
    return url


_art_lock = threading.Lock()
_art: dict[str, tuple[bytes, str]] = {}  # the last few covers: url -> (bytes, content type)
_ART_KEEP = 4


def cover_bytes(url: str) -> tuple[bytes, str] | None:
    """The cover image itself, kept for the last few songs (the page reads its colors,
    which only works when the picture comes from Emporio's own server)."""
    if not url.startswith("https://"):
        return None
    with _art_lock:
        if url in _art:
            return _art[url]
    try:
        resp = requests.get(url, timeout=8, headers=_UA)
        resp.raise_for_status()
    except Exception as exc:
        log.warning("Couldn't download the cover: %s", exc)
        return None
    kind = resp.headers.get("Content-Type", "image/jpeg").split(";")[0]
    if not kind.startswith("image/"):
        return None
    with _art_lock:
        _art[url] = (resp.content, kind)
        while len(_art) > _ART_KEEP:
            del _art[next(iter(_art))]
    return resp.content, kind


# --------------------------------------------------------------------- lyrics

_LRC = re.compile(r"\[(\d+):(\d+(?:[.:]\d+)?)\]")


def parse_lrc(text: str) -> list[dict[str, Any]]:
    """'[01:02.50] words' lines -> [{'t': 62500, 'text': 'words'}], in time order."""
    lines = []
    for raw in (text or "").splitlines():
        stamps = list(_LRC.finditer(raw))
        if not stamps:
            continue
        words = _LRC.sub("", raw).strip()
        for m in stamps:
            secs = float(m.group(2).replace(":", "."))
            lines.append({"t": int((int(m.group(1)) * 60 + secs) * 1000), "text": words})
    lines.sort(key=lambda line: line["t"])
    return lines


def _pack(hit: dict[str, Any]) -> dict[str, Any]:
    if hit.get("instrumental"):
        return {"instrumental": True, "synced": False, "lines": []}
    synced = parse_lrc(hit.get("syncedLyrics") or "")
    if synced:
        return {"synced": True, "lines": synced}
    plain = [line.strip() for line in (hit.get("plainLyrics") or "").splitlines()]
    return {"synced": False, "lines": [{"t": 0, "text": line} for line in plain if line]}


_lyrics_cache: dict[str, dict[str, Any]] = {}


def lyrics(track: dict[str, Any]) -> dict[str, Any]:
    """The song's lyrics: {'synced': bool, 'lines': [{'t', 'text'}], 'instrumental'?}.
    An empty 'lines' means none were found."""
    key = str(track.get("id") or f"{track.get('title')}|{track.get('artist')}")
    if key in _lyrics_cache:
        return _lyrics_cache[key]
    title, artist = track.get("title", ""), (track.get("artist") or "").split(",")[0].strip()
    found: dict[str, Any] = {"synced": False, "lines": []}
    try:
        params = {"track_name": title, "artist_name": artist}
        if track.get("album"):
            params["album_name"] = track["album"]
        if track.get("duration_ms"):
            params["duration"] = round(track["duration_ms"] / 1000)
        resp = requests.get("https://lrclib.net/api/get", params=params, headers=_UA, timeout=8)
        if resp.status_code == 200:
            found = _pack(resp.json())
        if not found["lines"] and not found.get("instrumental"):
            resp = requests.get("https://lrclib.net/api/search", headers=_UA, timeout=8,
                                params={"track_name": title, "artist_name": artist})
            hits = resp.json() if resp.status_code == 200 else []
            hits = sorted(hits or [], key=lambda h: not h.get("syncedLyrics"))
            if hits:
                found = _pack(hits[0])
    except Exception as exc:
        log.warning("Lyrics lookup failed: %s", exc)
        return found  # not cached: try again next time
    _lyrics_cache[key] = found
    return found


# ------------------------------------------------------------------- controls

_ACTIONS = {"play_pause", "next", "previous", "seek"}


def _mac_control(action: str, position_ms: int) -> bool:
    from . import mac_control as mc

    if not mc.is_running("Spotify"):
        return False
    command = {
        "play_pause": "playpause",
        "next": "next track",
        "previous": "previous track",
        "seek": f"set player position to {max(0, position_ms) / 1000:.2f}",
    }[action]
    mc.osascript(f'tell application "Spotify" to {command}', timeout=5)
    return True


def _web_control(action: str, position_ms: int, playing: bool) -> bool:
    from . import spotify

    if not spotify.configured():
        return False
    if action == "seek":
        resp = spotify._call("PUT", "/me/player/seek", params={"position_ms": max(0, position_ms)})
    elif action == "play_pause":
        resp = spotify._call("PUT", "/me/player/pause" if playing else "/me/player/play")
    else:
        resp = spotify._call("POST", f"/me/player/{action}")
    return resp.status_code in (200, 202, 204)  # 403: needs Premium


def _windows_control(action: str, position_ms: int) -> bool:
    from . import pc_control as pc

    if not pc.IS_WINDOWS:
        return False
    if action != "seek":
        pc.media(action)
        return True
    for s in pc._sessions():
        if "spotify" in (s.source_app_user_model_id or "").lower():
            # Windows counts in steps of 100 nanoseconds.
            pc._run_async(s.try_change_playback_position_async(max(0, position_ms) * 10_000))
            return True
    return False


def control(action: str, position_ms: int = 0, playing: bool = True) -> bool:
    """Previous / play-pause / next / jump to a moment, from the Music theme's buttons."""
    if action not in _ACTIONS:
        return False
    tries = [lambda: _mac_control(action, position_ms)] if IS_MAC else []
    tries += [lambda: _web_control(action, position_ms, playing)]
    if not IS_MAC:
        tries += [lambda: _windows_control(action, position_ms)]
    for attempt in tries:
        try:
            if attempt():
                return True
        except Exception as exc:
            log.info("Music %s failed one way (%s), trying the next", action, exc)
    return False
