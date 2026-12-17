"""Step-by-step helper that connects Gmail and Classroom (connect_google.command).

Google makes every personal app create its own free "client" in Google Cloud.
This walks through it one small step at a time: it opens each page in the
browser, says exactly what to click, finds the downloaded file by itself and
then signs in. If the client file is already there, it goes straight to sign-in.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
import webbrowser
from pathlib import Path

from .config import SCRIPT_EXT, settings

CONSOLE = "https://console.cloud.google.com"
STEPS = [
    (
        f"{CONSOLE}/projectcreate",
        "Make a project",
        [
            "Sign in with the Google account you use for Gmail if it asks.",
            "Project name: Emporio. Leave the rest as it is.",
            "Click CREATE and wait a few seconds until it's made.",
        ],
    ),
    (
        f"{CONSOLE}/flows/enableapi?apiid=gmail.googleapis.com,classroom.googleapis.com",
        "Turn on Gmail and Classroom",
        [
            "At the top, check that the project says Emporio.",
            "Click NEXT, then ENABLE.",
        ],
    ),
    (
        f"{CONSOLE}/auth/overview",
        "Tell Google the app's name",
        [
            "Click GET STARTED.",
            "App name: Emporio. Support email: pick your email. NEXT.",
            "Audience: External. NEXT.",
            "Contact email: your email again. NEXT.",
            "Tick 'I agree', then CONTINUE and CREATE.",
        ],
    ),
    (
        f"{CONSOLE}/auth/audience",
        "Let your account in",
        [
            "Click PUBLISH APP, then CONFIRM.",
            "(This stops Google from signing you out every week.)",
            "If it won't let you: under 'Test users' click ADD USERS and type your",
            "Gmail address (and your school address if Classroom is on it). SAVE.",
        ],
    ),
    (
        f"{CONSOLE}/auth/clients/create",
        "Make the key file",
        [
            "Application type: Desktop app. Name: Emporio.",
            "Click CREATE.",
            "In the box that pops up, click DOWNLOAD JSON. (Do it now: Google",
            "only lets you download it from that box.)",
        ],
    ),
]


def _say(text: str = "") -> None:
    print("  " + text if text else "")


def _wait(prompt: str = "Done? Press Enter") -> str:
    try:
        return input(f"  {prompt}: ").strip()
    except (EOFError, OSError):  # no keyboard attached (started from Emporio's window)
        return ""


def _is_client_file(path: Path) -> bool:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False
    return isinstance(data, dict) and ("installed" in data or "web" in data)


def _is_desktop_client(path: Path) -> bool:
    try:
        return "installed" in json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return False


def _clean_dropped_path(text: str) -> Path:
    """A file dragged into Terminal arrives quoted or with '\\ ' for spaces."""
    text = text.strip().strip("'\"")
    if not sys.platform.startswith("win"):
        text = text.replace("\\ ", " ")
    return Path(text).expanduser()


def find_downloaded_client(since: float = 0.0, folders: list[Path] | None = None) -> Path | None:
    """The newest client_secret*.json in Downloads (or the Desktop), made after `since`."""
    folders = folders or [Path.home() / "Downloads", Path.home() / "Desktop"]
    found: list[Path] = []
    for folder in folders:
        if folder.is_dir():
            found += [p for p in folder.glob("client_secret*.json") if p.stat().st_mtime >= since]
    found = [p for p in found if _is_client_file(p)]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def install_client(path: Path) -> None:
    shutil.copyfile(path, settings.google_credentials_file)


def _get_client_file(started: float) -> bool:
    """Find the downloaded key file and put it in the Emporio folder."""
    while True:
        found = find_downloaded_client(since=started - 60) or find_downloaded_client()
        if found:
            if not _is_desktop_client(found):
                _say("That key file is for a 'Web application'. Make a new one with")
                _say("type 'Desktop app' (the last page), download it, then press Enter.")
                _wait("Press Enter")
                continue
            install_client(found)
            _say(f"Found it ({found.name}). Saved it as credentials.json.")
            return True
        _say("I can't find the downloaded file in Downloads.")
        _say("Drag the file into this window and press Enter,")
        typed = _wait("or just press Enter to look again (type q to stop)")
        if typed.lower() == "q":
            return False
        if typed:
            path = _clean_dropped_path(typed)
            if path.is_file() and _is_client_file(path):
                install_client(path)
                _say("Got it. Saved it as credentials.json.")
                return True
            _say("That isn't the Google key file. It's called client_secret_....json.")


def _walk_through_cloud() -> bool:
    _say("First, a free 'key' from Google so Emporio may read your mail. About 5 minutes,")
    _say("one page at a time. I open each page; you click what I say here.")
    _say()
    _wait("Press Enter to start")
    started = time.time()
    for number, (url, title, lines) in enumerate(STEPS, 1):
        _say()
        _say(f"Step {number} of {len(STEPS)}: {title}")
        _say("-" * (len(title) + 12))
        webbrowser.open(url)
        for line in lines:
            _say(line)
        _say(f"(If the page didn't open: {url})")
        _wait()
    _say()
    return _get_client_file(started)


def _try_it() -> None:
    from . import google_services as google

    try:
        _say(f"Gmail works: {google.unread_count()} unread emails in your inbox.")
    except Exception as exc:
        _say(f"Gmail didn't answer yet: {google.friendly_error(exc)}")
    try:
        hw = google.homework(7)
        _say(
            f"Classroom works: {len(hw['courses'])} classes, {len(hw['due_soon'])} things due "
            f"this week, {len(hw['overdue'])} overdue."
        )
    except Exception as exc:
        _say(f"Classroom didn't answer: {google.friendly_error(exc)}")
        _say("If Classroom is on a school account, say \"Emporio, connect my school account\".")


def run(school_account: bool = False) -> int:
    from . import google_services as google

    _say()
    _say("EMPORIO  |  Connect Gmail and Classroom")
    _say("---------------------------------------")
    _say()
    secrets = settings.google_credentials_file
    if not (secrets.exists() and _is_client_file(secrets)):
        if school_account:
            _say(f"Run connect_google.{SCRIPT_EXT} first: it makes the key both accounts use.")
            return 1
        if not _walk_through_cloud():
            _say("Stopped. Run this again any time; it starts where you need.")
            return 1
    _say()
    who = "your SCHOOL account" if school_account else "the Google account you use for Gmail"
    _say(f"Last step: a browser window opens. Sign in with {who}.")
    _say("Google says it hasn't verified the app: click Advanced (or Continue),")
    _say("then 'Go to Emporio'. It's your own app, so that's expected.")
    _say("Tick every box it asks about, then Continue.")
    _say()
    try:
        google.login(school_account=school_account)
    except Exception as exc:
        _say(f"Sign-in didn't finish: {google.friendly_error(exc)}")
        return 1
    _say()
    if not school_account:
        _say("Is your Classroom on a DIFFERENT Google account, like a school email?")
        if _wait("Type y for yes, or just press Enter for no").lower().startswith(("y", "s")):
            _say()
            _say("A browser window opens again. This time sign in with your SCHOOL account.")
            _say("Same as before: Advanced, Go to Emporio, tick every box.")
            try:
                google.login(school_account=True)
            except BaseException as exc:
                _say(f"School sign-in didn't finish: {google.friendly_error(Exception(str(exc)))}")
                _say("If your school blocks outside apps, Classroom can't be read. That's the school's setting.")
            _say()
    _try_it()
    _say()
    _say("All set. Say \"Emporio, check my email\" or \"Emporio, any homework?\"")
    return 0
