"""Concentrate mode: theme switch + the focus playlist ("Lock In")."""

from __future__ import annotations

import json

import pytest

from emporio import bus, focus, quick
from emporio import spotify as sp
from emporio.config import settings

from test_mac import mac  # noqa: F401  (the fake Mac fixture)


@pytest.fixture
def env(monkeypatch, tmp_path, mac):  # noqa: F811
    monkeypatch.setattr(focus, "IS_MAC", True)
    monkeypatch.setattr(focus, "_saved_file", lambda: tmp_path / "focus_playlist.json")
    monkeypatch.setattr(settings, "focus_playlist", "Lock In")
    monkeypatch.setattr(settings, "focus_playlist_link", "")
    monkeypatch.setattr(settings, "focus_theme", "midnight")
    events = []
    monkeypatch.setattr(bus, "emit", events.append)
    mac.events = events
    return mac


class Resp:
    def __init__(self, status, data=None):
        self.status_code = status
        self._data = data or {}

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def test_phrases_match_and_others_dont():
    for t in ["Emporio, concentrate mode", "Emporio concentration mode", "Emporio, lock-in mode",
              "Emporio let's lock in", "Emporio modo concentración", "Emporio activa el modo concentracion",
              "hey Emporio, focus mode", "hei imporio, lock in time", "Emporio it's lock in time",
              "Emporio time to lock in", "Emporio, hora de concentrarse"]:
        q = quick.match(t)
        assert q and q.tool == "concentrate_mode", t
        assert q.background
    for t in ["Emporio what is concentrate mode", "Emporio I need to concentrate", "Emporio midnight mode"]:
        q = quick.match(t)
        assert not q or q.tool != "concentrate_mode", t
    assert quick.match("Emporio concentrate mode").reply(True) == "Modo concentración. A trabajar."


def test_playlist_name_matching(monkeypatch):
    assert sp.squash("LOCK-IN 🔒") == "lockin"
    pages = [
        {"items": [{"name": "Gym", "uri": "spotify:playlist:a"}, None,
                   {"name": "Lock In Extended", "uri": "spotify:playlist:b"}], "next": "x"},
        {"items": [{"name": "lock in", "uri": "spotify:playlist:c"}], "next": None},
    ]
    calls = []

    def fake(method, path, **kw):
        calls.append(kw["params"]["offset"])
        return Resp(200, pages[len(calls) - 1])

    monkeypatch.setattr(sp, "_call", fake)
    assert sp.find_my_playlist("Lock In")["uri"] == "spotify:playlist:c"  # exact beats partial
    assert calls == [0, 50]
    monkeypatch.setattr(sp, "_call", lambda *a, **k: Resp(200, {"items": [pages[0]["items"][2]]}))
    assert sp.find_my_playlist("lock in")["uri"] == "spotify:playlist:b"  # partial as a fallback
    monkeypatch.setattr(sp, "_call", lambda *a, **k: Resp(200, {"items": pages[0]["items"][:1]}))
    assert sp.find_my_playlist("lock in") is None
    monkeypatch.setattr(sp, "_call", lambda *a, **k: Resp(403))
    with pytest.raises(sp.SpotifyUnavailable, match="connect_spotify"):
        sp.find_my_playlist("lock in")


def test_link_formats():
    assert sp.playlist_uri("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=abc") == \
        "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"
    assert sp.playlist_uri("spotify:playlist:37i9dQZF1DXcBWIGoYBM5M") == "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"
    assert sp.playlist_uri("https://open.spotify.com/track/123") is None


def test_start_switches_theme_and_plays_found_playlist(env, monkeypatch):
    monkeypatch.setattr(sp, "configured", lambda: True)
    monkeypatch.setattr(sp, "find_my_playlist", lambda n: {"uri": "spotify:playlist:LOCKIN123456", "name": "Lock In"})
    out = focus.start()
    assert env.events[0] == {"type": "theme", "theme": "midnight"}
    assert out == "Playing your playlist Lock In."
    assert ["open", "-a", "Spotify"] in env.launched
    assert env.scripts[-1] == 'tell application "Spotify" to play track "spotify:playlist:LOCKIN123456"'
    assert not focus.failed(out)
    # remembered, so next time no lookup is needed
    monkeypatch.setattr(sp, "find_my_playlist", lambda n: pytest.fail("looked up again"))
    assert focus.start() == "Playing your playlist Lock In."


def test_share_link_works_without_spotify_connection(env, monkeypatch):
    monkeypatch.setattr(sp, "configured", lambda: False)
    monkeypatch.setattr(settings, "focus_playlist_link", "https://open.spotify.com/playlist/ABCDEFGHIJ12?si=x")
    assert focus.start() == "Playing your playlist Lock In."
    assert env.scripts[-1].endswith('play track "spotify:playlist:ABCDEFGHIJ12"')


def test_not_connected_opens_search_and_explains(env, monkeypatch):
    monkeypatch.setattr(sp, "configured", lambda: False)
    out = focus.start()
    assert env.events == [{"type": "theme", "theme": "midnight"}]  # the theme still changes
    assert env.launched[-1] == ["open", "spotify:search:Lock%20In"]
    assert "connect_spotify." in out and "FOCUS_PLAYLIST_LINK" in out
    assert focus.failed(out)


def test_playlist_missing_says_so(env, monkeypatch):
    monkeypatch.setattr(sp, "configured", lambda: True)
    monkeypatch.setattr(sp, "find_my_playlist", lambda n: None)
    out = focus.start()
    assert "couldn't find a playlist called 'Lock In'" in out
    assert not (env.launched and "play track" in " ".join(env.scripts))


def test_spotify_not_installed(env):
    env.apps.remove("Spotify")
    assert "isn't installed" in focus.start()
    assert env.events == [{"type": "theme", "theme": "midnight"}]


def test_saved_playlist_ignored_when_name_changes(env, monkeypatch, tmp_path):
    (tmp_path / "focus_playlist.json").write_text(json.dumps({"name": "gym", "uri": "spotify:playlist:OLD"}))
    assert focus._saved_uri() is None
    monkeypatch.setattr(settings, "focus_theme", "nonsense")
    assert focus.theme() == "midnight"


def test_ai_tool_is_wired():
    from emporio import brain, free_brain

    assert any(t["name"] == "concentrate_mode" for t in brain.TOOLS)
    assert "concentrate_mode" in free_brain.ACTION_TOOLS
    assert free_brain.confirmation("concentrate_mode", {}, "Playing your playlist Lock In.", True) == \
        "Modo concentración. A trabajar."
