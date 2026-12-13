"""Round three: half sentences, unclear requests and the live Mac voice."""

from __future__ import annotations

import threading

import numpy as np

from emporio import ears as ears_mod
from emporio import voice as voice_mod
from emporio.brain import system_prompt
from emporio.config import settings
from tests.test_speed import make_ears


def test_paused_sentence_is_heard_as_one(monkeypatch):
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, _ = make_ears(["Emporio, what do you...", "Emporio, what do you think of this song?"])
    e._handle(np.ones(16000, dtype=np.float32))
    assert heard == [] and e._pending is not None  # waits for the rest
    e._speech_started = ears_mod.time.time()
    e._handle(np.ones(8000, dtype=np.float32))
    assert heard[0][0] == "Emporio, what do you think of this song?" and heard[0][1] is True
    assert len(heard[0][3]) == 16000 + 4000 + 8000  # both halves went to Gemini together
    assert e._pending is None


def test_half_sentence_is_answered_if_nothing_follows(monkeypatch):
    e, heard, _ = make_ears(["Emporio, open the", "Emporio, open the"])
    e._handle(np.ones(16000, dtype=np.float32))
    assert heard == []
    e._flush_pending(in_speech=False)
    assert heard == []  # still waiting
    e._pending = (e._pending[0], ears_mod.time.time() - 5)
    e._flush_pending(in_speech=True)
    assert heard == []  # he's talking again: keep waiting
    e._flush_pending(in_speech=False)
    assert heard[0][0] == "Emporio, open the"


def test_finished_sentences_go_straight_through():
    assert not ears_mod._looks_unfinished("Emporio, what time is it?")
    assert not ears_mod._looks_unfinished("Thank you.")
    assert not ears_mod._looks_unfinished("Can you turn it up, can you?")
    assert ears_mod._looks_unfinished("What do you…")
    assert ears_mod._looks_unfinished("Put on the.")
    assert ears_mod._looks_unfinished("pon música de")


def test_not_addressed_half_sentence_is_ignored_not_held():
    e, heard, _ = make_ears(["and then we went to the"])
    e._handle(np.ones(16000, dtype=np.float32))
    assert e._pending is None and heard[0][1] is False


def test_prompt_keeps_mute_yourself_away_from_the_mac():
    p = system_prompt()
    assert "Mute yourself" in p and "don't call any tool" in p


class Recorder:
    def __init__(self):
        self.started = []

    def on_start(self, env, seconds):
        self.started.append(seconds)


def test_mac_voice_speaks_live(monkeypatch):
    said = []
    monkeypatch.setattr(settings, "voice_enabled", True)
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")
    monkeypatch.setattr(voice_mod, "_engine", lambda: "mac")
    monkeypatch.setattr(voice_mod, "pick_mac_voice", lambda spanish: "Evan")
    monkeypatch.setattr(voice_mod, "say_live", lambda text, v, stop=None: said.append((text, v)))
    monkeypatch.setattr(voice_mod, "synthesize", lambda *a: (_ for _ in ()).throw(AssertionError("no file")))
    rec = Recorder()
    sp = voice_mod.Voice().stream(on_start=rec.on_start, spanish=False)
    sp.add("Sure thing, Fede.")
    sp.add("It's five o'clock.")
    sp.finish()
    assert said == [("Sure thing, Fede.", "Evan"), ("It's five o'clock.", "Evan")]
    assert len(rec.started) == 2 and all(s > 0 for s in rec.started)


def test_live_voice_failure_falls_back_to_a_file(monkeypatch):
    played = []
    monkeypatch.setattr(settings, "voice_enabled", True)
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")
    monkeypatch.setattr(voice_mod, "_engine", lambda: "mac")
    monkeypatch.setattr(voice_mod, "pick_mac_voice", lambda spanish: "Evan")

    def broken(*a, **k):
        raise RuntimeError("say failed: 1")

    monkeypatch.setattr(voice_mod, "say_live", broken)
    monkeypatch.setattr(voice_mod, "synthesize", lambda text, spanish=None: b"wav")
    monkeypatch.setattr(voice_mod, "decode", lambda b: np.zeros(2400, dtype=np.float32))
    monkeypatch.setattr(voice_mod, "play_samples", lambda s, stop=None: played.append(len(s)))
    v = voice_mod.Voice()
    sp = v.stream(spanish=False)
    sp.add("Hello there.")
    sp.finish()
    assert played == [2400] and not v.failed


def test_saved_lines_still_play_from_file(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")
    monkeypatch.setattr(voice_mod, "_engine", lambda: "mac")
    monkeypatch.setattr(voice_mod, "pick_mac_voice", lambda spanish: "Evan")
    monkeypatch.setattr(voice_mod, "_cache_path", lambda engine, text: tmp_path / "x.mp3")
    assert voice_mod.live_mac_voice("On it.", False) == "Evan"
    (tmp_path / "x.mp3").write_bytes(b"1")
    assert voice_mod.live_mac_voice("On it.", False) is None


def test_live_say_stops_when_told(monkeypatch):
    import subprocess

    stop = threading.Event()
    stop.set()

    class Proc:
        returncode = None
        stdin = type("S", (), {"write": lambda self, t: None, "close": lambda self: None})()
        stderr = None
        killed = False

        def poll(self):
            return None

        def terminate(self):
            Proc.killed = True

        def wait(self, t=None):
            return -15

    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: Proc())
    voice_mod.say_live("A long sentence here.", "Evan", stop)
    assert Proc.killed


def test_non_mac_never_speaks_live(monkeypatch):
    monkeypatch.setattr(voice_mod, "_engine", lambda: "edge")
    assert voice_mod.live_mac_voice("Hi.", False) is None
