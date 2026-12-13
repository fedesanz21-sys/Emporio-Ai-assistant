"""Picking Emporio's Mac voice."""

from __future__ import annotations

from emporio import choose_voice as cv
from emporio.config import settings

VOICES = [
    ("Albert", "en_US"), ("Samantha", "en_US"), ("Daniel", "en_GB"),
    ("Evan (Enhanced)", "en_US"), ("Zoe (Premium)", "en_US"), ("Bad News", "en_US"),
    ("Eddy (English (US))", "en_US"), ("Jorge", "es_ES"), ("Mónica (Enhanced)", "es_ES"),
]


def test_candidates_best_first_and_no_joke_voices():
    en = [n for n, _ in cv.candidates(False, VOICES)]
    assert en == ["Zoe (Premium)", "Evan (Enhanced)", "Daniel", "Samantha"]
    es = [n for n, _ in cv.candidates(True, VOICES)]
    assert es == ["Mónica (Enhanced)", "Jorge"]


def test_describe():
    assert cv.describe("Daniel", "en_GB") == "Daniel  (British, basic)"
    assert cv.describe("Zoe (Premium)", "en_US") == "Zoe (Premium)  (American, most natural)"


def test_save_replaces_and_adds(tmp_path):
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=abc\nMAC_VOICE=\nOTHER=1\n")
    cv.save({"MAC_VOICE": "Evan (Enhanced)", "MAC_VOICE_ES": "Jorge"}, env)
    assert env.read_text() == "GEMINI_API_KEY=abc\nMAC_VOICE=Evan (Enhanced)\nOTHER=1\nMAC_VOICE_ES=Jorge\n"


def test_full_pick(monkeypatch, tmp_path):
    played = []
    monkeypatch.setattr(cv, "mac_voices", lambda: VOICES)
    monkeypatch.setattr(cv, "pick_mac_voice", lambda spanish: "Jorge" if spanish else "Samantha")
    monkeypatch.setattr(cv, "play", lambda name, spanish, n: played.append(name))
    monkeypatch.setattr(cv, "ROOT", tmp_path)
    monkeypatch.setattr(settings, "voice_engine", "edge")
    (tmp_path / ".env").write_text("GEMINI_API_KEY=abc\nVOICE_ENGINE=edge\n")
    answers = iter(["9", "h2", "2", "y", "1"])
    assert cv.main(ask=lambda prompt: next(answers)) == 0
    assert played[:4] == ["Zoe (Premium)", "Evan (Enhanced)", "Daniel", "Samantha"]
    assert played[4] == "Evan (Enhanced)"  # heard again
    env = (tmp_path / ".env").read_text()
    assert "MAC_VOICE=Evan (Enhanced)" in env and "MAC_VOICE_ES=Mónica (Enhanced)" in env
    assert "VOICE_ENGINE=auto" in env and "GEMINI_API_KEY=abc" in env


def test_enter_keeps_everything(monkeypatch, tmp_path):
    monkeypatch.setattr(cv, "mac_voices", lambda: VOICES)
    monkeypatch.setattr(cv, "pick_mac_voice", lambda spanish: None)
    monkeypatch.setattr(cv, "play", lambda *a: None)
    monkeypatch.setattr(cv, "ROOT", tmp_path)
    answers = iter(["", "n"])
    assert cv.main(ask=lambda prompt: next(answers)) == 1
    assert not (tmp_path / ".env").exists()
