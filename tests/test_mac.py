"""Mac control, with osascript and subprocess faked so it runs anywhere."""

from __future__ import annotations

import subprocess

import pytest

from emporio import mac_control as mc
from emporio import pc_control


class FakeMac:
    def __init__(self, apps, running=()):
        self.apps = list(apps)
        self.running = set(running)
        self.scripts: list[str] = []
        self.launched: list[list[str]] = []
        self.killed: list[list[str]] = []
        self.ignore_quit: set[str] = set()

    def osascript(self, script, timeout=15):
        self.scripts.append(script)
        if script.startswith("application ") and script.endswith(" is running"):
            name = script[len('application "'):-len('" is running')]
            return "true" if name in self.running else "false"
        if script.startswith("tell application ") and script.endswith(" to quit"):
            name = script[len('tell application "'):-len('" to quit')]
            if name not in self.ignore_quit:
                self.running.discard(name)
            return ""
        return ""

    def popen(self, args, **kw):
        self.launched.append(list(args))
        if args[0] == "open" and "-a" in args:
            self.running.add(args[args.index("-a") + 1])

    def run(self, args, **kw):
        self.killed.append(list(args))
        if args[0] == "pkill":
            self.running.discard(args[-1])
        return subprocess.CompletedProcess(args, 0, "", "")


@pytest.fixture
def mac(monkeypatch):
    fake = FakeMac(["Spotify", "Music", "Google Chrome", "Discord", "Pages", "Terminal", "Finder"])
    monkeypatch.setattr(mc, "installed_apps", lambda: fake.apps)
    monkeypatch.setattr(mc, "osascript", fake.osascript)
    monkeypatch.setattr(mc.subprocess, "Popen", fake.popen)
    monkeypatch.setattr(mc.subprocess, "run", fake.run)
    monkeypatch.setattr(mc.time, "sleep", lambda s: None)
    return fake


def test_open_app_uses_open_dash_a_and_aliases(mac):
    assert mc.open_app("chrome") == "Opened Google Chrome."
    assert mac.launched[-1] == ["open", "-a", "Google Chrome"]
    assert mc.open_app("discor") == "Opened Discord."


def test_open_unknown_app_says_so(mac):
    assert "couldn't find" in mc.open_app("photoshop")
    assert mac.launched == []


def test_close_app_quits_politely(mac):
    mac.running.add("Pages")
    assert mc.close_app("pages") == "Closed Pages."
    assert 'tell application "Pages" to quit' in mac.scripts
    assert mac.killed == []


def test_close_app_force_only_for_safe_apps(mac):
    mac.running |= {"Discord", "Pages"}
    mac.ignore_quit |= {"Discord", "Pages"}
    assert mc.close_app("discord") == "Closed Discord."
    assert mac.killed == [["pkill", "-x", "Discord"]]
    assert "save" in mc.close_app("pages")  # a document app is never force-quit
    assert len(mac.killed) == 1


def test_close_protected_and_not_running(mac):
    assert "won't quit" in mc.close_app("terminal")
    assert "isn't open" in mc.close_app("chrome")


def test_is_running_never_asks_about_unknown_apps(mac):
    assert mc.is_running("Photoshop") is False
    assert mac.scripts == []  # would pop a "Where is Photoshop?" dialog on a real Mac


def test_media_controls(mac):
    assert "Nothing is playing" in mc.media("play_pause")
    mac.running.add("Spotify")
    mc.media("next")
    assert mac.scripts[-1] == 'tell application "Spotify" to next track'
    mc.media("volume_up", 3)
    assert "v + 6" in mac.scripts[-1]
    mc.media("volume_down", 100)
    assert "v + -50" in mac.scripts[-1]
    mc.media("mute")
    assert "output muted" in mac.scripts[-1]


def test_spotify_nothing_found_opens_search(mac, monkeypatch):
    from emporio import spotify as sp

    monkeypatch.setattr(sp, "find", lambda q, k: None)
    out = mc.spotify("Bad Bunny", "artist")
    assert ["open", "-g", "-a", "Spotify"] in mac.launched
    assert mac.launched[-1] == ["open", "spotify:search:Bad%20Bunny"]
    assert "Opened Spotify search" in out


def test_spotify_plays_the_song_without_premium(mac, monkeypatch):
    """'Play Passion Fruit Drake' really starts the song: the Spotify app is told to play it."""
    from emporio import spotify as sp

    monkeypatch.setattr(sp, "configured", lambda: False)
    monkeypatch.setattr(sp, "find", lambda q, k: {"type": "track", "uri": "spotify:track:5mCPDVBb16L4XQwDdbRUpz",
                                                  "name": "Passionfruit", "by": "Drake"})
    mac.running.add("Spotify")
    out = mc.spotify("Passion Fruit Drake")
    assert mac.scripts[-1] == 'tell application "Spotify" to play track "spotify:track:5mCPDVBb16L4XQwDdbRUpz"'
    assert out == "Playing Passionfruit by Drake on Spotify."
    assert not any("spotify:search" in " ".join(a) for a in mac.launched)


def test_spotify_with_api_plays(mac, monkeypatch):
    from emporio import spotify as sp

    monkeypatch.setattr(sp, "configured", lambda: True)
    monkeypatch.setattr(sp, "find", lambda q, k: {"type": "track", "uri": "spotify:track:abc1234567",
                                                  "name": "Blinding Lights", "by": "The Weeknd"})
    monkeypatch.setattr(sp, "play_uri", lambda uri: 204)
    mac.running.add("Spotify")
    assert mc.spotify("Blinding Lights", "track") == "Playing Blinding Lights by The Weeknd on Spotify."
    assert not any("play track" in x for x in mac.scripts)


def test_spotify_without_premium_falls_back_to_the_app(mac, monkeypatch):
    from emporio import spotify as sp

    monkeypatch.setattr(sp, "configured", lambda: True)
    monkeypatch.setattr(sp, "find", lambda q, k: {"type": "track", "uri": "spotify:track:abc1234567",
                                                  "name": "Blinding Lights", "by": "The Weeknd"})
    monkeypatch.setattr(sp, "play_uri", lambda uri: 403)  # not Premium
    mac.running.add("Spotify")
    assert mc.spotify("Blinding Lights").startswith("Playing Blinding Lights")
    assert mac.scripts[-1] == 'tell application "Spotify" to play track "spotify:track:abc1234567"'


def test_spotify_no_query_presses_play(mac):
    assert mc.spotify() == "Opened Spotify and started the music."
    assert mac.scripts[-1] == 'tell application "Spotify" to play'


def test_spotify_not_installed(mac):
    mac.apps.remove("Spotify")
    assert "isn't installed" in mc.spotify("anything")
    assert mac.launched == []


def test_now_playing(mac, monkeypatch):
    assert mc.now_playing() == "Nothing is playing right now."
    mac.running.add("Music")
    real = mac.osascript
    monkeypatch.setattr(mc, "osascript", lambda s, timeout=15: real(s) if s.endswith("is running") else "Song by Artist")
    assert mc.now_playing() == "Song by Artist (Music)."


def test_quotes_in_names_are_escaped():
    assert mc._as_string('a "b" \\c') == '"a \\"b\\" \\\\c"'


def test_pc_control_routes_to_mac(mac, monkeypatch):
    monkeypatch.setattr(pc_control, "IS_MAC", True)
    assert pc_control.open_app("chrome") == "Opened Google Chrome."
    mac.running.add("Spotify")
    pc_control.media("previous")
    assert mac.scripts[-1] == 'tell application "Spotify" to previous track'


def test_installed_apps_scans_folders(tmp_path, monkeypatch):
    (tmp_path / "Safari.app").mkdir()
    (tmp_path / "Microsoft Office").mkdir()
    (tmp_path / "Microsoft Office" / "Microsoft Word.app").mkdir()
    (tmp_path / "notes.txt").write_text("x")
    monkeypatch.setattr(mc, "_APP_DIRS", [tmp_path, tmp_path / "missing"])
    monkeypatch.setattr(mc, "_cache", None)
    assert mc.installed_apps() == ["Microsoft Word", "Safari"]


def test_platform_wording(monkeypatch):
    from emporio import config

    assert config.SCRIPT_EXT in {"bat", "command"}
    assert config.DEVICE in {"Mac", "Windows PC", "computer"}


def test_mic_blocked_detection(monkeypatch):
    import numpy as np

    from emporio import ears as ears_mod

    calls = []
    e = ears_mod.Ears(on_heard=lambda *a: None, on_state=lambda s: None, on_mic_blocked=calls.append)
    zero = np.zeros(ears_mod.FRAME, dtype="float32")
    needed = int(ears_mod._BLOCKED_AFTER_S * ears_mod.SAMPLE_RATE / ears_mod.FRAME) + 1
    for _ in range(needed):
        e._watch_for_blocked_mic(zero)
    assert calls == [True]
    e._watch_for_blocked_mic(zero)
    assert calls == [True]  # told once only
    e._watch_for_blocked_mic(zero + 0.01)
    assert calls == [True, False]
