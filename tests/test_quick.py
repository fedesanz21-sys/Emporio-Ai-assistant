"""Instant commands: matched without the AI, and never guessing."""

from __future__ import annotations

import pytest

from emporio import mac_control as mc
from emporio import pc_control as pc
from emporio import quick


@pytest.fixture
def mac(monkeypatch):
    apps = ["Spotify", "Music", "Google Chrome", "Discord", "Safari", "Mail", "Notes", "Terminal",
            "Visual Studio Code", "Microsoft Word", "Microsoft Excel"]
    monkeypatch.setattr(quick, "IS_MAC", True)
    monkeypatch.setattr(mc, "installed_apps", lambda: apps)
    did = []
    monkeypatch.setattr(mc, "open_app", lambda a: did.append(("open", a)) or f"Opened {a}.")
    monkeypatch.setattr(mc, "close_app", lambda a: did.append(("close", a)) or f"Closed {a}.")
    monkeypatch.setattr(pc, "media", lambda a, s=5: did.append(("media", a)) or "Done.")
    monkeypatch.setattr(pc, "spotify", lambda q, k: did.append(("spotify", q)) or "Opened Spotify.")
    monkeypatch.setattr(mc, "resume", lambda: did.append(("media", "play")) or "Playing on Spotify.")
    return did


@pytest.mark.parametrize("said,tool,args", [
    ("Emporio, open Spotify.", "open_app", {"name": "Spotify"}),
    ("Hey Emporio open chrome please", "open_app", {"name": "Google Chrome"}),
    ("Imperio, abre Discord por favor.", "open_app", {"name": "Discord"}),
    ("Emporio can you open safari", "open_app", {"name": "Safari"}),
    ("Emporio, open VS Code", "open_app", {"name": "Visual Studio Code"}),
    ("Emporio close Discord", "close_app", {"name": "Discord"}),
    ("Emporio, cierra Spotify.", "close_app", {"name": "Spotify"}),
    ("Emporio, quit Microsoft Word", "close_app", {"name": "Microsoft Word"}),
    ("Emporio, next song.", "media_control", {"action": "next", "steps": 5}),
    ("Emporio skip", "media_control", {"action": "next", "steps": 5}),
    ("Emporio, siguiente canción.", "media_control", {"action": "next", "steps": 5}),
    ("Emporio, pasa de canción", "media_control", {"action": "next", "steps": 5}),
    ("Emporio previous song", "media_control", {"action": "previous", "steps": 5}),
    ("Emporio, pause the music.", "media_control", {"action": "stop", "steps": 5}),
    ("Emporio, pausa.", "media_control", {"action": "stop", "steps": 5}),
    ("Emporio, turn it up.", "media_control", {"action": "volume_up", "steps": 5}),
    ("Emporio, sube el volumen un poco", "media_control", {"action": "volume_up", "steps": 5}),
    ("Emporio, turn it down a bit", "media_control", {"action": "volume_down", "steps": 5}),
    ("Emporio, baja la música", "media_control", {"action": "volume_down", "steps": 5}),
    ("Emporio, resume the music", "media_control", {"action": "play"}),
    ("Emporio, switch to space mode.", "set_theme", {"theme": "space"}),
    ("Emporio, modo espacio", "set_theme", {"theme": "space"}),
    ("Emporio, pon el modo medianoche", "set_theme", {"theme": "midnight"}),
    ("Emporio midnight theme", "set_theme", {"theme": "midnight"}),
    ("Emporio, play some music", "play_spotify", {"query": ""}),
    ("Emporio, pon música", "play_spotify", {"query": ""}),
])
def test_matches(mac, said, tool, args):
    found = quick.match(said)
    assert found is not None, said
    assert (found.tool, found.args) == (tool, args)


@pytest.mark.parametrize("said", [
    "Yo Emporio, I'm back.",
    "Emporio, open Spotify and play Drake",  # more than one thing
    "Emporio, open Fortnite",              # not installed: the AI explains
    "Emporio, open spot",                  # too vague, no guessing
    "Emporio, close that",                 # which one? the AI knows the context
    "Emporio, close Terminal",             # never: Emporio runs in it
    "Emporio, play a game",                # not a song
    "Emporio, play it",                    # which one? the AI knows the context
    "Emporio, play a YouTube video",
    "Emporio, what's the weather?",
    "Emporio, do I have homework?",
    "Emporio, open music",                 # "music" is ambiguous (Spotify vs Music app)
    "Emporio, space",                      # a bare word isn't a command
    "Emporio, mute",                       # could mean his mic: the AI asks
    "Emporio, how are my investments doing",
])
def test_leaves_the_rest_to_the_ai(mac, said):
    assert quick.match(said) is None


def test_apps_only_on_mac(mac, monkeypatch):
    monkeypatch.setattr(quick, "IS_MAC", False)
    assert quick.match("Emporio open Spotify") is None
    assert quick.match("Emporio next song").tool == "media_control"  # works everywhere


def test_run_and_replies(mac):
    found = quick.match("Emporio, open Spotify")
    assert found.run() == "Opened Spotify."
    assert mac == [("open", "Spotify")]
    assert found.reply(False) == "Opening Spotify." and found.reply(True) == "Abriendo Spotify."
    assert quick.match("Emporio close Discord").background is True


def test_nothing_playing_is_a_failure(mac, monkeypatch):
    monkeypatch.setattr(pc, "media", lambda a, s=5: "Nothing is playing: Spotify and Music are both closed.")
    found = quick.match("Emporio next song")
    assert found.failed(found.run())


def test_common_lines_cover_every_reply():
    lines = quick.common_lines()
    assert "Next one." in lines and "Siguiente." in lines and "Modo espacio." in lines


# ------------------------------------------------------------ in the app

class StubBrain:
    def __init__(self):
        self.asked, self.noted = [], []

    def respond(self, text, language=None, audio=None):
        self.asked.append((text, language, audio))
        return "AI reply."

    def note(self, text, reply):
        self.noted.append((text, reply))


class StubVoice:
    def __init__(self):
        self.said = []

    def speak(self, text, on_start=None):
        self.said.append(text)


def _app(monkeypatch):
    from emporio.core import Emporio

    e = Emporio()
    e.sent = []
    e.broadcast = e.sent.append
    e.brain, e.voice = StubBrain(), StubVoice()
    return e


def test_instant_command_skips_the_ai(mac, monkeypatch):
    e = _app(monkeypatch)
    e._handle("ask", "Emporio, next song.", "en", audio=[0.0])
    assert e.voice.said == ["Next one."]
    assert e.brain.asked == []
    assert e.brain.noted == [("Emporio, next song.", "Next one.")]
    assert {"type": "tool", "name": "media_control", "args": {"action": "next", "steps": 5}} in e.sent


def test_instant_command_in_spanish(mac, monkeypatch):
    e = _app(monkeypatch)
    e._handle("ask", "Emporio, abre Discord", "es")
    assert e.voice.said == ["Abriendo Discord."] and ("open", "Discord") in mac


def test_other_things_go_to_the_ai_with_the_recording(mac, monkeypatch):
    e = _app(monkeypatch)
    e._handle("ask", "Emporio, how was my day", "en", audio="REC")
    assert e.brain.asked == [("Emporio, how was my day", "en", "REC")]
    assert e.voice.said == ["AI reply."]


def test_nothing_playing_is_said(mac, monkeypatch):
    monkeypatch.setattr(pc, "media", lambda a, s=5: "Nothing is playing: Spotify and Music are both closed.")
    e = _app(monkeypatch)
    e._handle("ask", "Emporio, siguiente canción", "es")
    assert e.voice.said == ["No hay nada sonando ahora mismo."]


def test_slow_close_runs_while_talking(mac, monkeypatch):
    import threading

    gate = threading.Event()
    monkeypatch.setattr(mc, "close_app", lambda a: gate.wait(2) and "Asked Discord to quit. It may be asking to save something on screen.")
    e = _app(monkeypatch)
    e._handle("ask", "Emporio close Discord", "en")
    assert e.voice.said == ["Closing Discord."]  # said before the app finished quitting
    gate.set()
    for t in threading.enumerate():
        if t.name == "instant":
            t.join(2)
    assert any(m.get("type") == "notice" and "save" in m["text"] for m in e.sent)


def test_instant_failure_falls_back_to_ai(mac, monkeypatch):
    def boom(a):
        raise RuntimeError("permission")

    monkeypatch.setattr(mc, "open_app", boom)
    e = _app(monkeypatch)
    e._handle("ask", "Emporio open Safari", "en")
    assert e.brain.asked and e.voice.said == ["AI reply."]


class StreamBrain(StubBrain):
    streams = True

    def respond(self, text, language=None, audio=None, on_text=None):
        self.asked.append((text, language, audio))
        for piece in ["Yo Fede, ", "what's good? ", "Spotify's ", "on."]:
            on_text(piece)
        return "Yo Fede, what's good? Spotify's on."


class StreamVoice:
    def __init__(self):
        self.added, self.finished, self.failed = [], False, False

    def stream(self, on_start=None, spanish=None):
        voice = self

        class S:
            spoken = voice.added

            @property
            def said_anything(self):
                return bool(voice.added)

            def add(self, t):
                voice.added.append(t)
                if on_start and len(voice.added) == 1:
                    on_start([0.5], 1.0)

            def finish(self):
                voice.finished = True

        return S()


def test_streaming_answer_speaks_sentence_by_sentence(mac, monkeypatch):
    from emporio import voice as voice_mod

    chimes = []
    monkeypatch.setattr(voice_mod, "chime", lambda: chimes.append(1))
    e = _app(monkeypatch)
    e.brain, e.voice = StreamBrain(), StreamVoice()
    e._handle("ask", "Yo Emporio, I'm back", "en", audio="REC")
    assert e.voice.added == ["Yo Fede, what's good?", "Spotify's on."]
    assert e.voice.finished and chimes == [1]
    assert e.history[-1]["text"] == "Yo Fede, what's good? Spotify's on."
    assert {"type": "state", "state": "speaking"} in e.sent or any(
        m.get("state") == "speaking" for m in e.sent if isinstance(m, dict))


@pytest.mark.parametrize("said", [
    "Emporio, open my email", "Emporio, show me my Gmail", "Emporio, Gmail", "Emporio, my emails",
    "Emporio, enséñame mis correos", "Emporio, open my inbox",
])
def test_gmail_view_opens_instantly(said, mac):
    found = quick.match(said)
    assert found is not None and found.tool == "show_gmail"


def test_check_my_email_still_goes_to_the_ai(mac):
    assert quick.match("Emporio, check my email") is None
