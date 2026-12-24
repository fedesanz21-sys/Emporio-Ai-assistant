"""The Music theme: what's playing, its lyrics, and switching to it by voice."""

from __future__ import annotations

import pytest

from emporio import bus, core, music, quick


def test_lrc_lines_are_timed_and_sorted():
    lines = music.parse_lrc("[00:12.50] First line\n[ar: Someone]\n[01:02.00][00:05.00] Twice\n[00:20.10]\n")
    assert lines == [
        {"t": 5000, "text": "Twice"},
        {"t": 12500, "text": "First line"},
        {"t": 20100, "text": ""},
        {"t": 62000, "text": "Twice"},
    ]


def test_mac_answer_becomes_a_track():
    sep = music._SEP
    out = sep.join(["playing", "Passionfruit", "Drake", "More Life", "298941", "61,25",
                    "spotify:track:abc", "https://i.scdn.co/image/xyz"])
    t = music.parse_mac(out)
    assert t["title"] == "Passionfruit" and t["artist"] == "Drake"
    assert t["position_ms"] == 61250 and t["duration_ms"] == 298941
    assert t["playing"] and t["art_url"] == "https://i.scdn.co/image/xyz"
    assert music.parse_mac("stopped" + sep * 7) is None
    assert music.parse_mac("") is None


def test_web_api_answer_becomes_a_track():
    data = {
        "is_playing": False, "progress_ms": 1234,
        "item": {"uri": "spotify:track:1", "name": "Hotline Bling", "duration_ms": 267000,
                 "artists": [{"name": "Drake"}],
                 "album": {"name": "Views", "images": [{"url": "small", "width": 64}, {"url": "big", "width": 640}]}},
    }
    t = music.from_web_api(data)
    assert t["art_url"] == "big" and t["artist"] == "Drake" and not t["playing"] and t["position_ms"] == 1234
    assert music.from_web_api({"item": None}) is None


def test_lyrics_prefer_synced_and_fall_back_to_search(monkeypatch):
    calls = []

    class R:
        def __init__(self, code, data):
            self.status_code, self._data = code, data

        def json(self):
            return self._data

    def fake_get(url, params=None, **kw):
        calls.append(url)
        if url.endswith("/get"):
            return R(404, {})
        return R(200, [{"plainLyrics": "a\nb"}, {"syncedLyrics": "[00:01.00] hi"}])

    monkeypatch.setattr(music.requests, "get", fake_get)
    music._lyrics_cache.clear()
    got = music.lyrics({"id": "x1", "title": "Song", "artist": "Drake, Rihanna", "duration_ms": 200000})
    assert got == {"synced": True, "lines": [{"t": 1000, "text": "hi"}]}
    assert len(calls) == 2
    music.lyrics({"id": "x1", "title": "Song", "artist": "Drake"})
    assert len(calls) == 2  # cached


def test_cover_proxy_only_downloads_https(monkeypatch):
    monkeypatch.setattr(music.requests, "get", lambda *a, **k: pytest.fail("should not download"))
    assert music.cover_bytes("http://127.0.0.1/secret") is None
    assert music.cover_bytes("file:///etc/passwd") is None


@pytest.mark.parametrize("said,theme", [
    ("Emporio, music mode", "music"),
    ("Emporio switch to music theme", "music"),
    ("Emporio, pon el modo música", "music"),
    ("Emporio, spotify mode", "music"),
])
def test_music_theme_by_voice(said, theme):
    found = quick.match(said)
    assert found and found.tool == "set_theme" and found.args == {"theme": theme}


@pytest.mark.parametrize("said", ["Emporio, pon música", "Emporio play some music", "Emporio, put on spotify"])
def test_playing_music_is_not_the_theme(said):
    found = quick.match(said)
    assert not found or found.tool != "set_theme"


@pytest.mark.parametrize("said,view", [
    ("Emporio, show the lyrics", "lyrics"),
    ("Emporio, pon la letra", "lyrics"),
    ("Emporio, hide the lyrics", "cover"),
    ("Emporio, quita la letra", "cover"),
    ("Emporio, cover and lyrics", "both"),
    ("Emporio, portada y letra", "both"),
])
def test_lyrics_views_by_voice(said, view, monkeypatch):
    sent = []
    monkeypatch.setattr(bus, "emit", sent.append)
    found = quick.match(said)
    assert found and found.tool == "lyrics" and found.args == {"view": view}
    found.run()
    assert sent == [{"type": "theme", "theme": "music"}, {"type": "music_view", "view": view}]


def test_music_is_a_theme():
    assert "music" in core.THEMES


class _RightAway:
    """A thread that does its work on start, so tests see the result."""

    def __init__(self, target, args=(), **kw):
        self.start = lambda: target(*args)


class _FakeMusic:
    following = None

    def up_next(self):
        return dict(self.following) if self.following else None

    def cover_bytes(self, url):
        return b"x", "image/jpeg"

    def __init__(self):
        self.track = None
        self.lyric_calls = 0

    def now_playing(self):
        return dict(self.track) if self.track else None

    def lyrics(self, track):
        self.lyric_calls += 1
        return {"synced": False, "lines": [{"t": 0, "text": "la"}]}


def test_music_loop_sends_song_then_lyrics_then_only_changes(monkeypatch):
    e = core.Emporio.__new__(core.Emporio)
    e.music = {"track": None, "lyrics": None}
    sent = []
    e.broadcast = sent.append
    monkeypatch.setattr(core.threading, "Thread", _RightAway)
    m = _FakeMusic()
    m.track = {"id": "1", "title": "A", "artist": "B", "art_url": "https://x/y.jpg",
               "position_ms": 0, "duration_ms": 100000, "playing": True}
    e._music_tick(m)
    assert sent[0]["type"] == "music" and sent[0]["track"]["title"] == "A"
    assert sent[0]["track"]["art"].startswith("/music/art?v=")
    assert sent[1] == {"type": "music", "lyrics": {"synced": False, "lines": [{"t": 0, "text": "la"}]}}
    sent.clear()
    e._music_tick(m)  # same song, same place: nothing to tell the page
    assert sent == []
    m.track["playing"] = False
    e._music_tick(m)
    assert sent and sent[0]["track"]["playing"] is False and "lyrics" not in sent[0]
    assert m.lyric_calls == 1


def test_controls_on_a_mac_use_the_spotify_app(monkeypatch):
    from emporio import mac_control as mc

    ran = []
    monkeypatch.setattr(music, "IS_MAC", True)
    monkeypatch.setattr(mc, "is_running", lambda app: True)
    monkeypatch.setattr(mc, "osascript", lambda s, timeout=15: ran.append(s) or "")
    assert music.control("next")
    assert music.control("seek", 61500)
    assert ran == ['tell application "Spotify" to next track',
                   'tell application "Spotify" to set player position to 61.50']
    assert not music.control("rm -rf")


def test_controls_fall_back_to_the_web_api(monkeypatch):
    from emporio import mac_control as mc
    from emporio import spotify

    calls = []

    class R:
        status_code = 204

    monkeypatch.setattr(music, "IS_MAC", True)
    monkeypatch.setattr(mc, "is_running", lambda app: False)
    monkeypatch.setattr(spotify, "configured", lambda: True)
    monkeypatch.setattr(spotify, "_call", lambda m, p, **kw: calls.append((m, p, kw.get("params"))) or R())
    assert music.control("seek", 1000)
    assert music.control("play_pause", playing=True)
    assert calls == [("PUT", "/me/player/seek", {"position_ms": 1000}), ("PUT", "/me/player/pause", None)]


def test_ui_control_message_runs_and_refreshes(monkeypatch):
    import threading

    e = core.Emporio.__new__(core.Emporio)
    e.music = {"track": {"id": "1", "playing": True}, "lyrics": None}
    e._music_lock = threading.Lock()
    sent, done = [], []
    e.broadcast = sent.append
    monkeypatch.setattr(music, "control", lambda a, p, playing: done.append((a, p, playing)) or True)
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    monkeypatch.setattr(e, "_music_tick", lambda m: done.append("tick"), raising=False)
    e._music_control({"type": "music_control", "action": "seek", "position_ms": "4200"})
    assert done == [("seek", 4200, True), "tick"]
    monkeypatch.setattr(music, "control", lambda a, p, playing: False)
    e._music_control({"action": "next"})
    assert sent and sent[-1]["type"] == "notice"


@pytest.mark.parametrize("said", [
    "Emporio, screensaver", "Emporio, put the screensaver on", "Emporio screen saver mode",
    "Emporio, pon el salvapantallas", "Emporio, modo reposo",
])
def test_screensaver_by_voice(said, monkeypatch):
    sent = []
    monkeypatch.setattr(bus, "emit", sent.append)
    found = quick.match(said)
    assert found and found.tool == "music_saver"
    found.run()
    assert sent == [{"type": "theme", "theme": "music"}, {"type": "music_saver", "on": True}]


def test_calling_him_tells_the_screen(monkeypatch):
    """Saying his name sends 'called', so the screensaver can step aside."""
    app = core.Emporio.__new__(core.Emporio)
    sent, asked = [], []
    app.broadcast = sent.append
    app.submit = lambda text, **kw: asked.append(text)

    class Ducker:
        def duck_soon(self): pass
        def release(self, after=0): pass

    app.ducker = Ducker()
    app._woken()
    app._on_heard("what time is it", True)
    app._on_heard("just the song", False)
    assert sent == [{"type": "called"}, {"type": "called"}]
    assert asked == ["what time is it"]


# ------------------------------------------------------------ quick song changes


def _music_core(monkeypatch):
    import threading

    e = core.Emporio.__new__(core.Emporio)
    e.music = {"track": None, "lyrics": None, "next": None}
    e._music_lock = threading.Lock()
    e.sent = []
    e.broadcast = e.sent.append
    monkeypatch.setattr(core.threading, "Thread", _RightAway)
    return e


def _song(n, **kw):
    return {"id": n, "title": n, "artist": "B", "art_url": f"https://x/{n}.jpg",
            "position_ms": 0, "duration_ms": 100000, "playing": True, **kw}


def test_next_song_is_ready_before_it_plays(monkeypatch):
    e, m = _music_core(monkeypatch), _FakeMusic()
    m.track, m.following = _song("1"), _song("2")
    e._music_tick(m)
    ready = e.sent[-1]["next"]
    assert ready["id"] == "2" and ready["art"].startswith("/music/art?v=")
    assert m.lyric_calls == 2  # this song's and the next one's
    asked = []
    monkeypatch.setattr(music, "cover_bytes", lambda url: asked.append(url) or (b"x", "image/jpeg"))
    e.music_art(ready["art"].split("=")[1])
    e.music_art(e.music["track"]["art"].split("=")[1])
    e.music_art("something-else")
    assert asked == ["https://x/2.jpg", "https://x/1.jpg", "https://x/1.jpg"]


def test_slow_lyrics_never_land_on_a_later_song(monkeypatch):
    e, m = _music_core(monkeypatch), _FakeMusic()
    e.music = {"track": _song("2"), "lyrics": None, "next": None}
    e._music_extras(m, _song("1"))
    assert e.sent == [] and e.music["lyrics"] is None


def test_a_skip_that_did_nothing_puts_the_page_right(monkeypatch):
    e = _music_core(monkeypatch)
    e.music["track"] = _song("1")
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    monkeypatch.setattr(music, "control", lambda *a: True)
    monkeypatch.setattr(music, "now_playing", lambda: _song("1"))
    e._music_control({"action": "next"})
    assert e.sent[-1]["type"] == "music" and e.sent[-1]["track"]["id"] == "1"


def test_looks_sooner_when_the_song_is_ending():
    e = core.Emporio.__new__(core.Emporio)
    e.music = {"track": None}
    assert e._music_wait() == core._MUSIC_POLL_WEB_S
    now = core.time.monotonic()
    e.music = {"track": _song("1", local=True, _at=now)}
    assert e._music_wait() == core._MUSIC_POLL_S
    e.music = {"track": _song("1", position_ms=99700, _at=now)}
    assert 0.3 < e._music_wait() < 0.5


def test_a_mac_asks_its_own_spotify_first(monkeypatch):
    monkeypatch.setattr(music, "IS_MAC", True)
    monkeypatch.setattr(music, "_mac", lambda: _song("here"))
    monkeypatch.setattr(music, "_web_api", lambda: pytest.fail("no need for the website"))
    found = music.now_playing()
    assert found["id"] == "here" and found["local"]
    # Paused here but playing on the phone: show the phone's song.
    monkeypatch.setattr(music, "_mac", lambda: _song("here", playing=False))
    monkeypatch.setattr(music, "_web_api", lambda: _song("phone"))
    assert music.now_playing()["id"] == "phone"
    for nothing in (None, False):
        monkeypatch.setattr(music, "_web_api", lambda: nothing)
        assert music.now_playing()["id"] == "here"


def test_up_next_reads_the_queue(monkeypatch):
    from emporio import spotify

    class R:
        status_code = 200

        def json(self):
            return {"queue": [{"uri": "u2", "name": "Two", "artists": [{"name": "B"}], "album": {}}]}

    monkeypatch.setattr(spotify, "configured", lambda: True)
    monkeypatch.setattr(spotify, "_call", lambda *a, **k: R())
    assert music.up_next()["title"] == "Two"
    R.status_code = 403
    assert music.up_next() is None


# ------------------------------------------------------------ the looks


def test_music_is_the_default_and_gold_and_crimson_are_gone(monkeypatch, tmp_path):
    from pathlib import Path

    from emporio import brain, focus, free_brain

    assert core.THEMES == focus.THEMES == ("music", "midnight", "silver", "space")
    ui = Path(core.__file__).parent / "ui"
    page = (ui / "index.html").read_text(encoding="utf-8") + (ui / "app.js").read_text(encoding="utf-8")
    for gone in ("gold", "crimson"):
        assert f'data-theme-opt="{gone}"' not in page and f'"{gone}"' not in page
        assert gone not in free_brain._EN_THEME and gone not in brain.system_prompt()
        assert quick.match(f"Emporio, {gone} mode") is None
    assert not (ui / "crimson.js").exists()

    class S:
        ui_state_file = tmp_path / "ui.json"

    monkeypatch.setattr(core, "settings", S)
    e = core.Emporio.__new__(core.Emporio)
    assert e._load_theme() == "music"
    for old in ('{"theme": "gold"}', '{"theme": "midnight"}', "[]", "oops"):
        S.ui_state_file.write_text(old)
        assert e._load_theme() == "music"  # everyone starts on it once
    S.ui_state_file.write_text('{"theme": "space", "version": 2}')
    assert e._load_theme() == "space"  # and then your choice stays
