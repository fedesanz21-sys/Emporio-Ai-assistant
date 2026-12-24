"""The Mac's own music is taken out of what he hears, and your voice isn't."""

from __future__ import annotations

import io
import logging

import numpy as np
import pytest

from emporio import echo, mac_sound

SR = echo.SAMPLE_RATE


def noise(seconds, seed, level=0.1):
    """Something with a voice's or a song's ups and downs."""
    r = np.random.default_rng(seed)
    n = int(seconds * SR)
    x = r.standard_normal(n) * (0.3 + np.abs(np.sin(np.arange(n) / SR * 5 + seed)))
    return (x / np.sqrt(np.mean(x**2)) * level).astype(np.float32)


def through_the_room(song, late=0.045, level=0.1, seed=3):
    """What the microphone gets of it: later, and with the room's own ring to it."""
    r = np.random.default_rng(seed)
    out = 0
    for side in song:
        ring = r.standard_normal(1600) * np.exp(-np.arange(1600) / 250) * 0.2
        ring[0] = 1
        out = out + np.convolve(side, np.concatenate([np.zeros(int(late * SR)), ring]))[: len(side)]
    return (out / np.sqrt(np.mean(out**2)) * level).astype(np.float32)


def db(x):
    return 10 * np.log10(np.mean(x**2) + 1e-12)


class Mac:
    """Plays a song (at 48 kHz, in its own blocks) next to a microphone."""

    def __init__(self, monkeypatch):
        self.now = 1000.0
        monkeypatch.setattr(echo.time, "monotonic", lambda: self.now)
        self.remover = echo.SongRemover()

    def listen(self, mic, song):
        hi = np.stack([np.interp(np.arange(song.shape[1] * 3) / 3, np.arange(song.shape[1]), s) for s in song])
        start, sent, out = self.now, 0, []
        for i in range(0, len(mic) - 479, 480):
            self.now = start + i / SR + 0.2
            while sent < hi.shape[1] and sent / 48000 < (i + 480) / SR + 0.15:
                self.remover.played.put(start + sent / 48000, 48000.0, hi[:, sent:sent + 512].astype(np.float32))
                sent += 512
            out.append(self.remover.clean(mic[i:i + 480], start + i / SR))
        return np.concatenate(out)


def test_song_goes_and_voice_stays():
    song = np.stack([noise(12, 1), noise(12, 2)])
    voice = np.zeros(12 * SR, np.float32)
    voice[9 * SR:10 * SR] = noise(1, 7, 0.05)  # half as loud as the song
    out = echo.EchoCanceller().process(through_the_room(song) + voice, song)
    assert db(out[7 * SR:9 * SR]) < db(np.full(9, 0.1)) - 18
    left = out[9 * SR:10 * SR] - voice[9 * SR:10 * SR]
    assert db(left) < db(voice[9 * SR:10 * SR]) - 8


@pytest.mark.parametrize("late", [0.045, 0.3])
def test_finds_out_by_itself_how_late_the_sound_comes(monkeypatch, late):
    mac = Mac(monkeypatch)
    # Only what a microphone at 16 kHz and a straight-line resampling both keep.
    song = np.stack([np.convolve(noise(14, s), np.ones(6) / 6, "same") for s in (1, 2)]).astype(np.float32)
    mic = through_the_room(song, late)
    out = mac.listen(mic, song)
    assert mac.remover.song_gone
    assert db(out[12 * SR:13 * SR]) < db(mic[12 * SR:13 * SR]) - 10
    if late > 0.2:
        assert mac.remover._delay == pytest.approx(late, abs=0.005)


def test_quiet_mac_leaves_the_microphone_alone(monkeypatch):
    mac = Mac(monkeypatch)
    voice = noise(3, 5)
    assert np.array_equal(mac.listen(voice, np.zeros((2, len(voice)), np.float32))[SR * 2:], voice[SR * 2:])
    assert not mac.remover.playing and not mac.remover.song_gone


def test_no_sound_from_the_mac_at_all():
    voice = noise(0.03, 5)
    assert echo.SongRemover().clean(voice, 5.0) is voice


def test_a_song_from_somewhere_else_is_not_called_gone(monkeypatch):
    mac = Mac(monkeypatch)
    song = np.stack([noise(8, 1), noise(8, 2)])
    mac.listen(noise(8, 9), song)  # the microphone hears another song (a TV, a phone)
    assert mac.remover.playing and not mac.remover.song_gone


def test_reads_the_little_process(monkeypatch):
    left_right = np.arange(20, dtype=np.float32).reshape(10, 2)
    data = mac_sound.HEADER.pack(mac_sound.MARK, 5.0, 44100.0, 2, 10) + left_right.tobytes()

    class Process:
        stdout, stderr = io.BytesIO(data), io.BytesIO(b"The sound tap failed (-1)\n")

    monkeypatch.setattr(echo.subprocess, "Popen", lambda *a, **k: Process())
    remover = echo.SongRemover()
    assert remover._read_process() == "The sound tap failed (-1)"
    assert remover.played.rate == 44100.0
    assert remover.played._ring[:, :10].tolist() == left_right.T.tolist()


def test_needs_a_recent_mac(monkeypatch):
    monkeypatch.setattr(mac_sound.sys, "platform", "darwin")
    for version, ok in (("13.6", False), ("14.1.2", False), ("14.2", True), ("15.6.1", True), ("26.0", True)):
        monkeypatch.setattr(mac_sound.platform, "mac_ver", lambda v=version: (v, ("", "", ""), ""))
        assert mac_sound.supported() is ok
    monkeypatch.setattr(mac_sound.sys, "platform", "win32")
    assert not mac_sound.supported() and echo.SongRemover().start() is False


def test_gives_up_quietly_when_the_mac_says_no(monkeypatch, caplog):
    remover = echo.SongRemover()
    monkeypatch.setattr(remover, "_read_process", lambda: "no permission")
    monkeypatch.setattr(remover._stop, "wait", lambda seconds: False)
    with caplog.at_level(logging.WARNING, "emporio.echo"):
        remover._keep_reading()
    assert "no permission" in caplog.text
