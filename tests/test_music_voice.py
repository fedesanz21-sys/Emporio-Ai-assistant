"""Round five: hearing over music, playing the song you ask for, the human voice and
"Emporio, come back"."""

from __future__ import annotations

import json
import types

import numpy as np
import pytest

from emporio import duck as duck_mod
from emporio import ears as ears_mod
from emporio import quick
from emporio import spotify as sp
from emporio import voice as v
from emporio import window as win
from emporio.config import settings
from tests.test_speed import FakeModel


# ------------------------------------------------------------- hearing over music

def test_lyrics_before_his_name_are_dropped():
    wake = settings.wake_words
    said = "baby I want you tonight Emporio, what time is it?"
    assert ears_mod.from_the_name(said, wake) == "Emporio, what time is it?"
    assert ears_mod.from_the_name("yeah yeah Em porio play Drake", wake) == "Em porio play Drake"
    # The name at the end: the question came before it, so keep everything.
    assert ears_mod.from_the_name("what time is it, Emporio?", wake) == "what time is it, Emporio?"
    assert ears_mod.from_the_name("Emporio, next song", wake) == "Emporio, next song"


def test_quiet_recording_is_lifted():
    quiet = (np.sin(np.arange(16000) / 10) * 0.1 + 0.01).astype(np.float32)
    out = ears_mod.clean_audio(quiet)
    assert out.dtype == np.float32
    assert abs(float(out.mean())) < 1e-3  # offset removed
    assert 0.5 < float(np.max(np.abs(out))) <= 0.61
    loud = (np.sin(np.arange(1600) / 10) * 0.8).astype(np.float32)
    assert float(np.max(np.abs(ears_mod.clean_audio(loud)))) == pytest.approx(0.8, abs=0.01)


def test_names_are_boosted(monkeypatch):
    monkeypatch.setattr(settings, "extra_words", "Drake, Bad Bunny")
    prompt, hot = ears_mod.vocabulary()
    assert "Emporio" in hot and "Spotify" in hot and "Bad Bunny" in hot
    assert "Drake" in prompt
    e, heard, _ = _ears(["Emporio, play Drake"])
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert "Emporio" in e._model.calls[0]["hotwords"]


def _ears(texts, music=False):
    heard, woke = [], []
    e = ears_mod.Ears(on_heard=lambda *a: heard.append(a), on_state=lambda s: None,
                      music_on=lambda: music, on_wake=lambda: woke.append(1))
    e._model = FakeModel(texts)
    e.woke = woke
    return e, heard, woke


class WordsModel:
    """Says his name at a given second of the window."""

    def __init__(self, text, at):
        self.text, self.at, self.calls = text, at, []

    def transcribe(self, audio, **kw):
        self.calls.append(kw)
        words = [types.SimpleNamespace(word=w, start=self.at + i * 0.3) for i, w in enumerate(self.text.split())]
        return [types.SimpleNamespace(text=self.text, no_speech_prob=0.0, words=words)], None


def test_name_over_music_turns_it_down_and_cuts_the_song():
    e, _, woke = _ears([], music=True)
    e._model = WordsModel("Emporio what", at=1.0)
    frames = [np.zeros(ears_mod.FRAME, dtype=np.float32)] * 200  # 6 s of talking + music
    cut = e._spot(frames)
    assert woke == [1] and e._woke and e._music_utt
    window = int(ears_mod._SPOT_WINDOW_S * ears_mod.SAMPLE_RATE / ears_mod.FRAME)
    expected = 200 - window + int((1.0 - ears_mod._SPOT_BACK_S) * ears_mod.SAMPLE_RATE / ears_mod.FRAME)
    assert cut == expected  # the recording now starts just before his name


def test_song_without_his_name_is_left_alone():
    e, _, woke = _ears([], music=True)
    e._model = WordsModel("I want you tonight", at=0.2)
    assert e._spot([np.zeros(ears_mod.FRAME, dtype=np.float32)] * 100) is None
    assert woke == []


def test_music_sentence_keeps_only_the_part_for_him(monkeypatch):
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, woke = _ears(["shawty got me going crazy Emporio, what time is it?"], music=True)
    e._music_utt = True
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert heard[0][0] == "Emporio, what time is it?" and heard[0][1] is True
    assert woke == [1]  # missed while talking: turned down now


def test_question_after_his_name_over_music_turns_it_down_at_once():
    e, _, woke = _ears([], music=True)
    e._name_until = ears_mod.time.time() + 5
    e._begin()
    assert woke == [1] and e.talking


def test_talking_over_music_without_his_name_does_nothing(monkeypatch):
    """Right after he answers, music back on: chatting or singing along doesn't wake him."""
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, woke = _ears(["what time is it"], music=True)
    e._follow_up_until = ears_mod.time.time() + 5  # the usual no-name window
    e._begin()
    assert woke == []  # music stays up
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert heard[0][1] is False  # ignored


def test_without_music_the_no_name_window_still_works(monkeypatch):
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, _ = _ears(["what about tomorrow"], music=False)
    e._follow_up_until = ears_mod.time.time() + 5
    e._speech_started = ears_mod.time.time()
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert heard[0][1] is True


def test_name_then_question_over_music(monkeypatch):
    monkeypatch.setattr(settings, "whisper_language", "en")
    names = []
    e = ears_mod.Ears(on_heard=lambda *a: heard.append(a), on_state=lambda s: None,
                      on_name_only=lambda: names.append(1), music_on=lambda: True, on_wake=lambda: None)
    heard = []
    e._model = FakeModel(["Emporio.", "what time is it"])
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert names == [1] and e._name_until > ears_mod.time.time()
    e._speech_started = ears_mod.time.time()
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert heard[0][0] == "what time is it" and heard[0][1] is True
    assert e._name_until == 0.0  # next time over music needs his name again


def test_song_words_dont_sound_like_his_name_over_music():
    wake = settings.wake_words
    assert not ears_mod.find_wake("we built an empire", wake, strict=True)
    assert not ears_mod.find_wake("imperial march", wake, strict=True)
    for said in ["Emporio, next song", "Imperio pon Tusa", "Emporium play Drake", "em porio what's up"]:
        assert ears_mod.find_wake(said, wake, strict=True), said


def test_no_music_no_extra_work():
    e, _, woke = _ears([], music=False)
    e._begin()
    assert woke == [] and not e._music_playing()


# ------------------------------------------------------------------ the ducker

class FakePlayers:
    def __init__(self, volumes):
        self.volumes = dict(volumes)  # only the playing ones
        self.scripts = []

    def run(self, script):
        self.scripts.append(script)
        if "player state is playing" in script and "as integer)" in script:
            out = ""
            for app, vol in self.volumes.items():
                out += f"{app}={vol};"
                self.volumes[app] = round(vol * settings.duck_level)
            return out
        if "player state is playing" in script:
            return ",".join(self.volumes) + ("," if self.volumes else "")
        for app in list(self.volumes):
            marker = f'tell application "{app}" to set sound volume to '
            if marker in script:
                self.volumes[app] = int(script.split(marker)[1].split("\n")[0])
        return ""


@pytest.fixture
def ducker(monkeypatch, tmp_path):
    monkeypatch.setattr(duck_mod, "IS_MAC", True)
    monkeypatch.setattr(settings, "duck_music", True)
    monkeypatch.setattr(settings, "duck_level", 0.15)
    monkeypatch.setattr(duck_mod, "_players", lambda: ["Spotify", "Music"])
    monkeypatch.setattr(duck_mod, "_SAVED", tmp_path / "ducked.json")
    players = FakePlayers({"Spotify": 80})
    busy = {"now": False}
    d = duck_mod.Ducker(busy=lambda: busy["now"], run=players.run)
    d.players, d.busy = players, busy
    return d


def test_music_goes_down_and_comes_back(ducker):
    assert ducker.refresh() is True and ducker.music_on()
    ducker.duck()
    assert ducker.players.volumes["Spotify"] == 12
    assert json.loads(duck_mod._SAVED.read_text()) == {"Spotify": 80}
    ducker.duck()  # already down: nothing more
    assert ducker.players.volumes["Spotify"] == 12
    ducker.restore()
    assert ducker.players.volumes["Spotify"] == 80
    assert not duck_mod._SAVED.exists()


def test_music_stays_down_while_you_talk(ducker):
    ducker.duck()
    ducker.busy["now"] = True
    ducker._release_when_quiet()
    assert ducker.players.volumes["Spotify"] == 12  # still talking
    ducker.busy["now"] = False
    ducker._cancel_timer()
    ducker._release_when_quiet()
    assert ducker.players.volumes["Spotify"] == 80


def test_release_waits_then_restores(ducker):
    ducker.duck()
    ducker.release(after=0.01)
    ducker._timer.join(1)
    assert ducker.players.volumes["Spotify"] == 80


def test_music_comes_back_after_a_crash(ducker):
    duck_mod._SAVED.write_text(json.dumps({"Spotify": 70}))
    ducker.players.volumes["Spotify"] = 10
    ducker.recover()
    assert ducker.players.volumes["Spotify"] == 70 and not duck_mod._SAVED.exists()


def test_nothing_playing_nothing_changes(ducker):
    ducker.players.volumes = {}
    assert ducker.refresh() is False
    ducker.duck()
    assert not ducker._saved and not duck_mod._SAVED.exists()


def test_ducker_is_off_outside_a_mac(monkeypatch):
    monkeypatch.setattr(duck_mod, "IS_MAC", False)
    d = duck_mod.Ducker(run=lambda s: pytest.fail("no AppleScript off a Mac"))
    d.duck()
    d.release()
    assert d.refresh() is False and not d.music_on()


def test_volume_parsing():
    assert duck_mod.parse_volumes("Spotify=80;Music=35;") == {"Spotify": 80, "Music": 35}
    assert duck_mod.parse_volumes("") == {}
    assert duck_mod.parse_volumes("Evil=1;") == {}


# ------------------------------------------------------------- play the song

def test_song_queries():
    assert sp.deezer_queries("Passion Fruit by Drake") == ['track:"Passion Fruit" artist:"Drake"',
                                                           "Passion Fruit by Drake"]
    assert sp.deezer_queries("passion fruit drake.") == ["passion fruit drake"]


def test_song_is_found_without_spotify_sign_in(monkeypatch):
    calls = []

    class Resp:
        def __init__(self, data):
            self.data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self.data

    def get(url, params=None, timeout=None):
        calls.append((url, params))
        if "deezer" in url:
            return Resp({"data": [{"id": 1, "title": "Passionfruit", "link": "https://www.deezer.com/track/1",
                                   "artist": {"name": "Drake"}}]})
        return Resp({"linksByPlatform": {"spotify": {
            "url": "https://open.spotify.com/track/5mCPDVBb16L4XQwDdbRUpz",
            "nativeAppUriDesktop": "spotify:track:5mCPDVBb16L4XQwDdbRUpz"}}})

    monkeypatch.setattr(sp.requests, "get", get)
    monkeypatch.setattr(sp, "configured", lambda: False)
    found = sp.find("Passion Fruit by Drake")
    assert found == {"type": "track", "uri": "spotify:track:5mCPDVBb16L4XQwDdbRUpz",
                     "name": "Passionfruit", "by": "Drake"}
    assert calls[0][1]["q"] == 'track:"Passion Fruit" artist:"Drake"'
    assert calls[1][1]["url"] == "https://www.deezer.com/track/1"


@pytest.fixture
def mac(monkeypatch):
    from emporio import pc_control as pc

    monkeypatch.setattr(quick, "IS_MAC", True)
    did = []
    monkeypatch.setattr(pc, "spotify", lambda q, k: did.append((q, k)) or f"Playing {q} on Spotify.")
    monkeypatch.setattr(pc, "media", lambda a, s=5: did.append(("media", a)) or "Done.")
    return did


@pytest.mark.parametrize("said,query,kind", [
    ("Emporio, play Passion Fruit Drake.", "passion fruit drake", "any"),
    ("Yo Emporio, play Passion Fruit by Drake", "passion fruit by drake", "any"),
    ("Emporio play Blinding Lights on Spotify", "blinding lights", "any"),
    ("Emporio, ponme Tusa en Spotify", "tusa", "any"),
    ("Emporio, play the album Scorpion", "scorpion", "album"),
    ("Emporio, put on some Drake", "drake", "any"),
])
def test_play_a_song_is_instant(mac, said, query, kind):
    found = quick.match(said)
    assert found is not None and found.tool == "play_spotify"
    assert found.args == {"query": query, "kind": kind}
    assert found.background  # he answers right away while Spotify starts it
    found.run()
    assert mac[-1] == (query, kind)
    assert not found.failed("Playing Passionfruit by Drake on Spotify.")
    assert found.failed("Opened Spotify search for 'x'")


@pytest.mark.parametrize("said", [
    "Emporio, play a game", "Emporio, play it", "Emporio, pon el modo medianoche",
    "Emporio, play some music", "Emporio, play the next song",
])
def test_not_a_song(mac, said):
    found = quick.match(said)
    assert found is None or found.tool != "play_spotify" or found.args["query"] == ""


# ---------------------------------------------------------------- come back

@pytest.mark.parametrize("said", [
    "Emporio, come back.", "Emporio come back", "Hey Emporio, come back here",
    "Back to Emporio", "Go back to Emporio.", "Switch to Emporio", "Emporio, full screen",
    "Emporio, show yourself", "Emporio, vuelve", "Emporio, vuelve aquí", "Emporio, pantalla completa",
    "Open Emporio",
])
def test_come_back_phrases(said):
    found = quick.match(said)
    assert found is not None and found.tool == "show_emporio", said
    assert found.reply(False) == "I'm back." and found.reply(True) == "Aquí estoy."
    assert not found.background  # instant


def test_go_back_is_still_previous_song(mac):
    found = quick.match("Emporio, go back")
    assert found.tool == "media_control" and found.args["action"] == "previous"


def test_come_back_phrase_constant():
    assert quick.match(quick.COME_BACK_PHRASE).tool == "show_emporio"


class FakeWindow:
    uid = "master"

    def __init__(self):
        self.calls = []

    def restore(self):
        self.calls.append("restore")

    def show(self):
        self.calls.append("show")

    def toggle_fullscreen(self):
        self.calls.append("fullscreen")


def test_window_comes_to_front_in_full_screen(monkeypatch):
    monkeypatch.setattr(win.sys, "platform", "linux")
    api = win.WindowApi()
    api.window = FakeWindow()
    assert win.bring_back() == "Emporio is in front, full screen."
    assert api.window.calls == ["restore", "show", "fullscreen"]
    win.bring_back()  # already full screen: don't toggle it off
    assert api.window.calls[3:] == ["restore", "show"]
    api.toggle_fullscreen()  # the green dot leaves full screen
    win.bring_back()
    assert api.window.calls[-1] == "fullscreen"


def test_come_back_in_browser_mode(monkeypatch):
    opened = []
    monkeypatch.setattr(win, "_current", None)
    import webbrowser

    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url))
    assert "browser" in win.bring_back()
    assert opened == [f"http://127.0.0.1:{settings.port}/"]


def test_the_ai_can_bring_him_back_too(monkeypatch):
    from emporio import brain
    from emporio.free_brain import ACTION_TOOLS, confirmation

    assert any(t["name"] == "show_emporio" for t in brain.TOOLS)
    assert "show_emporio" in ACTION_TOOLS
    monkeypatch.setattr(win, "bring_back", lambda: "Emporio is in front, full screen.")
    assert brain.run_tool("show_emporio", {}) == "Emporio is in front, full screen."
    assert confirmation("show_emporio", {}, "x", False) == "I'm back."


# ------------------------------------------------------------------ the voice

class FakeSession:
    def __init__(self, status=200, body=b""):
        self.status, self.body, self.posts = status, body, []
        self.headers = {}

    def post(self, url, params=None, json=None, timeout=None):
        self.posts.append((url, params, json))
        return types.SimpleNamespace(status_code=self.status, content=self.body, text="quota",
                                     raise_for_status=lambda: None if self.status == 200 else
                                     (_ for _ in ()).throw(RuntimeError(self.status)))


@pytest.fixture
def eleven(monkeypatch):
    monkeypatch.setattr(settings, "elevenlabs_api_key", "k")
    monkeypatch.setattr(settings, "elevenlabs_voice_id", "nPczCjzI2devNBz1zQrb")
    monkeypatch.setattr(v, "_eleven_off_until", 0.0)
    pcm = (np.sin(np.arange(2400) / 5) * 12000).astype("<i2").tobytes()
    session = FakeSession(body=pcm)
    monkeypatch.setattr(v, "_session", lambda: session)
    return session


def test_human_voice_is_fast_raw_audio(eleven):
    wav = v._elevenlabs("Yo Fede.")
    url, params, body = eleven.posts[0]
    assert url.endswith("/text-to-speech/nPczCjzI2devNBz1zQrb/stream")
    assert params == {"output_format": f"pcm_{v.PLAY_RATE}"}  # nothing to unpack
    assert body["model_id"] == settings.elevenlabs_model
    samples = v.decode(wav)
    assert abs(len(samples) - 2400) < 10 and float(np.max(np.abs(samples))) > 0.3


def test_used_up_voice_falls_back_for_a_while(eleven, monkeypatch):
    eleven.status = 402
    with pytest.raises(RuntimeError):
        v._elevenlabs("Hello.")
    assert not v.eleven_on()  # the free voice speaks for the next 10 minutes
    monkeypatch.setattr(v, "_eleven_off_until", 0.0)
    assert v.eleven_on()


def test_human_voice_skips_the_mac_live_voice(eleven, monkeypatch):
    monkeypatch.setattr(v, "_engine", lambda: "mac")
    assert v.live_mac_voice("Hello there.", False) is None


def test_default_voice_is_deep_male(monkeypatch):
    from emporio import config

    monkeypatch.setenv("ELEVENLABS_API_KEY", "k")
    monkeypatch.delenv("ELEVENLABS_VOICE_ID", raising=False)
    assert config.Settings().elevenlabs_voice_id == "nPczCjzI2devNBz1zQrb"  # Brian
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    assert config.Settings().elevenlabs_voice_id == ""


def test_song_alone_is_not_written_out_in_full(monkeypatch):
    """Music with no name in it: only its last seconds are checked, so he stays quick."""
    import threading

    lengths = []

    class Model:
        def transcribe(self, audio, **kw):
            lengths.append((len(audio), kw.get("word_timestamps", False)))
            return [types.SimpleNamespace(text="la la la", no_speech_prob=0.0, words=[])], \
                types.SimpleNamespace(language="en")

    e, heard, woke = _ears([], music=True)
    e._model = Model()
    loud = (np.sin(np.arange(ears_mod.FRAME) / 3) * 0.2).astype(np.float32)
    for _ in range(int(8 * ears_mod.SAMPLE_RATE / ears_mod.FRAME)):
        e._frames.put(loud)
    for _ in range(int(1 * ears_mod.SAMPLE_RATE / ears_mod.FRAME)):
        e._frames.put(np.zeros(ears_mod.FRAME, dtype=np.float32))
    t = threading.Thread(target=e._segment_loop, daemon=True)
    t.start()
    for _ in range(200):
        if any(not wt for _, wt in lengths):
            break
        ears_mod.time.sleep(0.01)
    e.stop()
    t.join(2)
    final = [n for n, wt in lengths if not wt]
    assert final and final[0] <= 3.2 * ears_mod.SAMPLE_RATE  # not all 8 seconds
    assert any(wt for _, wt in lengths)  # it was listening for his name meanwhile
    assert not any(h[1] for h in heard) and woke == []


# ------------------------------------------------- round six: chat text, pauses, speed

def _filtered(chunks):
    from emporio.free_brain import HeardFilter

    got = []
    f = HeardFilter(got.append)
    out = "".join(f.feed(c) for c in chunks) + f.close()
    return out, got


def test_chat_shows_what_gemini_heard():
    out, got = _filtered(["It's 9:15.", "<he", "ard>What time", " is it?</heard>"])
    assert out.strip() == "It's 9:15." and got == ["What time is it?"]
    out, got = _filtered(["Poniendo Tusa. <heard>Pon Tusa</heard>"])
    assert out.strip() == "Poniendo Tusa." and got == ["Pon Tusa"]
    out, got = _filtered(["  <heard>Pon Tusa</heard>Poniendo Tusa."])  # at the start works too
    assert out.strip() == "Poniendo Tusa." and got == ["Pon Tusa"]


def test_first_sentence_isnt_held_back_by_the_tag():
    from emporio.free_brain import HeardFilter

    f = HeardFilter()
    assert f.feed("It's 9:15.") == "It's 9:15."
    assert f.feed("<hea") == " "  # sentence ends now, so he can say it at once


def test_answer_without_the_tag_is_untouched():
    out, got = _filtered(["It's ", "sunny."])
    assert out == "It's sunny." and got == []
    out, got = _filtered(["<", "b>bold</b>"])
    assert out.strip() == "<b>bold</b>" and got == []
    out, got = _filtered(["2 < 3"])
    assert out.strip() == "2 < 3"
    out, got = _filtered(["<heard>never closed"])
    assert out.strip() == "" and got == []  # never spoken out loud


def test_heard_text_replaces_the_rough_guess(monkeypatch):
    from tests.test_free_brain import FakeResp, make

    def streamed(body):
        lines = [b'data: {"choices":[{"delta":{"content":"<heard>Play Passionfruit"}}]}',
                 b'data: {"choices":[{"delta":{"content":" by Drake</heard>Sure."}}]}', b"data: [DONE]"]
        r = FakeResp(200, {})
        r.iter_lines = lambda: iter(lines)
        return r

    monkeypatch.setattr(settings, "gemini_api_key", "g")
    monkeypatch.setattr(settings, "brain_provider", "gemini")
    b, sent = make(monkeypatch, [streamed])
    spoken, heard = [], []
    reply = b.respond("play passion fruit dray", "en", np.ones(1600, dtype=np.float32),
                      on_text=spoken.append, on_heard=heard.append)
    assert reply.strip() == "Sure." and "".join(spoken).strip() == "Sure."
    assert heard == ["Play Passionfruit by Drake"]
    user = [m for m in b.messages if m["role"] == "user"][-1]
    assert user["content"].endswith("Play Passionfruit by Drake")  # remembered right too
    sent_text = sent[0]["body"]["messages"][-1]["content"][1]["text"]
    assert "<heard>" in sent_text


@pytest.mark.parametrize("said", ["Emporio.", "Emporio, um...", "Hey Emporio, hmm", "Emporio, let me think",
                                  "Emporio, so..."])
def test_name_then_thinking_waits_for_you(said, monkeypatch):
    monkeypatch.setattr(settings, "whisper_language", "en")
    names = []
    e = ears_mod.Ears(on_heard=lambda *a: pytest.fail("answered too soon"), on_state=lambda s: None,
                      on_name_only=lambda: names.append(1))
    e._model = FakeModel([said])
    e._speech_started = 1.0
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert names == [1]
    assert e._follow_up_until - ears_mod.time.time() > 15  # time to think


@pytest.mark.parametrize("said", ["Emporio, what's the", "Emporio, open the", "Emporio, ponme la",
                                  "Emporio, play some songs from the"])
def test_half_sentence_waits_for_the_rest(said):
    assert ears_mod._looks_unfinished(said)


def test_full_sentences_go_straight_through():
    for said in ["Emporio, what time is it?", "Emporio, open Spotify", "Emporio, play Passionfruit by Drake",
                  "Emporio, what's the weather like", "Emporio, turn it on", "Emporio, what is this",
                  "Emporio, what's on", "Emporio, can you play"]:
        assert not ears_mod._looks_unfinished(said)


# ------------------------------------------- music dropouts and his name over music

class SegModel:
    """Returns one segment with the given confidence."""

    def __init__(self, text, no_speech=0.0, logprob=-0.2):
        self.text, self.no_speech, self.logprob = text, no_speech, logprob

    def transcribe(self, audio, **kw):
        seg = types.SimpleNamespace(text=self.text, no_speech_prob=self.no_speech, avg_logprob=self.logprob,
                                    words=[types.SimpleNamespace(word=w, start=0.3 * i)
                                           for i, w in enumerate(self.text.split())])
        return [seg], types.SimpleNamespace(language="en")


def _ears_ignored(music=True):
    heard, ignored = [], []
    e = ears_mod.Ears(on_heard=lambda *a: heard.append(a), on_state=lambda s: None,
                      music_on=lambda: music, on_wake=lambda: None, on_ignored=lambda: ignored.append(1))
    return e, heard, ignored


def test_nothing_heard_brings_the_music_back(monkeypatch):
    """The 30 s silence: the music was turned down, then the sentence came out empty and
    nothing ever turned it back up."""
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, ignored = _ears_ignored()
    e._model = SegModel("")
    e._woke = e._music_utt = True
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert heard == [] and ignored == [1]


def test_failed_transcription_brings_the_music_back(monkeypatch):
    e, _, ignored = _ears_ignored()

    class Broken:
        def transcribe(self, *a, **kw):
            raise RuntimeError("boom")

    e._model = Broken()
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert ignored == [1]


def test_music_stays_down_while_waiting_for_the_question(monkeypatch):
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, _, ignored = _ears_ignored()
    e._model = SegModel("")
    e._name_until = ears_mod.time.time() + 10
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert ignored == []


def test_unsure_name_over_music_is_ignored(monkeypatch):
    """Whisper 'hearing' his name in a song (low confidence) doesn't make him answer."""
    monkeypatch.setattr(settings, "whisper_language", "en")
    for model in (SegModel("Emporio", logprob=-1.4), SegModel("Emporio what's up", no_speech=0.5)):
        e, heard, _ = _ears_ignored()
        e._model = model
        e._handle(np.ones(16000, dtype=np.float32) * 0.1)
        assert heard == [] or heard[0][1] is False
    e, heard, _ = _ears_ignored()
    e._model = SegModel("Emporio, what time is it?")
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert heard[0][1] is True


def test_unsure_name_doesnt_turn_the_music_down():
    e, _, _ = _ears_ignored()
    woke = []
    e.on_wake = lambda: woke.append(1)
    e._model = SegModel("Emporio what", logprob=-1.5)
    assert e._spot([np.zeros(ears_mod.FRAME, dtype=np.float32)] * 100) is None and woke == []


def test_name_heard_over_music_isnt_lost_in_the_full_sentence(monkeypatch):
    """The quick check heard 'Emporio'; the full sentence wrote it a bit off: still for him."""
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, _ = _ears_ignored()
    e._model = SegModel("Emporio what")
    e._spot([np.zeros(ears_mod.FRAME, dtype=np.float32)] * 100)
    e._model = SegModel("Emporia, what time is it?")
    e._handle(np.ones(16000, dtype=np.float32) * 0.1)
    assert heard[0][1] is True


def test_sentence_over_music_ends_when_you_stop(monkeypatch):
    """After his name the song keeps the mic 'loud': he still notices you stopped,
    instead of waiting 20 s."""
    monkeypatch.setattr(settings, "whisper_language", "en")
    e, heard, _ = _ears_ignored()
    e._model = SegModel("Emporio what time is it")
    rng = np.random.default_rng(1)
    for _ in range(int(10 * ears_mod.SAMPLE_RATE / ears_mod.FRAME)):  # 10 s of steady song
        e._frames.put((rng.standard_normal(ears_mod.FRAME) * 0.05).astype(np.float32))
    handled = []
    e._handle = lambda audio, final=False: (handled.append(len(audio)), e._stop.set())
    loop = ears_mod.threading.Thread(target=e._segment_loop, daemon=True)
    loop.start()
    loop.join(5)
    e._stop.set()
    assert handled and handled[0] / ears_mod.SAMPLE_RATE < 5


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(duck_mod.time, "time", lambda: now["t"])
    return now


def test_song_noise_cant_keep_the_music_down(ducker, clock):
    ducker.duck()
    ducker.busy["now"] = True  # the song itself sounds like talking
    ducker.release(after=1.5)
    ducker._cancel_timer()
    ducker._release_when_quiet()
    assert ducker.players.volumes["Spotify"] == 12
    clock["t"] += duck_mod._TALK_HOLD_S + 2
    ducker._cancel_timer()
    ducker._release_when_quiet()
    assert ducker.players.volumes["Spotify"] == 80


def test_music_stays_down_while_he_answers(ducker, clock):
    answering = {"now": True}
    ducker._answering = lambda: answering["now"]
    ducker.duck()
    clock["t"] += 60
    ducker._cancel_timer()
    ducker._release_when_quiet()
    ducker._check_stuck()
    assert ducker.players.volumes["Spotify"] == 12
    answering["now"] = False
    ducker._cancel_timer()
    ducker._release_when_quiet()
    assert ducker.players.volumes["Spotify"] == 80


def test_music_never_stays_quiet_for_nothing(ducker, clock):
    ducker.duck()  # turned down, but nobody ever says to bring it back
    ducker._check_stuck()
    assert ducker.players.volumes["Spotify"] == 12  # too soon
    clock["t"] += duck_mod._MAX_DOWN_S + 1
    ducker._check_stuck()
    assert ducker.players.volumes["Spotify"] == 80
