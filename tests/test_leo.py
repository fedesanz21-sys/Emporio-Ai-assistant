"""Leo, Emporio's own voice."""

from __future__ import annotations

import threading

import numpy as np
import pytest

from emporio import leo
from emporio import voice as v
from emporio.config import settings
from emporio.say_as import spoken


@pytest.fixture
def leo_here(monkeypatch, tmp_path):
    made = []

    def make(text, spanish, first=False):
        made.append((text, spanish, first))
        return np.full(4410, 0.1, dtype=np.float32), 44100

    monkeypatch.setattr(settings, "voice_engine", "auto")
    monkeypatch.setattr(v, "DATA_DIR", tmp_path)
    monkeypatch.setattr(leo, "ready", lambda: True)
    monkeypatch.setattr(leo, "make", make)
    return made


@pytest.mark.parametrize("text, words", [
    ("It's 9:41 AM.", "It's nine forty-one ay em."),
    ("Done by 7:05", "Done by seven oh five"),
    ("Class is at 9:00.", "Class is at nine o'clock."),
    ("Meet at 5pm", "Meet at five pee em"),
    ("It's 23°C now", "It's twenty-three degrees now"),
    ("That's €12.50.", "That's twelve euros fifty."),
    ("Bitcoin is $67,250", "Bitcoin is sixty-seven thousand two hundred and fifty dollars"),
    ("It raised $3 million", "It raised three million dollars"),
    ("They won 2-1", "They won two to one"),
    ("Up 3.5%", "Up three point five percent"),
    ("On December 31, 2026", "On December thirty-one, twenty twenty-six"),
    ("Your 21st email", "Your twenty-first email"),
    ("Yo Fede 👋", "Yo Feddé"),
    ("Federico wrote", "Federico wrote"),
])
def test_english_symbols_become_words(text, words):
    assert spoken(text) == words


@pytest.mark.parametrize("text, words", [
    ("Son las 9:41", "Son las nueve y cuarenta y uno"),
    ("Hace 23 °C, Fede", "Hace veintitrés grados, Feddé"),
    ("Cuesta 12,50 €", "Cuesta doce euros con cincuenta"),
    ("Bitcoin: 67.250 €", "Bitcoin: sesenta y siete mil doscientos cincuenta euros"),
    ("Vale 21 €", "Vale veintiún euros"),
    ("Sube un 3,5%", "Sube un tres coma cinco por ciento"),
])
def test_spanish_symbols_become_words(text, words):
    assert spoken(text, True) == words


def test_leo_speaks_before_every_other_voice(leo_here, monkeypatch):
    monkeypatch.setattr(settings, "elevenlabs_api_key", "k")
    monkeypatch.setattr(settings, "elevenlabs_voice_id", "x")
    monkeypatch.setattr(v, "_elevenlabs", lambda t: pytest.fail("not ElevenLabs"))
    monkeypatch.setattr(v, "_mac_say", lambda *a: pytest.fail("not the Mac"))
    sound = v.synthesize("Hello there, what a day")
    assert len(v.decode(sound)) == pytest.approx(2400, abs=5)  # 0.1 s, at the player's rate
    v.synthesize("Hola, ¿qué tal?")
    assert [m[1] for m in leo_here] == [False, True]
    assert v.live_mac_voice("hello", False) is None and v.voice_name() == "Leo"


def test_short_lines_are_remembered(leo_here):
    assert v.synthesize("Next one.") == v.synthesize("Next one.")
    assert len(leo_here) == 1


@pytest.mark.parametrize("engine", ["mac", "edge", "elevenlabs"])
def test_another_voice_can_be_chosen(leo_here, monkeypatch, engine):
    monkeypatch.setattr(settings, "voice_engine", engine)
    assert not leo.on()


def test_a_backup_speaks_if_leo_fails(leo_here, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("no")

    monkeypatch.setattr(leo, "make", broken)
    monkeypatch.setattr(v, "eleven_on", lambda: False)
    monkeypatch.setattr(v, "_engine", lambda: "edge")
    monkeypatch.setattr(v, "_edge", lambda t, voice=None: b"backup")
    assert v.synthesize("Hello there") == b"backup"


def test_only_his_first_words_are_rushed(leo_here, monkeypatch):
    monkeypatch.setattr(v, "play_samples", lambda samples, stop=None: None)
    monkeypatch.setattr(settings, "voice_enabled", True)
    v.Voice().speak("This is the first sentence. And this is the second one.")
    assert [m[2] for m in leo_here] == [True, False]


def test_silence_is_cut_and_loudness_evened():
    rate = 44100
    tone = 0.05 * np.sin(np.arange(rate) / 20).astype(np.float32)
    quiet = np.zeros(rate // 2, dtype=np.float32)
    out = leo._tidy(np.concatenate([quiet, tone, quiet]), rate)
    assert len(out) == pytest.approx(1.21 * rate, rel=0.01)
    assert 0.15 < np.max(np.abs(out)) <= 0.95


def test_a_failed_download_leaves_nothing_behind(monkeypatch, tmp_path):
    import requests

    monkeypatch.setattr(leo, "DATA_DIR", tmp_path)

    def offline(*a, **k):
        raise requests.ConnectionError("offline")

    monkeypatch.setattr(requests, "get", offline)
    assert leo.download() is False and not leo.ready()
    assert not list((tmp_path / "models").glob("*.part"))


def test_he_gets_ready_in_the_background(monkeypatch):
    monkeypatch.setattr(settings, "voice_engine", "auto")
    monkeypatch.setattr(leo, "download", lambda: True)
    monkeypatch.setattr(leo, "make", lambda *a: None)
    done = threading.Event()
    leo.get_ready(then=done.set)
    assert done.wait(5)
