"""The voice pipeline: prepares the next sentence while one plays."""

from __future__ import annotations

import sys
import threading
import time
import types

import numpy as np

from emporio import voice as v


def _fake_sd(monkeypatch, played):
    sd = types.SimpleNamespace(play=lambda s, r: played.append(len(s)), stop=lambda: None)
    monkeypatch.setitem(sys.modules, "sounddevice", sd)


def test_sentences_play_in_order_and_overlap(monkeypatch):
    played, made = [], []

    def synth(text, spanish=None, first=False):
        made.append((text, spanish, time.time()))
        time.sleep(0.05)
        return text.encode()

    _fake_sd(monkeypatch, played)
    monkeypatch.setattr(v, "synthesize", synth)
    monkeypatch.setattr(v, "decode", lambda b: np.zeros(int(v.PLAY_RATE * 0.1), dtype=np.float32) + len(b))
    voice = v.Voice()
    starts = []
    sp = voice.stream(on_start=lambda env, secs: starts.append(secs))
    sp.add("Hola Fede, qué tal?")
    sp.add("Hoy hace sol.")
    sp.add("Lleva chaqueta.")
    sp.finish()
    assert [m[0] for m in made] == ["Hola Fede, qué tal?", "Hoy hace sol.", "Lleva chaqueta."]
    assert all(m[1] is True for m in made)  # one Spanish voice for the whole reply
    assert len(played) == 3 and len(starts) == 3


def test_stop_cuts_it_short(monkeypatch):
    played = []
    _fake_sd(monkeypatch, played)
    monkeypatch.setattr(v, "synthesize", lambda t, spanish=None, first=False: b"x")
    monkeypatch.setattr(v, "decode", lambda b: np.zeros(v.PLAY_RATE * 5, dtype=np.float32))
    voice = v.Voice()
    sp = voice.stream()
    sp.add("A very long sentence.")
    sp.add("Another one.")
    threading.Timer(0.2, voice.stop).start()
    t0 = time.time()
    sp.finish()
    assert time.time() - t0 < 2 and len(played) == 1


def test_speak_splits_long_text(monkeypatch):
    played, made = [], []
    _fake_sd(monkeypatch, played)
    monkeypatch.setattr(v, "synthesize", lambda t, spanish=None, first=False: made.append(t) or b"x")
    monkeypatch.setattr(v, "decode", lambda b: np.zeros(100, dtype=np.float32))
    v.Voice().speak("Good evening, Fede. You have two emails. One is from your teacher.")
    assert made == ["Good evening, Fede.", "You have two emails.", "One is from your teacher."]


def test_failed_voice_is_reported(monkeypatch):
    played = []
    _fake_sd(monkeypatch, played)

    def boom(t, spanish=None, first=False):
        raise RuntimeError("offline")

    monkeypatch.setattr(v, "synthesize", boom)
    voice = v.Voice()
    try:
        voice.speak("Hello there.")
    except RuntimeError:
        pass
    assert voice.failed and played == []


def _fake_afplay(tmp_path, monkeypatch, body):
    tool = tmp_path / "afplay"
    tool.write_text("#!/bin/sh\n" + body + "\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:" + __import__("os").environ["PATH"])
    monkeypatch.setattr(v, "IS_MAC", True)


def test_mac_plays_through_afplay_on_the_current_speaker(tmp_path, monkeypatch):
    log = tmp_path / "played.txt"
    _fake_afplay(tmp_path, monkeypatch, f'head -c 4 "$1" >> {log}; echo >> {log}')
    monkeypatch.setitem(sys.modules, "sounddevice", None)  # must not be used
    v.play_samples(np.zeros(v.PLAY_RATE // 10, dtype=np.float32))
    assert log.read_text().strip() == "RIFF"  # a real WAV file was handed to afplay


def test_mac_stop_ends_afplay(tmp_path, monkeypatch):
    _fake_afplay(tmp_path, monkeypatch, "exec sleep 5")
    stop = threading.Event()
    threading.Timer(0.2, stop.set).start()
    t0 = time.time()
    v.play_samples(np.zeros(v.PLAY_RATE * 5, dtype=np.float32), stop)
    assert time.time() - t0 < 2


def test_mac_afplay_failure_is_reported(tmp_path, monkeypatch):
    _fake_afplay(tmp_path, monkeypatch, "echo 'no output device' >&2; exit 1")
    voice = v.Voice()
    monkeypatch.setattr(v, "synthesize", lambda t, spanish=None, first=False: b"x")
    monkeypatch.setattr(v, "decode", lambda b: np.zeros(v.PLAY_RATE // 10, dtype=np.float32))
    sp = voice.stream()
    sp.add("Hello there.")
    sp.finish()
    assert voice.failed
