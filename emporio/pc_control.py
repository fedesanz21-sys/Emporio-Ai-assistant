"""Actions on the Windows PC: open apps and websites, control media playback."""

from __future__ import annotations

import difflib
import json
import logging
import os
import subprocess
import sys
import time
import webbrowser
from typing import Any
from urllib.parse import quote

log = logging.getLogger("emporio.pc")

IS_WINDOWS = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0  # CREATE_NO_WINDOW

# Apps that open best through a URI or a known command.
_ALIASES: dict[str, str] = {
    "spotify": "spotify:",
    "settings": "ms-settings:",
    "calculator": "calc.exe",
    "notepad": "notepad.exe",
    "file explorer": "explorer.exe",
    "explorer": "explorer.exe",
    "files": "explorer.exe",
    "task manager": "taskmgr.exe",
}

_WEBSITES: dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "classroom": "https://classroom.google.com",
    "google classroom": "https://classroom.google.com",
    "netflix": "https://www.netflix.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "instagram": "https://www.instagram.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
}

_start_apps_cache: tuple[float, list[dict[str, str]]] | None = None


def _start_apps() -> list[dict[str, str]]:
    """Every app in the Start menu (desktop and Store apps), via Get-StartApps."""
    global _start_apps_cache
    if _start_apps_cache and time.time() - _start_apps_cache[0] < 600:
        return _start_apps_cache[1]
    if not IS_WINDOWS:
        return []
    try:
        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            creationflags=_NO_WINDOW,
        ).stdout
        data = json.loads(out or "[]")
        apps = data if isinstance(data, list) else [data]
        apps = [a for a in apps if a.get("Name") and a.get("AppID")]
    except Exception as exc:  # pragma: no cover - Windows only
        log.warning("Get-StartApps failed: %s", exc)
        apps = []
    _start_apps_cache = (time.time(), apps)
    return apps


def _best_match(name: str, candidates: list[str]) -> str | None:
    name_l = name.lower().strip()
    lowered = {c.lower(): c for c in candidates}
    if name_l in lowered:
        return lowered[name_l]
    # Prefer names that start with or contain what was asked ("discord" -> "Discord").
    starts = [c for c in candidates if c.lower().startswith(name_l)]
    if starts:
        return min(starts, key=len)
    contains = [c for c in candidates if name_l in c.lower()]
    if contains:
        return min(contains, key=len)
    close = difflib.get_close_matches(name_l, list(lowered), n=1, cutoff=0.72)
    return lowered[close[0]] if close else None


def _launch(target: str) -> None:
    if IS_WINDOWS:
        os.startfile(target)  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


def open_app(name: str) -> str:
    if IS_MAC:
        from . import mac_control

        return mac_control.open_app(name)
    name = name.strip()
    key = name.lower()
    if not key:
        return "No app name given."

    apps = _start_apps()
    match = _best_match(name, [a["Name"] for a in apps]) if apps else None
    if match:
        app_id = next(a["AppID"] for a in apps if a["Name"] == match)
        subprocess.Popen(
            ["explorer.exe", f"shell:AppsFolder\\{app_id}"], creationflags=_NO_WINDOW
        )
        return f"Opened {match}."

    if key in _ALIASES:
        try:
            _launch(_ALIASES[key])
            return f"Opened {name}."
        except OSError as exc:
            return f"Couldn't open {name}: {exc}"

    if key in _WEBSITES:
        webbrowser.open(_WEBSITES[key])
        return f"{name} isn't installed as an app, so I opened it in the browser."

    return (
        f"I couldn't find an app called '{name}' on this PC. "
        "Ask the user for the exact name as it shows in the Start menu."
    )


def open_website(url_or_name: str) -> str:
    target = url_or_name.strip()
    key = target.lower()
    if key in _WEBSITES:
        target = _WEBSITES[key]
    elif not target.startswith(("http://", "https://")):
        if "." in target and " " not in target:
            target = "https://" + target
        else:
            target = "https://www.google.com/search?q=" + quote(target)
    webbrowser.open(target)
    return f"Opened {target}."


# ------------------------------------------------------------- Media keys

_VK = {
    "play_pause": 0xB3,
    "next": 0xB0,
    "previous": 0xB1,
    "stop": 0xB2,
    "volume_up": 0xAF,
    "volume_down": 0xAE,
    "mute": 0xAD,
}


def _press(vk: int, times: int = 1) -> None:
    import ctypes

    keybd_event = ctypes.windll.user32.keybd_event  # type: ignore[attr-defined]
    for _ in range(times):
        keybd_event(vk, 0, 0x1, 0)  # KEYEVENTF_EXTENDEDKEY, key down
        keybd_event(vk, 0, 0x1 | 0x2, 0)  # key up
        time.sleep(0.03)


def media(action: str, steps: int = 5) -> str:
    if IS_MAC:
        from . import mac_control

        return mac_control.media(action.strip().lower(), steps) if action.strip().lower() in _VK else f"Unknown media action '{action}'."
    action = action.strip().lower()
    if action not in _VK:
        return f"Unknown media action '{action}'."
    if not IS_WINDOWS:
        return "Media keys only work on Windows."
    times = max(1, min(int(steps), 25)) if action.startswith("volume") else 1
    _press(_VK[action], times)
    return f"Done: {action.replace('_', ' ')}."


def _spotify_running() -> bool:
    if not IS_WINDOWS:
        return False
    out = subprocess.run(
        ["tasklist", "/FI", "IMAGENAME eq Spotify.exe", "/NH"],
        capture_output=True,
        text=True,
        creationflags=_NO_WINDOW,
    ).stdout
    return "spotify.exe" in out.lower()


def _ensure_spotify_open() -> bool:
    """Open Spotify if needed. Returns True if it was already running."""
    was_running = _spotify_running()
    if not was_running:
        _launch("spotify:")
        for _ in range(20):
            time.sleep(0.5)
            if _spotify_running():
                break
        time.sleep(3.0)
    return was_running


def spotify(query: str = "", kind: str = "any") -> str:
    """Start music. With no query, resume what was playing. With a query, play it
    (Spotify Premium + the connect_spotify script) or open Spotify's search for it."""
    if IS_MAC:
        from . import mac_control

        return mac_control.spotify(query, kind)
    from . import spotify as sp

    if not IS_WINDOWS:
        return "Spotify control only works on Windows."
    query = query.strip()
    if query:
        if sp.configured():
            _ensure_spotify_open()
            try:
                return sp.play(query, kind)
            except Exception as exc:
                log.warning("Spotify API failed: %s", exc)
        _launch("spotify:search:" + quote(query))
        return (
            f"Opened Spotify search for '{query}'. Playing a chosen song by voice needs "
            "Spotify Premium and the connect_spotify script; until then the user taps the result."
        )
    was_running = _ensure_spotify_open()
    if was_running:
        _launch("spotify:")  # bring it to the front
    if session_play("spotify"):
        return "Opened Spotify and started playback."
    if not was_running:
        _press(_VK["play_pause"])
        return "Opened Spotify and pressed play."
    # Spotify was already open and we can't read its state: a toggle could pause it.
    return "Spotify is open and in front. If it isn't playing, ask me to press play."


# ------------------------------------------------------------- Close apps

# Never close these, whatever is asked.
_PROTECTED = {
    "explorer", "python", "pythonw", "dwm", "winlogon", "csrss", "svchost", "lsass",
    "services", "system", "smss", "wininit", "fontdrvhost", "searchhost",
    "startmenuexperiencehost", "shellexperiencehost", "textinputhost", "ctfmon",
    "msedgewebview2", "runtimebroker", "applicationframehost", "sihost", "taskhostw",
}
# Apps that keep running in the tray after their window closes: OK to fully quit.
_TRAY_APPS = {"spotify", "discord", "steam", "steamwebhelper", "epicgameslauncher", "whatsapp", "telegram"}
_NAME_HINTS = {
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge",
    "vs code": "code", "vscode": "code", "visual studio code": "code", "word": "winword",
    "excel": "excel", "powerpoint": "powerpnt", "file explorer": "explorer",
}


def _windows_processes() -> list[dict[str, Any]]:
    out = subprocess.run(
        [
            "powershell", "-NoProfile", "-Command",
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "Get-Process | Where-Object { $_.MainWindowHandle -ne 0 -or "
            "@('Spotify','Discord','steam','Telegram') -contains $_.ProcessName } | "
            "Select-Object Id,ProcessName,MainWindowTitle | ConvertTo-Json -Compress",
        ],
        capture_output=True, text=True, encoding="utf-8", timeout=20, creationflags=_NO_WINDOW,
    ).stdout
    data = json.loads(out or "[]")
    return data if isinstance(data, list) else [data]


def close_app(name: str) -> str:
    if IS_MAC:
        from . import mac_control

        return mac_control.close_app(name)
    if not IS_WINDOWS:
        return "Closing apps only works on Windows."
    key = name.strip().lower()
    key = _NAME_HINTS.get(key, key)
    procs = [p for p in _windows_processes() if p.get("ProcessName", "").lower() not in _PROTECTED]
    pnames = sorted({p["ProcessName"] for p in procs})
    match = _best_match(key, pnames)
    if not match:
        # Try the window titles, e.g. "close YouTube" closes the browser window titled YouTube.
        titled = [p for p in procs if key in (p.get("MainWindowTitle") or "").lower()]
        if titled:
            match = titled[0]["ProcessName"]
    if not match:
        open_names = ", ".join(n for n in pnames[:15])
        return f"No open app matches '{name}'. Open apps: {open_names}."
    # Polite close first (like clicking X), so apps can ask to save work.
    subprocess.run(["taskkill", "/IM", f"{match}.exe"], capture_output=True, creationflags=_NO_WINDOW)
    time.sleep(2.0)
    still = subprocess.run(
        ["tasklist", "/FI", f"IMAGENAME eq {match}.exe", "/NH"],
        capture_output=True, text=True, creationflags=_NO_WINDOW,
    ).stdout.lower()
    if f"{match.lower()}.exe" in still:
        if match.lower() in _TRAY_APPS:
            subprocess.run(["taskkill", "/IM", f"{match}.exe", "/F"], capture_output=True, creationflags=_NO_WINDOW)
            return f"Closed {match}."
        return f"Asked {match} to close. It may be asking to save something on screen."
    return f"Closed {match}."


# ------------------------------------------------------------- PC status


def system_status() -> dict[str, Any]:
    import psutil

    vm = psutil.virtual_memory()
    disk_root = "C:\\" if IS_WINDOWS else "/"
    if IS_MAC and os.path.exists("/System/Volumes/Data"):
        disk_root = "/System/Volumes/Data"  # where your files live on modern macOS
    du = psutil.disk_usage(disk_root)
    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    procs = []
    for p in psutil.process_iter(["name", "memory_info"]):
        try:
            procs.append((p.info["memory_info"].rss, p.info["name"]))
        except (psutil.Error, TypeError, AttributeError):
            continue
    by_name: dict[str, int] = {}
    for rss, n in procs:
        by_name[n] = by_name.get(n, 0) + rss
    top = sorted(by_name.items(), key=lambda x: -x[1])[:5]
    up = time.time() - psutil.boot_time()
    return {
        "cpu_percent": psutil.cpu_percent(interval=0.6),
        "cpu_cores": psutil.cpu_count(),
        "memory_used_percent": vm.percent,
        "memory_used_gb": round(vm.used / 1e9, 1),
        "memory_total_gb": round(vm.total / 1e9, 1),
        "disk_used_percent": du.percent,
        "disk_free_gb": round(du.free / 1e9, 1),
        "battery_percent": round(battery.percent) if battery else None,
        "plugged_in": battery.power_plugged if battery else None,
        "uptime_hours": round(up / 3600, 1),
        "top_memory_apps": [{"app": n, "memory_gb": round(b / 1e9, 2)} for n, b in top],
    }


# ------------------------------------------- Windows media session (optional)


def _run_async(coro):
    import asyncio

    return asyncio.run(coro)


def _sessions():
    from winrt.windows.media.control import (  # type: ignore[import-not-found]
        GlobalSystemMediaTransportControlsSessionManager as Manager,
    )

    async def get():
        mgr = await Manager.request_async()
        return list(mgr.get_sessions())

    return _run_async(get())


def session_play(app_hint: str) -> bool:
    """Press a real 'play' (not a toggle) on an app's media session. False if unavailable."""
    if not IS_WINDOWS:
        return False
    try:
        for _ in range(6):
            for s in _sessions():
                if app_hint.lower() in (s.source_app_user_model_id or "").lower():
                    async def play(sess=s):
                        return await sess.try_play_async()

                    return bool(_run_async(play()))
            time.sleep(1.0)
    except Exception as exc:
        log.info("Media session play unavailable: %s", exc)
    return False


def now_playing() -> str:
    if IS_MAC:
        from . import mac_control

        return mac_control.now_playing()
    if not IS_WINDOWS:
        return "Unavailable on this system."
    try:
        sessions = _sessions()
    except Exception as exc:
        return f"Can't read what's playing on this PC ({exc})."
    if not sessions:
        return "Nothing is playing right now."
    lines = []
    for s in sessions:
        async def props(sess=s):
            return await sess.try_get_media_properties_async()

        try:
            p = _run_async(props())
            status = s.get_playback_info().playback_status
            app = (s.source_app_user_model_id or "").split("!")[0]
            lines.append(f"{p.title} by {p.artist} ({app}, status {int(status)}: 4=playing, 5=paused)")
        except Exception:
            continue
    return "; ".join(lines) or "Nothing is playing right now."
