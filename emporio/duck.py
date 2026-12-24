"""Turn the music down while Emporio listens, so song lyrics don't get mixed into
what you say, and bring it back when he's done.

Only the player's own volume changes (Spotify's or Music's slider), never the Mac's
volume, so his voice stays as loud as before. On a Mac this uses AppleScript; on other
systems it does nothing.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Callable

from .config import DATA_DIR, IS_MAC, settings

log = logging.getLogger("emporio.duck")

PLAYERS = ("Spotify", "Music")
_SAVED = DATA_DIR / "ducked.json"  # so a crash never leaves the music stuck quiet
# The song itself can sound like "still talking" to the mic, so that only keeps the
# music down this much longer...
_TALK_HOLD_S = 6.0
# ...and however it was turned down, it comes back this long after his name was last
# heard, unless he's thinking or answering.
_MAX_DOWN_S = 20.0


def _osascript(script: str) -> str:
    from .mac_control import osascript

    return osascript(script, timeout=5)


def _players() -> list[str]:
    from .mac_control import is_installed

    return [p for p in PLAYERS if is_installed(p)]


def _check_script(apps: list[str]) -> str:
    """One AppleScript run that says which players are playing right now."""
    lines = ['set out to ""']
    for app in apps:
        lines += [
            f'if application "{app}" is running then',
            f'  tell application "{app}"',
            f'    if player state is playing then set out to out & "{app},"',
            "  end tell",
            "end if",
        ]
    lines.append("return out")
    return "\n".join(lines)


def _duck_script(apps: list[str], level: float) -> str:
    """Turn every playing player down to level x its volume; returns 'App=old;' pairs."""
    lines = ['set out to ""']
    for app in apps:
        lines += [
            f'if application "{app}" is running then',
            f'  tell application "{app}"',
            "    if player state is playing then",
            "      set v to sound volume",
            f"      set sound volume to ((v * {level:.3f}) as integer)",
            f'      set out to out & "{app}=" & v & ";"',
            "    end if",
            "  end tell",
            "end if",
        ]
    lines.append("return out")
    return "\n".join(lines)


def parse_volumes(out: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for part in out.split(";"):
        app, _, vol = part.strip().partition("=")
        if app in PLAYERS and vol.strip().isdigit():
            found[app] = int(vol)
    return found


class Ducker:
    """duck() when he hears his name, release() when he's done answering."""

    def __init__(self, busy: Callable[[], bool] | None = None, run: Callable[[str], str] | None = None,
                 answering: Callable[[], bool] | None = None):
        self.enabled = IS_MAC and settings.duck_music
        self._run = run or _osascript
        self._busy = busy or (lambda: False)  # True while you're still talking
        self._answering = answering or (lambda: False)  # True while he thinks or speaks
        self._down_at = 0.0  # when his name was last heard (turned down / kept down)
        self._release_at = 0.0  # when the music was first due back
        self._watchdog: threading.Timer | None = None
        self._lock = threading.Lock()
        self._saved: dict[str, int] = {}
        self._timer: threading.Timer | None = None
        self.playing = False
        self.checked_at = 0.0
        self._starting = False  # a duck() is on its way (duck_soon)

    # ---------------------------------------------------------- is music on?

    def refresh(self) -> bool:
        """Ask the players whether music is playing (about 0.1 s)."""
        if not self.enabled:
            return False
        try:
            apps = _players()
            self.playing = bool(apps) and bool(self._run(_check_script(apps)).strip())
        except Exception:
            log.debug("Couldn't check the music", exc_info=True)
            self.playing = False
        self.checked_at = time.time()
        return self.playing

    def refresh_soon(self) -> None:
        """Check in the background (called the moment you start talking)."""
        if self.enabled and time.time() - self.checked_at > 1.0:
            threading.Thread(target=self.refresh, name="duck-check", daemon=True).start()

    def music_on(self) -> bool:
        """Music is playing, or he already turned it down for you."""
        return self.enabled and (self.playing or bool(self._saved))

    # ------------------------------------------------------------ down / up

    def duck(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._starting = False
            self._down_at = time.time()
            self._release_at = 0.0
            if self._saved:
                self._cancel_timer()  # you're talking to him again: keep it down
                return
            try:
                apps = _players()
                found = parse_volumes(self._run(_duck_script(apps, settings.duck_level))) if apps else {}
            except Exception:
                log.debug("Couldn't turn the music down", exc_info=True)
                return
            if found:
                self._saved = found
                self._remember(found)
                self._start_watchdog()
                log.info("Music down while listening: %s", found)

    def duck_soon(self) -> None:
        if not self.enabled:
            return
        self._starting = True
        threading.Thread(target=self.duck, name="duck", daemon=True).start()

    def release(self, after: float = 1.5) -> None:
        """Bring the music back in a moment, unless you start talking again first."""
        if not self.enabled:
            return
        with self._lock:
            if not self._saved and not self._starting:
                return
            if not self._release_at:
                self._release_at = time.time() + after
            self._cancel_timer()
            self._timer = threading.Timer(after, self._release_when_quiet)
            self._timer.daemon = True
            self._timer.start()

    def _release_when_quiet(self) -> None:
        with self._lock:
            self._timer = None
            if not self._release_at:
                self._release_at = time.time()
            due = self._release_at
        if self._answering():
            self.release(1.0)  # he's still on it: keep it down
            return
        if self._busy() and time.time() - due < _TALK_HOLD_S:
            self.release(1.0)  # you're still talking: keep it down
            return
        self.restore()

    def _start_watchdog(self) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
        self._watchdog = threading.Timer(5.0, self._check_stuck)
        self._watchdog.daemon = True
        self._watchdog.start()

    def _check_stuck(self) -> None:
        """Never leave the song quiet for nothing: a missed "bring it back" can't keep it
        silent for long."""
        with self._lock:
            self._watchdog = None
            if not self._saved:
                return
            stuck = time.time() - self._down_at >= _MAX_DOWN_S
        if stuck and not self._answering():
            log.info("Music was down with nothing happening; bringing it back")
            self.restore()
            return
        with self._lock:
            if self._saved:
                self._start_watchdog()

    def restore(self) -> None:
        with self._lock:
            self._cancel_timer()
            if self._watchdog is not None:
                self._watchdog.cancel()
                self._watchdog = None
            self._release_at = 0.0
            saved, self._saved = self._saved, {}
        if saved:
            self._set(saved)
        self._forget()

    def _set(self, volumes: dict[str, int]) -> None:
        lines = []
        for app, vol in volumes.items():
            lines += [
                f'if application "{app}" is running then',
                f'  tell application "{app}" to set sound volume to {int(vol)}',
                # Spotify rounds down: without this the music got 1% quieter every time.
                f'  tell application "{app}"',
                f"    if sound volume < {int(vol)} then set sound volume to {min(100, int(vol) + 1)}",
                "  end tell",
                "end if",
            ]
        try:
            self._run("\n".join(lines))
            log.info("Music back up: %s", volumes)
        except Exception:
            log.debug("Couldn't bring the music back", exc_info=True)

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    # ------------------------------------------------------ crash safety

    @staticmethod
    def _remember(volumes: dict[str, int]) -> None:
        try:
            _SAVED.write_text(json.dumps(volumes), encoding="utf-8")
        except OSError:
            pass

    @staticmethod
    def _forget() -> None:
        try:
            _SAVED.unlink(missing_ok=True)
        except OSError:
            pass

    def recover(self) -> None:
        """At start: if he was closed while the music was down, bring it back."""
        if not self.enabled:
            return
        try:
            volumes = {k: int(v) for k, v in json.loads(_SAVED.read_text(encoding="utf-8")).items()
                       if k in PLAYERS}
        except (OSError, ValueError, AttributeError):
            return
        if volumes:
            self._set(volumes)
        self._forget()
