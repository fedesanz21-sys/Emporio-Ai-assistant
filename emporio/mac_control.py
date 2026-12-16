"""Actions on a Mac: open and quit apps, control Spotify / Music and the volume.

Uses `open -a` and AppleScript (osascript). The first time Emporio controls an
app, macOS asks once for permission ("Terminal wants to control Spotify")."""

from __future__ import annotations

import logging
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

log = logging.getLogger("emporio.mac")

_APP_DIRS = [
    Path("/Applications"),
    Path("/Applications/Utilities"),
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
    Path.home() / "Applications",
]
# Names people say -> the app's real name on macOS.
_ALIASES = {
    "chrome": "Google Chrome",
    "google chrome": "Google Chrome",
    "vs code": "Visual Studio Code",
    "vscode": "Visual Studio Code",
    "code": "Visual Studio Code",
    "settings": "System Settings",
    "system preferences": "System Settings",
    "files": "Finder",
    "file explorer": "Finder",
    "explorer": "Finder",
    "word": "Microsoft Word",
    "excel": "Microsoft Excel",
    "powerpoint": "Microsoft PowerPoint",
    "teams": "Microsoft Teams",
    "whatsapp": "WhatsApp",
    "apple music": "Music",
    "itunes": "Music",
    "terminal": "Terminal",
    "calculator": "Calculator",
    "notes": "Notes",
}
# Never quit these: Emporio itself runs inside Terminal/Python.
_PROTECTED = {"finder", "terminal", "python", "python3", "emporio", "loginwindow", "dock", "systemuiserver"}
# Apps that are fine to force-quit if they ignore a normal quit.
_SAFE_FORCE = {"spotify", "discord", "steam", "music", "whatsapp", "telegram"}

_cache: tuple[float, list[str]] | None = None


def osascript(script: str, timeout: int = 15) -> str:
    out = subprocess.run(
        ["osascript", "-e", script], capture_output=True, text=True, timeout=timeout
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or "AppleScript failed")
    return out.stdout.strip()


def _as_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def installed_apps() -> list[str]:
    global _cache
    if _cache and time.time() - _cache[0] < 600:
        return _cache[1]
    names: set[str] = set()
    for d in _APP_DIRS:
        try:
            for p in d.iterdir():
                if p.suffix == ".app":
                    names.add(p.stem)
                elif p.is_dir() and not p.name.startswith("."):
                    # one level of folders, e.g. /Applications/Microsoft Office/...
                    for q in p.glob("*.app"):
                        names.add(q.stem)
        except OSError:
            continue
    apps = sorted(names)
    _cache = (time.time(), apps)
    return apps


def _resolve(name: str) -> str | None:
    from .pc_control import _best_match

    key = name.strip().lower()
    key = _ALIASES.get(key, key)
    return _best_match(key, installed_apps())


def is_installed(app: str) -> bool:
    return app.lower() in {a.lower() for a in installed_apps()}


def is_running(app: str) -> bool:
    # Only ask AppleScript about apps that exist: an unknown name makes macOS
    # pop up a "Where is ...?" dialog.
    if not is_installed(app):
        return False
    try:
        return osascript(f"application {_as_string(app)} is running") == "true"
    except Exception:
        return False


def open_app(name: str) -> str:
    app = _resolve(name)
    if not app:
        return (
            f"I couldn't find an app called '{name}' on this Mac. "
            "Ask the user for the exact name as it shows in Applications."
        )
    subprocess.Popen(["open", "-a", app])
    return f"Opened {app}."


def close_app(name: str) -> str:
    app = _resolve(name)
    if not app:
        return f"No app matches '{name}'."
    if app.lower() in _PROTECTED:
        return f"I won't quit {app}: I need it to keep running."
    if not is_running(app):
        return f"{app} isn't open."
    try:
        # A normal quit, like Cmd+Q, so apps can ask to save first.
        osascript(f"tell application {_as_string(app)} to quit", timeout=20)
    except Exception as exc:
        log.info("Quit %s failed: %s", app, exc)
    for _ in range(12):  # up to 3 seconds, but usually done in a fraction of that
        time.sleep(0.25)
        if not is_running(app):
            return f"Closed {app}."
    if app.lower() in _SAFE_FORCE:
        subprocess.run(["pkill", "-x", app], capture_output=True)
        return f"Closed {app}."
    return f"Asked {app} to quit. It may be asking to save something on screen."


# --------------------------------------------------------------- music


def _player() -> str | None:
    for app in ("Spotify", "Music"):
        if is_running(app):
            return app
    return None


def media(action: str, steps: int = 5) -> str:
    steps = max(1, min(int(steps), 25))
    if action in {"volume_up", "volume_down"}:
        delta = steps * 2 if action == "volume_up" else -steps * 2
        osascript(
            "set v to output volume of (get volume settings)\n"
            f"set volume output volume (v + {delta})"
        )
        return f"Volume {'up' if delta > 0 else 'down'}."
    if action == "mute":
        osascript("set volume output muted (not (output muted of (get volume settings)))")
        return "Toggled mute."
    player = _player()
    if not player:
        return "Nothing is playing: Spotify and Music are both closed."
    command = {
        "play_pause": "playpause",
        "next": "next track",
        "previous": "previous track",
        "stop": "pause",
    }[action]
    osascript(f"tell application {_as_string(player)} to {command}")
    return f"Done: {action.replace('_', ' ')} on {player}."


def resume() -> str:
    """Press play (not play/pause) on whichever player is open."""
    player = _player()
    if not player:
        return "Nothing is playing: Spotify and Music are both closed."
    osascript(f"tell application {_as_string(player)} to play")
    return f"Playing on {player}."


def _frontmost():
    """The app in front right now (no permission needed), to give the screen back to it."""
    try:
        from AppKit import NSWorkspace  # comes with pywebview on a Mac

        return NSWorkspace.sharedWorkspace().frontmostApplication()
    except Exception:
        return None


def _give_back_focus(app) -> None:
    """Spotify jumps to the front when it starts a song: put back what you were using."""
    if app is None:
        return
    try:
        if (app.localizedName() or "").lower() != "spotify":
            app.activateWithOptions_(1 << 1)  # NSApplicationActivateIgnoringOtherApps
    except Exception:
        log.debug("Couldn't give the focus back", exc_info=True)


def _playing(found: dict) -> str:
    from . import spotify as sp

    kind = "" if found.get("type") == "track" else f"the {found.get('type')} "
    return f"Playing {kind}{sp.label(found)} on Spotify."


def play_spotify_uri(uri: str) -> None:
    """Start a song (or album / playlist) in the Spotify app. Works without Premium."""
    osascript(f'tell application "Spotify" to play track {_as_string(uri)}', timeout=10)


def _start_spotify() -> None:
    was_running = is_running("Spotify")
    if was_running:
        return
    subprocess.Popen(["open", "-g", "-a", "Spotify"])  # -g: open without jumping in front
    for _ in range(30):
        time.sleep(0.5)
        if is_running("Spotify"):
            break
    time.sleep(2.0)  # the app needs a moment before it takes commands


def spotify(query: str = "", kind: str = "any") -> str:
    from concurrent.futures import ThreadPoolExecutor

    from . import spotify as sp

    if not is_installed("Spotify"):
        return "Spotify isn't installed on this Mac. It's free at spotify.com/download."
    query = query.strip()
    if not query:
        _start_spotify()
        try:
            osascript('tell application "Spotify" to play')
            return "Opened Spotify and started the music."
        except Exception as exc:
            return f"Opened Spotify, but couldn't press play ({exc}). macOS may be asking for permission."

    front = _frontmost()
    # Look the song up while Spotify opens, so neither waits for the other.
    with ThreadPoolExecutor(max_workers=1) as pool:
        lookup = pool.submit(sp.find, query, kind)
        _start_spotify()
        try:
            found = lookup.result(timeout=15)
        except Exception as exc:
            log.warning("Couldn't look up %r: %s", query, exc)
            found = None

    if found:
        # With Spotify Premium + connect_spotify, the Web API plays it; otherwise (or if
        # that's refused) the Spotify app itself is told to play it.
        if sp.configured():
            try:
                if sp.play_uri(found["uri"]) in (200, 202, 204):
                    return _playing(found)
            except Exception as exc:
                log.info("Spotify Web API play failed (%s); asking the app", exc)
        try:
            play_spotify_uri(found["uri"])
            _give_back_focus(front)
            return _playing(found)
        except Exception as exc:
            log.warning("Spotify app didn't play %s: %s", found["uri"], exc)
            return (f"Found {sp.label(found)}, but Spotify didn't start it ({exc}). macOS may be "
                    "asking for permission to control Spotify: click OK and ask again.")
    subprocess.Popen(["open", "spotify:search:" + quote(query)])
    return (f"Opened Spotify search for '{query}': I couldn't find the exact song, "
            "so the user picks it from the results.")


def now_playing() -> str:
    for app in ("Spotify", "Music"):
        if not is_running(app):
            continue
        try:
            out = osascript(
                f'tell application "{app}"\n'
                '  if player state is playing then\n'
                '    return (name of current track) & " by " & (artist of current track)\n'
                "  else\n"
                '    return "paused"\n'
                "  end if\n"
                "end tell"
            )
        except Exception:
            continue
        if out and out != "paused":
            return f"{out} ({app})."
        if out == "paused":
            return f"{app} is open but paused."
    return "Nothing is playing right now."
