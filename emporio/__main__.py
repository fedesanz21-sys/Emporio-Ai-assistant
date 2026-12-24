"""Start Emporio:  python -m emporio   (or double-click run.command on a Mac, run.bat on Windows)

Options:
  --google-login   sign in to Google once (Gmail + Classroom)
  --google-login --school   sign in a separate school account just for Classroom
  --spotify-login  connect Spotify Premium so he can play any song
  --browser        open the UI in the normal browser instead of the app window
  --check          check the setup and exit
  --download-model download the speech model now (setup does this once)
"""

from __future__ import annotations

import logging
import socket
import sys
import threading
import time
import webbrowser
from logging.handlers import RotatingFileHandler

from .config import SCRIPT_EXT, settings


def _fix_mac_certificates() -> None:
    """Python from python.org on a Mac ships without root certificates, which
    breaks HTTPS for the free voice and weather. Point it at certifi's bundle."""
    if sys.platform != "darwin":
        return
    import os
    try:
        import certifi
    except ImportError:
        return
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())


_fix_mac_certificates()


def _setup_logging() -> None:
    handlers: list[logging.Handler] = [
        RotatingFileHandler(settings.log_file, maxBytes=2_000_000, backupCount=2, encoding="utf-8")
    ]
    if sys.stderr is not None:  # pythonw has no console
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
    )


def _port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def _check() -> int:
    from . import google_services as google

    ok = True

    def line(good: bool, label: str, fix: str = "") -> None:
        nonlocal ok
        ok = ok and good
        print(("  OK   " if good else "  !!   ") + label + ("" if good else f"  ->  {fix}"))

    print("Emporio setup check")
    from .brain import brain_label, make_brain

    line(bool(settings.active_brain), f"AI brain: {brain_label()}",
         "put a free GEMINI_API_KEY in .env (edit_settings opens it)")
    if settings.active_brain:
        # Ask one real question, so problems like a bad key or no credit show up here.
        try:
            reply = make_brain().respond("Reply with just the word OK.")
            works = "ok" in reply.lower() and len(reply) < 40
            line(works, "AI answers", reply)
        except Exception as exc:
            line(False, "AI answers", str(exc))
    from . import leo
    from .voice import voice_name

    line(leo.on() or not leo.wanted(), f"Voice: {voice_name()}",
         "Leo isn't downloaded yet. Emporio gets him by himself the next time he starts")
    line(settings.google_credentials_file.exists(), "Google credentials.json", "see README: Connect Google")
    line(google.is_connected(), "Google signed in", f"run connect_google.{SCRIPT_EXT}")
    line(
        bool(settings.spotify_client_id) and settings.spotify_token_file.exists(),
        "Spotify Premium control (optional)",
        "see README: Play any song by voice",
    )
    try:
        from . import weather

        w = weather.forecast(1)
        line(True, f"Weather: {w['now']['temp']}° and {w['now']['summary'].lower()} in {w['city']}")
    except Exception as exc:
        line(False, "Weather", str(exc))
    try:
        import sounddevice as sd

        dev = sd.query_devices(kind="input")
        line(True, f"Microphone: {dev['name']}")
    except Exception as exc:
        line(False, "Microphone", str(exc))
    if settings.cancel_music and sys.platform == "darwin":
        from .echo import try_mac_sound

        line(*try_mac_sound())
    return 0 if ok else 1


def main() -> int:
    args = set(sys.argv[1:])
    if "--google-login" in args:
        from . import google_setup

        return google_setup.run(school_account="--school" in args)
    if "--download-model" in args:
        from . import speech

        if settings.speech_model != "whisper":
            speech.download_parakeet(show=True)
        # Loading it once also shows how quick it is here, and gets Whisper if it's needed.
        engine = speech.load()
        print(f"  Speech model ready: {engine.name}.")
        from . import leo

        if leo.wanted():
            print("  Downloading Leo, Emporio's voice (one time)...")
            print("  Voice ready." if leo.download(show=True) else
                  "  Couldn't get it now. Emporio will try again when he starts.")
        return 0
    if "--spotify-login" in args:
        from . import spotify

        spotify.login()
        return 0
    if "--check" in args:
        return _check()

    _setup_logging()
    log = logging.getLogger("emporio")
    url = f"http://127.0.0.1:{settings.port}/"

    if _port_busy(settings.port):
        log.info("Emporio is already running; opening its window in the browser.")
        webbrowser.open(url)
        return 0

    import uvicorn

    from .core import Emporio
    from .server import create_app

    emporio = Emporio()
    server = uvicorn.Server(
        uvicorn.Config(
            create_app(emporio),
            host="127.0.0.1",
            port=settings.port,
            log_level="warning",
            log_config=None,
        )
    )
    thread = threading.Thread(target=server.run, name="server", daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)

    if "--browser" in args:
        webbrowser.open(url)
        thread.join()
        return 0

    try:
        import webview
    except ImportError:
        log.warning("pywebview not installed; using the browser instead.")
        webbrowser.open(url)
        thread.join()
        return 0

    from .window import WindowApi

    api = WindowApi()
    window = webview.create_window(
        settings.assistant_name,
        url,
        width=1280,
        height=800,
        min_size=(900, 600),
        frameless=True,
        easy_drag=False,
        background_color="#060608",
        js_api=api,
    )
    api.window = window
    webview.start()
    server.should_exit = True
    return 0


if __name__ == "__main__":
    sys.exit(main())
