"""Music theme controls: play/pause, skip, back, and jumping to a point in the song."""

from __future__ import annotations

import pytest

from emporio import mac_control, music, spotify


class _Resp:
    def __init__(self, code, data=None):
        self.status_code = code
        self._data = data or {}

    def json(self):
        return self._data


@pytest.fixture
def mac(monkeypatch):
    sent = []
    monkeypatch.setattr(music, "IS_MAC", True)
    monkeypatch.setattr(mac_control, "is_running", lambda app: app == "Spotify")
    monkeypatch.setattr(mac_control, "osascript", lambda script, timeout=10: sent.append(script) or "")
    monkeypatch.setattr(spotify, "configured", lambda: False)
    return sent


@pytest.mark.parametrize("action,command", [
    ("play_pause", "playpause"), ("next", "next track"), ("previous", "previous track"),
])
def test_mac_buttons(mac, action, command):
    assert music.control(action)
    assert mac == [f'tell application "Spotify" to {command}']


def test_mac_seek_is_in_seconds(mac):
    assert music.control("seek", position_ms=83500)
    assert mac == ['tell application "Spotify" to set player position to 83.50']


def test_bad_requests_do_nothing(mac):
    assert not music.control("delete_everything")
    assert not music.control("seek")  # no position
    assert mac == []


@pytest.fixture
def web(monkeypatch):
    calls = []
    monkeypatch.setattr(music, "IS_MAC", False)
    monkeypatch.setattr(spotify, "configured", lambda: True)

    def call(method, path, **kw):
        calls.append((method, path, kw.get("params")))
        return _Resp(200, {"is_playing": True}) if method == "GET" else _Resp(204)

    monkeypatch.setattr(spotify, "_call", call)
    return calls


def test_web_api_seek_and_skip(web):
    assert music.control("seek", position_ms=1000)
    assert music.control("next")
    assert music.control("previous")
    assert web == [("PUT", "/me/player/seek", {"position_ms": 1000}),
                   ("POST", "/me/player/next", None), ("POST", "/me/player/previous", None)]


def test_web_api_play_pause_uses_what_the_page_wants(web):
    assert music.control("play_pause", playing=False)
    assert music.control("play_pause", playing=True)
    assert web == [("PUT", "/me/player/pause", None), ("PUT", "/me/player/play", None)]


def test_web_api_play_pause_asks_spotify_when_unsure(web):
    assert music.control("play_pause")  # Spotify says it's playing, so pause
    assert web == [("GET", "/me/player", None), ("PUT", "/me/player/pause", None)]


def test_nothing_to_control(monkeypatch):
    monkeypatch.setattr(music, "IS_MAC", True)
    monkeypatch.setattr(mac_control, "is_running", lambda app: False)
    monkeypatch.setattr(spotify, "configured", lambda: False)
    from emporio import pc_control
    monkeypatch.setattr(pc_control, "IS_WINDOWS", False)
    assert not music.control("next")


def test_ui_has_the_controls():
    from pathlib import Path

    js = (Path(music.__file__).parent / "ui" / "music.js").read_text(encoding="utf-8")
    for bit in ('data-m="previous"', 'data-m="play_pause"', 'data-m="next"', '"music_control"', '"seek"'):
        assert bit in js
