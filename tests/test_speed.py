"""Speed changes: forced transcript language, name-then-question, the Mac voice."""

from __future__ import annotations

import subprocess
import types

import numpy as np
import pytest

from emporio import ears as ears_mod
from emporio import voice as v
from emporio.config import settings


class FakeModel:
    def __init__(self, texts):
        self.texts = list(texts)
        self.calls = []

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        seg = types.SimpleNamespace(text=self.texts.pop(0), no_speech_prob=0.0)
        return [seg], types.SimpleNamespace(language="en")


def make_ears(texts):
    heard, names = [], []
    e = ears_mod.Ears(on_heard=lambda *a: heard.append(a), on_state=lambda s: None,
                      on_name_only=lambda: names.append(1))
    e._model = FakeModel(texts)
    return e, heard, names


def test_transcript_language_is_forced_and_not_passed_on(monkeypatch):
    monkeypatch.setattr(settings, "language", "auto")
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, _ = make_ears(["Emporio, what time is it?"])
    e._handle(np.zeros(16000, dtype=np.float32))
    assert e._model.calls[0]["language"] == "en"  # no language guessing
    assert heard[0][1] is True and heard[0][2] is None  # Gemini decides the language


def test_auto_language_still_guesses(monkeypatch):
    monkeypatch.setattr(settings, "language", "auto")
    monkeypatch.setattr(settings, "whisper_language", "auto")
    e, heard, _ = make_ears(["Emporio, hola"])
    e._handle(np.zeros(16000, dtype=np.float32))
    assert e._model.calls[0]["language"] is None and heard[0][2] == "en"


def test_name_then_question_is_one_request(monkeypatch):
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, names = make_ears(["Emporio.", "What time is it?"])
    e._speech_started = 1.0
    e._handle(np.zeros(16000, dtype=np.float32))
    assert heard == [] and names == [1]  # just the name: wait for the question
    e._speech_started = ears_mod.time.time()
    e._handle(np.zeros(16000, dtype=np.float32))
    assert len(heard) == 1 and heard[0][0] == "What time is it?" and heard[0][1] is True


def test_greeting_with_name_is_not_name_only(monkeypatch):
    e, heard, names = make_ears(["Hey Emporio, I'm back"])
    e._handle(np.zeros(16000, dtype=np.float32))
    assert names == [] and heard[0][1] is True


def test_physical_cores_is_positive():
    assert ears_mod._physical_cores() >= 1


SAY_LIST = """Albert              en_US    # Hello! My name is Albert.
Eddy (English (US)) en_US    # Hello! My name is Eddy.
Samantha            en_US    # Hello! My name is Samantha.
Evan (Enhanced)     en_US    # Hello! My name is Evan.
Mónica              es_ES    # ¡Hola! Me llamo Mónica.
Jorge               es_ES    # ¡Hola! Me llamo Jorge.
"""


@pytest.fixture
def fake_say(monkeypatch, tmp_path):
    runs = []

    def run(args, **kw):
        runs.append((args, kw.get("input")))
        if args[:3] == ["say", "-v", "?"]:
            return subprocess.CompletedProcess(args, 0, SAY_LIST, "")
        out = args[args.index("-o") + 1]
        import io
        import wave

        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(v.PLAY_RATE)
            w.writeframes(b"\x00\x10" * (v.PLAY_RATE // 2))
        open(out, "wb").write(buf.getvalue())
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(v, "_mac_voice_list", None)
    monkeypatch.setattr(v, "IS_MAC", True)
    monkeypatch.setattr(v, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings, "voice_engine", "auto")
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")
    monkeypatch.setattr(settings, "mac_voice", "")
    monkeypatch.setattr(settings, "mac_voice_es", "")
    return runs


def test_mac_voice_is_used_and_decodes(fake_say, monkeypatch):
    monkeypatch.setattr(v, "_edge", lambda *a: pytest.fail("online voice used"))
    wav = v.synthesize("Hey Fede, it's nine o'clock.", spanish=False)
    samples = v.decode(wav)
    assert len(samples) == v.PLAY_RATE // 2
    args, text = fake_say[-1]
    assert args[:3] == ["say", "-v", "Evan (Enhanced)"] and text == "Hey Fede, it's nine o'clock."
    v.synthesize("Son las nueve.", spanish=True)
    assert fake_say[-1][0][2] == "Jorge"


def test_chosen_mac_voice_setting(fake_say, monkeypatch):
    monkeypatch.setattr(settings, "mac_voice", "samantha")
    v.synthesize("Hi there, this is a longer line that is not cached at all because it is long enough.", spanish=False)
    assert fake_say[-1][0][2] == "Samantha"


def test_online_voice_failure_falls_back_to_mac(fake_say, monkeypatch):
    monkeypatch.setattr(settings, "voice_engine", "edge")

    def broken(*a):
        raise OSError("network down")

    monkeypatch.setattr(v, "_edge", broken)
    wav = v.synthesize("Done: next on Spotify.", spanish=False)
    assert wav[:4] == b"RIFF" and fake_say[-1][0][2] == "Evan (Enhanced)"


def test_not_a_mac_uses_online_voice(monkeypatch, tmp_path):
    monkeypatch.setattr(v, "IS_MAC", False)
    monkeypatch.setattr(v, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings, "voice_engine", "auto")
    monkeypatch.setattr(settings, "elevenlabs_api_key", "")
    monkeypatch.setattr(v, "_edge", lambda text, voice: b"MP3")
    assert v.synthesize("Hello there.", spanish=False) == b"MP3"


def test_settings_migration_runs_once(monkeypatch, tmp_path):
    from emporio import config

    (tmp_path / ".env").write_text("GEMINI_API_KEY=abc\nWHISPER_MODEL=base\nOTHER=1\n")
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.delenv("WHISPER_MODEL", raising=False)
    config._migrate_settings()
    assert (tmp_path / ".env").read_text() == "GEMINI_API_KEY=abc\nWHISPER_MODEL=tiny\nOTHER=1\n"
    assert config.os.environ["WHISPER_MODEL"] == "tiny"
    # Later he picks base on purpose: not changed again.
    (tmp_path / ".env").write_text("WHISPER_MODEL=base\n")
    config._migrate_settings()
    assert (tmp_path / ".env").read_text() == "WHISPER_MODEL=base\n"
    monkeypatch.delenv("WHISPER_MODEL", raising=False)
