"""Optional Spotify Web API control, so Emporio can start a specific song,
artist, album or playlist. Needs Spotify Premium and your own free Spotify
developer app (README: "Play any song by voice")."""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import logging
import secrets
import threading
import time
import urllib.parse
import webbrowser
from typing import Any

import requests

from .config import SCRIPT_EXT, settings

log = logging.getLogger("emporio.spotify")

REDIRECT_URI = "http://127.0.0.1:8888/callback"
SCOPES = (
    "user-modify-playback-state user-read-playback-state user-read-currently-playing "
    "playlist-read-private playlist-read-collaborative"
)
API = "https://api.spotify.com/v1"


class SpotifyUnavailable(RuntimeError):
    pass


def configured() -> bool:
    return bool(settings.spotify_client_id) and settings.spotify_token_file.exists()


# ------------------------------------------------------------------- sign-in


def login() -> None:
    """One-time sign-in in the browser (PKCE, no secret needed)."""
    if not settings.spotify_client_id:
        raise SystemExit("Add SPOTIFY_CLIENT_ID to .env first (see README).")
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .decode()
        .rstrip("=")
    )
    state = secrets.token_urlsafe(16)
    result: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if qs.get("state", [""])[0] == state:
                result.update({k: v[0] for k, v in qs.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            ok = "code" in result
            self.wfile.write(
                (
                    "<body style='background:#060608;color:#f1dfb4;font-family:sans-serif;"
                    "display:grid;place-items:center;height:100vh'><h2>"
                    + ("Spotify connected. You can close this tab." if ok else "Sign-in failed.")
                    + "</h2></body>"
                ).encode()
            )

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 8888), Handler)
    url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode(
        {
            "client_id": settings.spotify_client_id,
            "response_type": "code",
            "redirect_uri": REDIRECT_URI,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
            "scope": SCOPES,
            "state": state,
        }
    )
    print("Opening Spotify sign-in in your browser...")
    webbrowser.open(url)
    deadline = time.time() + 300
    server.timeout = 1
    while "code" not in result and "error" not in result and time.time() < deadline:
        server.handle_request()
    server.server_close()
    if "code" not in result:
        raise SystemExit(f"Spotify sign-in didn't finish ({result.get('error', 'timed out')}).")
    resp = requests.post(
        "https://accounts.spotify.com/api/token",
        data={
            "grant_type": "authorization_code",
            "code": result["code"],
            "redirect_uri": REDIRECT_URI,
            "client_id": settings.spotify_client_id,
            "code_verifier": verifier,
        },
        timeout=15,
    )
    resp.raise_for_status()
    _save(resp.json())
    print("Spotify connected. Emporio can now play any song you ask for.")


def _save(tok: dict[str, Any]) -> None:
    old = _load_raw()
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    if "refresh_token" not in tok and old.get("refresh_token"):
        tok["refresh_token"] = old["refresh_token"]
    settings.spotify_token_file.write_text(json.dumps(tok), encoding="utf-8")


def _load_raw() -> dict[str, Any]:
    try:
        return json.loads(settings.spotify_token_file.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


_lock = threading.Lock()


def _token() -> str:
    with _lock:
        tok = _load_raw()
        if not tok:
            raise SpotifyUnavailable(f"Spotify isn't connected (run connect_spotify.{SCRIPT_EXT}).")
        if time.time() < tok.get("expires_at", 0):
            return tok["access_token"]
        resp = requests.post(
            "https://accounts.spotify.com/api/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tok["refresh_token"],
                "client_id": settings.spotify_client_id,
            },
            timeout=15,
        )
        if resp.status_code != 200:
            raise SpotifyUnavailable(f"Spotify sign-in expired. Run connect_spotify.{SCRIPT_EXT} again.")
        _save(resp.json())
        return _load_raw()["access_token"]


def _call(method: str, path: str, **kw) -> requests.Response:
    headers = {"Authorization": f"Bearer {_token()}"}
    return requests.request(method, API + path, headers=headers, timeout=15, **kw)


# ------------------------------------------------------------------- playback


def search(query: str, kind: str) -> dict[str, Any] | None:
    types = {"track", "artist", "album", "playlist"}
    order = [kind] if kind in types else ["track", "artist", "playlist", "album"]
    resp = _call("GET", "/search", params={"q": query, "type": ",".join(order), "limit": 3})
    resp.raise_for_status()
    data = resp.json()
    for t in order:
        items = [i for i in (data.get(t + "s", {}) or {}).get("items", []) if i]
        if items:
            item = items[0]
            who = ""
            if t in {"track", "album"}:
                who = ", ".join(a["name"] for a in item.get("artists", []))
            elif t == "playlist":
                who = (item.get("owner") or {}).get("display_name", "")
            return {"type": t, "uri": item["uri"], "name": item["name"], "by": who}
    return None


def _device_id() -> str | None:
    resp = _call("GET", "/me/player/devices")
    if resp.status_code != 200:
        return None
    devices = resp.json().get("devices", [])
    if not devices:
        return None
    active = [d for d in devices if d.get("is_active")]
    computer = [d for d in devices if d.get("type") == "Computer"]
    return (active or computer or devices)[0]["id"]


def _wait_for_device() -> str | None:
    for _ in range(10):  # the desktop app needs a few seconds to show up after launching
        device = _device_id()
        if device:
            return device
        time.sleep(1.0)
    return None


def play_uri(uri: str) -> int:
    """Start a track (spotify:track:...) or a playlist/album/artist. Returns the HTTP status
    (0 when no Spotify app is ready). Needs Spotify Premium."""
    device = _wait_for_device()
    if not device:
        return 0
    body = {"uris": [uri]} if uri.startswith("spotify:track:") else {"context_uri": uri}
    return _call("PUT", "/me/player/play", params={"device_id": device}, json=body).status_code


def deezer_queries(query: str) -> list[str]:
    """'Passion Fruit by Drake' -> an exact title + artist search first, then the plain words.
    ('Stand by Me' still works: the plain search comes next.)"""
    import re

    q = re.sub(r"\s+", " ", query).strip(" .,!?")
    out = []
    m = re.fullmatch(r"(.+?)\s+by\s+(.+)", q, flags=re.I)
    if m:
        out.append(f'track:"{m.group(1)}" artist:"{m.group(2)}"')
    if q:
        out.append(q)
    return out


def find_free(query: str) -> dict[str, Any] | None:
    """Find a song's Spotify link without signing in to Spotify.

    Deezer's open search finds the song (no account needed), and song.link turns it
    into the same song on Spotify. Takes about half a second."""
    import re

    hit = None
    for q in deezer_queries(query):
        resp = requests.get("https://api.deezer.com/search", params={"q": q, "limit": 1}, timeout=5)
        resp.raise_for_status()
        items = resp.json().get("data") or []
        if items:
            hit = items[0]
            break
    if not hit:
        return None
    link = hit.get("link") or f"https://www.deezer.com/track/{hit.get('id')}"
    resp = requests.get("https://api.song.link/v1-alpha.1/links",
                        params={"url": link, "userCountry": "ES"}, timeout=6)
    resp.raise_for_status()
    spot = (resp.json().get("linksByPlatform") or {}).get("spotify") or {}
    uri = spot.get("nativeAppUriDesktop") or ""
    if not uri.startswith("spotify:track:"):
        m = re.search(r"track/([A-Za-z0-9]{10,})", spot.get("url", ""))
        if not m:
            return None
        uri = f"spotify:track:{m.group(1)}"
    return {"type": "track", "uri": uri, "name": hit.get("title", query),
            "by": (hit.get("artist") or {}).get("name", "")}


def find(query: str, kind: str = "any") -> dict[str, Any] | None:
    """The best match on Spotify: with his Spotify sign-in if connected, else the free way."""
    if configured():
        try:
            found = search(query, kind)
            if found:
                return found
        except Exception as exc:
            log.warning("Spotify search failed (%s); trying without sign-in", exc)
    if kind in ("playlist",):
        return None  # playlists can only be found with his Spotify sign-in
    return find_free(query)


def label(found: dict[str, Any]) -> str:
    return found["name"] + (f" by {found['by']}" if found.get("by") else "")


def play(query: str, kind: str = "any") -> str:
    found = search(query, kind)
    if not found:
        return f"Spotify found nothing for '{query}'."
    status = play_uri(found["uri"])
    if status == 0:
        return "Spotify is open but not ready yet. Try again in a few seconds."
    if status in (200, 202, 204):
        label = f"{found['name']}" + (f" by {found['by']}" if found["by"] else "")
        return f"Playing the {found['type']} {label} on Spotify."
    if status == 403:
        return "Spotify refused: playing a chosen song needs Spotify Premium."
    return f"Spotify error {status}."


# ------------------------------------------------------------------ playlists


def squash(name: str) -> str:
    """'Lock In', 'LOCK-IN', 'lockin 🔒' -> 'lockin'."""
    import unicodedata

    text = unicodedata.normalize("NFKD", name.lower())
    return "".join(c for c in text if c.isalnum() and not unicodedata.combining(c))


def playlist_uri(link: str) -> str | None:
    """A playlist share link or URI -> 'spotify:playlist:<id>'."""
    import re

    m = re.search(r"playlist[/:]([A-Za-z0-9]{10,})", link or "")
    return f"spotify:playlist:{m.group(1)}" if m else None


def find_my_playlist(name: str) -> dict[str, str] | None:
    """One of his own (or followed) playlists by name. Exact name first, then a
    playlist whose name contains it ('Lock In 🔒' for 'lock in')."""
    want = squash(name)
    if not want:
        return None
    partial: dict[str, str] | None = None
    for page in range(20):  # 50 per page, up to 1000 playlists
        resp = _call("GET", "/me/playlists", params={"limit": 50, "offset": page * 50})
        if resp.status_code in (401, 403):
            raise SpotifyUnavailable(
                f"Spotify needs permission to see your playlists: run connect_spotify.{SCRIPT_EXT} once more."
            )
        resp.raise_for_status()
        data = resp.json()
        for item in data.get("items") or []:
            if not item or not item.get("uri"):
                continue
            got = squash(item.get("name", ""))
            if got == want:
                return {"uri": item["uri"], "name": item["name"]}
            if partial is None and want in got:
                partial = {"uri": item["uri"], "name": item["name"]}
        if not data.get("next"):
            break
    return partial
