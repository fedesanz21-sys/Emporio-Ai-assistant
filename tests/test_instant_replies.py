"""Round two of the speed work: he talks while tools run, and hears English better."""

from __future__ import annotations

import json

from emporio import ears as ears_mod
from emporio import free_brain as fb
from emporio import voice as voice_mod
from emporio.config import settings
from tests.test_free_brain import StreamResp, delta, keys, make  # noqa: F401


def tool_stream(name, args):
    return StreamResp([delta(tool_calls=[{"index": 0, "id": "t1", "type": "function",
                                          "function": {"name": name, "arguments": json.dumps(args)}}])])


def test_action_is_announced_before_it_runs(keys, monkeypatch):  # noqa: F811
    events = []
    monkeypatch.setattr(fb, "run_tool", lambda n, a: events.append("ran") or "Opened claude.ai in your browser.")
    b, sent = make(monkeypatch, [tool_stream("open_website", {"target": "claude.ai"})])
    reply = b.respond("open claude", "en", on_text=events.append)
    assert events == ["Opening claude.ai. ", "ran"]  # spoken first, then opened
    assert reply == "Opening claude.ai."
    assert len(sent) == 1


def test_announced_action_in_spanish(keys, monkeypatch):  # noqa: F811
    got = []
    monkeypatch.setattr(fb, "run_tool", lambda n, a: "Done: next on Spotify.")
    b, _ = make(monkeypatch, [tool_stream("media_control", {"action": "next"})])
    assert b.respond("pasa de canción", "es", on_text=got.append) == "Siguiente."
    assert got == ["Siguiente. "]


def test_failed_action_then_the_ai_explains(keys, monkeypatch):  # noqa: F811
    got = []
    monkeypatch.setattr(fb, "run_tool", lambda n, a: "I couldn't find an app called 'Fortnite' on this Mac.")
    b, sent = make(monkeypatch, [tool_stream("open_app", {"name": "Fortnite"}),
                                 StreamResp([delta(content="You don't have Fortnite.")])])
    assert b.respond("open fortnite", "en", on_text=got.append) == "You don't have Fortnite."
    assert got == ["Opening Fortnite. ", "You don't have Fortnite."]
    assert len(sent) == 2


def test_lookup_says_a_line_while_it_works(keys, monkeypatch):  # noqa: F811
    got = []
    monkeypatch.setattr(fb, "run_tool", lambda n, a: "BTC 90000 EUR, up 2%.")
    b, sent = make(monkeypatch, [tool_stream("show_investments", {"assets": [], "range": "1d"}),
                                 StreamResp([delta(content="Bitcoin is up 2 percent.")])])
    assert b.respond("show me my investments", "en", on_text=got.append) == "Bitcoin is up 2 percent."
    assert got == ["Pulling up your investments. ", "Bitcoin is up 2 percent."]


def test_spotify_still_reports_what_it_found(keys, monkeypatch):  # noqa: F811
    got = []
    monkeypatch.setattr(fb, "run_tool", lambda n, a: "Playing the track Lose Yourself by Eminem on Spotify.")
    b, _ = make(monkeypatch, [tool_stream("play_spotify", {"query": "lose yourself"})])
    assert b.respond("play lose yourself", "en", on_text=got.append) == \
        "Playing the track Lose Yourself by Eminem on Spotify."
    assert got == []  # nothing said early: core speaks the real result


def test_error_after_he_started_talking_is_said(keys, monkeypatch):  # noqa: F811
    got = []
    monkeypatch.setattr(fb, "run_tool", lambda n, a: "Sunny.")
    b, _ = make(monkeypatch, [])

    def post(url, headers=None, json=None, timeout=None, stream=False):
        r = responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    responses = [tool_stream("get_weather", {"days": 1})] + [fb.requests.ConnectionError("down")] * 8
    monkeypatch.setattr(b.session, "post", post)
    line = b.respond("weather?", "en", on_text=got.append)
    assert got[0] == "Checking the weather. "
    assert got[-1] == " " + line and "internet" in line


def test_first_sentence_starts_at_a_comma():
    out = []
    s = voice_mod.TextStream(out.append)
    s.feed("Alright Fede, here's the plan for today, ")
    assert out == ["Alright Fede, here's the plan for today,"]
    s.feed("first math and then a long walk. Then rest.")
    s.close()
    assert out[1:] == ["first math and then a long walk.", "Then rest."]


def test_short_opening_is_not_cut():
    out = []
    s = voice_mod.TextStream(out.append)
    s.feed("Sure, ")
    assert out == []
    s.feed("it's 5 o'clock. ")
    assert out == ["Sure, it's 5 o'clock."]


def test_english_model_used_and_language_forced(monkeypatch):
    loaded = []

    class FakeModel:
        def __init__(self, name, **kw):
            loaded.append(name)

        def transcribe(self, audio, **kw):
            loaded.append(kw.get("language"))
            return iter([]), None

    import types
    monkeypatch.setitem(__import__("sys").modules, "faster_whisper",
                        types.SimpleNamespace(WhisperModel=FakeModel))
    monkeypatch.setattr(settings, "whisper_model", "tiny")
    monkeypatch.setattr(settings, "whisper_language", "en")
    monkeypatch.setattr(settings, "language", "auto")
    e = ears_mod.Ears(on_heard=lambda *a: None, on_state=lambda s: None)
    e._load_model()
    assert loaded[:2] == ["tiny.en", "en"]  # loaded, then warmed up on silence
    assert e.model_name == "tiny.en"


def test_english_model_unavailable_falls_back(monkeypatch):
    loaded = []

    class FakeModel:
        def __init__(self, name, **kw):
            if name.endswith(".en"):
                raise OSError("offline")
            loaded.append(name)

        def transcribe(self, audio, **kw):
            return iter([]), None

    import types
    monkeypatch.setitem(__import__("sys").modules, "faster_whisper",
                        types.SimpleNamespace(WhisperModel=FakeModel))
    monkeypatch.setattr(settings, "whisper_model", "tiny")
    monkeypatch.setattr(settings, "whisper_language", "en")
    monkeypatch.setattr(settings, "language", "auto")
    e = ears_mod.Ears(on_heard=lambda *a: None, on_state=lambda s: None)
    e._load_model()
    assert loaded == ["tiny"] and e.model_name == "tiny"


def test_spanish_or_auto_keeps_the_multilingual_model(monkeypatch):
    monkeypatch.setattr(settings, "language", "es")
    assert not ears_mod.english_only()
    monkeypatch.setattr(settings, "language", "auto")
    monkeypatch.setattr(settings, "whisper_language", "auto")
    assert not ears_mod.english_only()


def test_voice_warms_once_a_minute(monkeypatch):
    said = []
    monkeypatch.setattr(voice_mod, "_engine", lambda: "mac")
    monkeypatch.setattr(voice_mod, "pick_mac_voice", lambda spanish: "Jorge" if spanish else "Evan")
    monkeypatch.setattr(voice_mod, "_mac_say", lambda text, v: said.append(v) or b"x" * 100)
    monkeypatch.setattr(voice_mod, "_last_warm", 0.0)

    class Now:
        def __init__(self, target, name=None, daemon=None):
            self.target = target

        def start(self):
            self.target()

    monkeypatch.setattr(voice_mod.threading, "Thread", Now)
    voice_mod.warm_voice()
    voice_mod.warm_voice()
    assert said == ["Evan", "Jorge"]
