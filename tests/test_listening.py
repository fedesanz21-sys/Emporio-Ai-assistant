"""Only "Emporio" wakes him, he never goes deaf, and he answers the moment you stop."""

from __future__ import annotations

import time

import numpy as np
import pytest

from emporio import ears as ears_mod
from emporio import speech
from emporio.config import settings

LOUD, SONG, HUSH = 0.1, 0.05, 0.0005


class FakeWake:
    score = 0.0

    def feed(self, frame):
        s, self.score = self.score, 0.0
        return s


class FakeVoice:
    """Everything loud enough is a voice (songs have voices in them)."""

    prob = 0.0

    def feed(self, frame):
        self.prob = 1.0 if float(np.abs(frame).max()) > 0.003 else 0.0
        return self.prob

    def reset(self):
        self.prob = 0.0


class FakeEngine:
    accurate = True

    def __init__(self, texts):
        self.texts = list(texts)
        self.lengths = []

    def transcribe(self, audio):
        self.lengths.append(len(audio) / 16000)
        text = self.texts[0] if len(self.texts) == 1 else self.texts.pop(0)
        if isinstance(text, Exception):
            raise text
        return text, None


class Room:
    """You, him and maybe a song. Speech is turned into text at once unless slow=True."""

    def __init__(self, *texts, music=False, slow=False, ducks=True):
        self.log, self.heard, self.music, self.slow, self.ducks = [], [], music, slow, ducks
        self.song = SONG if music else HUSH
        self.e = ears_mod.Ears(
            on_heard=lambda text, lang, audio, accurate: (self.heard.append(text), self.log.append("heard")),
            on_state=lambda s: None,
            on_name_only=lambda: self.log.append("name only"),
            music_on=lambda: self.music,
            on_wake=self._wake,
            on_ignored=lambda: self.log.append("ignored"),
            on_interrupt=lambda: self.log.append("interrupt"),
            saying_name=lambda: self.own_name,
        )
        self.own_name = False
        self.e._wake, self.e._vad, self.e._engine = FakeWake(), FakeVoice(), FakeEngine(texts)
        self.play(3)
        self.log.clear()

    def _wake(self):
        self.log.append("wake")
        if self.music and self.ducks:
            self.song = SONG * 0.15

    def play(self, seconds, level=0.0):
        """The room for a while, with you talking when level is given. Returns how long
        it took until he had heard something, if he did."""
        before = len(self.heard)
        for i in range(ears_mod._frames(seconds)):
            self.e.hear(np.full(ears_mod.FRAME, max(level, self.song), dtype=np.float32)
                        * np.where(np.arange(ears_mod.FRAME) % 2, 1, -1))
            if not self.slow:
                self.write()
            if len(self.heard) > before:
                return i * ears_mod.FRAME / ears_mod.SAMPLE_RATE
        return None

    def write(self):
        while not self.e._todo.empty():
            self.e.write_next(timeout=0)

    def name(self, score=0.99):
        self.play(0.7, LOUD)
        self.e._wake.score = score
        self.play(0.06, LOUD)


def test_nothing_without_his_name():
    r = Room("play something else", music=True)
    r.play(20, LOUD)
    r.play(3)
    assert r.log == [] and r.e._engine.lengths == []  # not even written down


def test_name_and_question_in_one_breath():
    r = Room("Emporio, what time is it?")
    r.name()
    assert r.log == ["wake"]  # at once, before you've finished
    r.play(1, LOUD)
    waited = r.play(3)
    assert r.heard == ["Emporio, what time is it?"]
    assert waited < 0.45  # a question: no need to wait and see if there's more


def test_over_a_song_he_notices_you_stopped():
    r = Room("Emporio, tell me about Madrid.", music=True)
    r.name()
    r.play(1.2, LOUD)
    assert r.play(5) < 0.8 and r.heard == ["Emporio, tell me about Madrid."]


def test_song_after_just_his_name_isnt_a_question():
    """What happened at 00:15: "Emporio" in a song, and he answered the lyrics."""
    r = Room("Emporio.", music=True)
    r.name()
    r.play(12)  # the song goes on, turned down
    assert r.heard == [] and r.log == ["wake", "name only", "ignored"]


def test_just_his_name_then_the_question():
    r = Room("Emporio.", "what's the weather tomorrow?")
    r.name()
    r.play(5)
    assert r.log == ["wake", "name only"] and r.heard == []
    r.play(1.5, LOUD)
    r.play(1)
    assert r.heard == ["what's the weather tomorrow?"]


@pytest.mark.parametrize("said", ["Emporio.", "Emporio, um...", "Hey Emporio, hmm", "Emporio, let me think"])
def test_thinking_out_loud_is_still_just_his_name(said):
    r = Room(said)
    r.name()
    r.play(3)
    assert r.heard == [] and r.log[-1] == "name only"


def test_his_name_at_the_end():
    r = Room("What time is it, Emporio?")
    r.play(1.5, LOUD)
    r.name()
    r.play(2)
    assert r.heard == ["What time is it, Emporio?"]
    assert r.e._engine.lengths[0] > 2  # the question before his name was in the recording


def test_unsure_name_needs_the_words_to_agree():
    r = Room("another state of mind", music=True)
    r.name(score=0.6)
    r.play(3)
    assert r.heard == [] and "wake" not in r.log  # the music never went down
    r = Room("Emporia, next song", music=True)
    r.name(score=0.6)
    r.play(0.5, LOUD)
    r.play(2)
    assert r.heard == ["Emporio, next song"] and "wake" in r.log


def test_song_that_fooled_the_detector_gets_no_answer():
    r = Room("I got some fun, I got some fun", music=True)
    r.name(score=0.88)
    r.play(3)
    assert r.heard == [] and r.log == ["wake", "ignored"]


def test_loud_song_around_his_name_doesnt_lose_the_question():
    r = Room("", "what's the weather?", music=True)
    r.name()
    r.play(1, LOUD)
    r.play(1)
    assert r.heard == ["Emporio, what's the weather?"]
    assert r.e._engine.lengths[1] < r.e._engine.lengths[0] - 1


def test_a_maybe_becomes_sure_a_moment_later():
    r = Room("something else")
    r.name(score=0.6)
    r.e._wake.score = 0.97
    r.play(0.03, LOUD)
    assert r.log == ["wake"]


def test_half_sentence_waits_for_the_rest():
    r = Room("Emporio, open the", "Emporio, open the calculator")
    r.name()
    r.play(0.6, LOUD)
    assert r.play(1.2) is None  # "open the..." isn't finished
    r.play(0.6, LOUD)
    r.play(1)
    assert r.heard == ["Emporio, open the calculator"]


def test_half_sentence_is_answered_if_nothing_follows():
    r = Room("Emporio, open the")
    r.name()
    r.play(0.6, LOUD)
    r.play(3)
    assert r.heard == ["Emporio, open the"]


def test_old_text_is_never_used_after_you_say_more():
    r = Room("Emporio, play Drake", slow=True)
    r.name()
    r.play(0.5, LOUD)
    r.play(0.3)  # a breath: writing starts...
    r.play(0.5, LOUD)  # ...but you go on
    r.write()
    r.play(0.05)
    assert r.heard == [] and r.e._engine.lengths == []


def test_he_keeps_listening_while_something_is_written_down():
    """Before, he was deaf for as long as that took (up to 73 seconds on Fede's Mac)."""
    r = Room("Emporio, volume up", slow=True)
    r.name()
    r.play(0.5, LOUD)
    r.play(2)  # the text is taking long
    assert r.heard == [] and len(r.e._cap.audio) > ears_mod._frames(2)
    r.write()
    r.play(0.06)
    assert r.heard == ["Emporio, volume up"]


def test_calling_him_while_he_talks_interrupts():
    r = Room("Emporio, stop")
    r.e.pause()
    r.name()
    assert r.log == ["interrupt", "wake"]


def test_his_own_voice_doesnt_interrupt_him():
    r = Room("Emporio's online.")
    r.e.pause()
    r.own_name = True
    r.name()
    r.own_name = False
    r.play(1.2)
    r.name(score=0.8)  # over his own voice it has to be very clear
    assert r.log == []


def test_after_he_answers_only_his_name_counts(monkeypatch):
    monkeypatch.setattr(settings, "follow_up_seconds", 0.0)
    r = Room("There we go.")
    r.e.pause()
    r.e.resume()
    r.play(1.5, LOUD)
    r.play(2)
    assert r.heard == [] and r.log == []


def test_yes_counts_right_after_he_asked(monkeypatch):
    monkeypatch.setattr(settings, "follow_up_seconds", 0.0)
    for said, heard in (("Yes, send it.", ["Yes, send it."]), ("I got some fun, I got some fun", [])):
        r = Room(said)
        r.e.pause()
        r.e.resume(reply_seconds=8.0)
        r.play(1)
        r.play(0.7, LOUD)
        r.play(1.5)
        assert r.heard == heard


def test_failed_transcription_brings_the_music_back():
    r = Room(RuntimeError("boom"), music=True)
    r.name()
    r.play(1, LOUD)
    r.play(12)
    assert r.log[-1] == "ignored" and r.e._cap is None


def test_never_ending_noise_is_cut_off():
    r = Room("Emporio, hello there my friend", music=True, ducks=False)
    r.song = LOUD
    r.name()
    assert r.play(20) is not None  # a song he can't turn down doesn't hold him forever


@pytest.mark.parametrize("heard,fixed", [
    ("Emporia, what time is it?", "Emporio, what time is it?"),
    ("Hey Imporio next song", "Hey Emporio next song"),
    ("In porio, open Spotify", "Emporio, open Spotify"),
    ("Yo en Forio, ¿qué hora es?", "Yo Emporio, ¿qué hora es?"),
    ("What time is it, emporio?", "What time is it, Emporio?"),
])
def test_his_name_is_spelled_right(heard, fixed):
    assert ears_mod.fix_name(heard) == (fixed, True)


@pytest.mark.parametrize("text", ["state of mind", "for the video", "it's time", "", "I'm Lango."])
def test_other_words_arent_his_name(text):
    assert ears_mod.fix_name(text) == (text, False)


# ------------------------------------------------------------------ the text

def test_whisper_tries_only_once(monkeypatch):
    calls = []

    class Model:
        def __init__(self, *a, **k):
            pass

        def transcribe(self, audio, **kw):
            calls.append(kw)
            return iter([]), None

    import types
    monkeypatch.setitem(__import__("sys").modules, "faster_whisper", types.SimpleNamespace(WhisperModel=Model))
    speech.Whisper().transcribe(np.zeros(16000, dtype=np.float32))
    assert calls[0]["temperature"] == 0.0  # no retries: 3 s of song took 30 s
    # Told to expect his name, it "heard" it in every song.
    assert "initial_prompt" not in calls[0] and "hotwords" not in calls[0]


def test_slow_computer_keeps_whisper(monkeypatch):
    class Slow:
        accurate = True

        def transcribe(self, audio):
            time.sleep(0.02)
            return "", None

    class Light(Slow):
        accurate, name = False, "tiny.en"

    monkeypatch.setattr(settings, "speech_model", "auto")
    monkeypatch.setattr(speech, "parakeet_ready", lambda: True)
    monkeypatch.setattr(speech, "Parakeet", Slow)
    monkeypatch.setattr(speech, "Whisper", Light)
    assert isinstance(speech.load(), Slow) and speech.load().accurate
    monkeypatch.setattr(speech, "_TOO_SLOW_S", 0.001)
    assert speech.load().accurate is False


def test_damaged_download_is_never_used(monkeypatch, tmp_path):
    import types

    class Resp:
        headers = {"content-length": "4"}

        def __enter__(self): return self
        def __exit__(self, *a): return None
        def raise_for_status(self): return None
        def iter_content(self, n): return iter([b"nope"])

    monkeypatch.setattr(speech, "DATA_DIR", tmp_path)
    monkeypatch.setitem(__import__("sys").modules, "requests", types.SimpleNamespace(get=lambda *a, **k: Resp()))
    assert speech.download_parakeet() is False
    assert not speech.parakeet_ready() and not list((tmp_path / "models").glob("*.part"))


# --------------------------------------------------------- all of him together

def test_core_stops_talking_when_called(monkeypatch):
    from emporio.core import Emporio

    e = Emporio()
    stopped = []
    monkeypatch.setattr(e.voice, "stop", lambda: stopped.append(1))
    e.submit("an old answer", kind="say")
    e.state = "speaking"
    e._interrupted()
    assert stopped == [1] and e._cancelled.is_set() and e._jobs.empty() and e.state == "hearing"


def test_core_knows_when_hes_saying_his_own_name():
    from emporio.core import Emporio

    e = Emporio()
    e.state, e._saying = "speaking", ["Evening, Fede. Emporio's online."]
    assert e._saying_name()
    e._saying = ["It's five o'clock."]
    assert not e._saying_name()


def test_recording_goes_to_the_ai_only_when_the_text_may_be_wrong(monkeypatch):
    from emporio.core import Emporio

    e = Emporio()
    sent = []
    monkeypatch.setattr(e, "submit", lambda text, language=None, audio=None: sent.append(audio))
    e._on_heard("hi", None, "REC", True)
    e._on_heard("hi", None, "REC", False)
    assert sent == [None, "REC"]


def test_yes_window_only_for_a_waiting_email(monkeypatch):
    from emporio import google_services
    from emporio.core import Emporio

    monkeypatch.setattr(google_services, "current_draft", lambda: None)
    assert Emporio._waiting_for_yes() == 0
    monkeypatch.setattr(google_services, "current_draft", lambda: {"status": "draft"})
    assert Emporio._waiting_for_yes() > 0


def test_old_follow_up_setting_is_switched_off_once(monkeypatch, tmp_path):
    from emporio import config

    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setenv("FOLLOW_UP_SECONDS", "8")
    env = tmp_path / ".env"
    env.write_text("GEMINI_API_KEY=k\nFOLLOW_UP_SECONDS=8\n")
    config._migrate_settings()
    assert env.read_text() == "GEMINI_API_KEY=k\nFOLLOW_UP_SECONDS=0\n"
    env.write_text("FOLLOW_UP_SECONDS=8\n")  # your own choice, later
    config._migrate_settings()
    assert env.read_text() == "FOLLOW_UP_SECONDS=8\n"


class Remover:
    song_gone = True

    def stop(self):
        self.stopped = True


def test_song_taken_out_is_like_no_song():
    """The Mac plays a song but he doesn't hear it: a quiet room, and no waiting for the AI
    to listen to the recording."""
    r = Room("Emporio, what time is it?", music=True)
    r.song, r.ducks, r.e._remover, sure = HUSH, False, Remover(), []
    r.e.on_heard = lambda text, lang, audio, accurate: (r.heard.append(text), sure.append(accurate))
    r.play(7)
    r.name()
    r.play(1, LOUD)
    assert r.play(3) < 0.45 and sure == [True]


def test_what_is_left_of_a_very_loud_song_gets_a_second_listen():
    r = Room("Emporio, what time is it?", music=True)
    r.song, r.ducks, r.e._remover, sure = LOUD / 3, False, Remover(), []
    r.e.on_heard = lambda text, lang, audio, accurate: (r.heard.append(text), sure.append(accurate))
    r.play(7)
    r.name()
    assert r.e._cap.noisy and not r.e._cap.music


def test_song_taken_out_makes_him_easier_to_interrupt():
    r = Room("Emporio, stop.")
    r.e.pause()
    r.name(0.9)
    assert "interrupt" not in r.log
    r.e._remover = Remover()
    r.name(0.9)
    assert "interrupt" in r.log


def test_trouble_with_the_song_never_makes_him_deaf():
    class Broken(Remover):
        def clean(self, frame, when, wait):
            raise RuntimeError("no")

    r = Room("Emporio.")
    broken = r.e._remover = Broken()
    frame = np.zeros(ears_mod.FRAME, np.float32)
    assert r.e._without_song(frame, 1.0) is frame
    assert r.e._remover is None and broken.stopped
