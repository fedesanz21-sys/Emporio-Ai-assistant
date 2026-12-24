"""Takes what this computer is playing out of what the microphone hears.

A song coming out of the Mac's own speakers is no mystery: the Mac knows exactly what it's
playing. So he learns how that sound travels from the speakers to the microphone, works out
what the microphone must be hearing of it, and subtracts it. What's left is the room: you.

The learning never stops (you move the Mac, change the volume, close a door), and it holds
back by itself while you're talking, so your voice isn't mistaken for a bad guess. This is a
partitioned-block frequency-domain Kalman filter, the usual tool for the job, for the left
and right speaker together.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

log = logging.getLogger("emporio.echo")

SAMPLE_RATE = 16000
HOP = 160  # 10 ms at a time
_FFT = 2 * HOP
_PARTS = 24  # how much echo it can model: 240 ms (the way to the mic, and the room)
_FORGET = 0.9995  # how much the room may change from one step to the next
_EPS = 1e-10


class EchoCanceller:
    def __init__(self, channels: int = 2, parts: int = _PARTS):
        self.channels, self.parts = channels, parts
        self.reset()

    def reset(self) -> None:
        bins = HOP + 1
        shape = (self.channels, self.parts, bins)
        self._x = np.zeros((self.channels, _FFT), np.float32)
        self._spec = np.zeros(shape, np.complex64)  # newest first
        self._w = np.zeros(shape, np.complex64)
        self._p = np.full(shape, 1.0, np.float32)  # how unsure it is of each part
        self._near = np.full(bins, 1e-4, np.float32)  # what isn't echo: you and the room
        self._turn = 0

    def process(self, mic: np.ndarray, played: np.ndarray) -> np.ndarray:
        """mic: (n,), played: (channels, n), n a multiple of HOP. Returns mic without played."""
        out = np.empty_like(mic, dtype=np.float32)
        for i in range(0, len(mic), HOP):
            out[i:i + HOP] = self._step(mic[i:i + HOP], played[:, i:i + HOP])
        return out

    def _step(self, mic: np.ndarray, played: np.ndarray) -> np.ndarray:
        self._x[:, :HOP] = self._x[:, HOP:]
        self._x[:, HOP:] = played
        self._spec[:, 1:] = self._spec[:, :-1].copy()
        self._spec[:, 0] = np.fft.rfft(self._x)
        x = self._spec
        echo = np.fft.irfft((self._w * x).sum((0, 1)), _FFT)[HOP:]
        left = (mic - echo).astype(np.float32)
        if float(np.mean(self._x**2)) < 1e-10 and float(np.abs(x[:, :, 1:]).max()) < 1e-3:
            return left  # nothing playing: nothing to learn

        err = np.fft.rfft(np.concatenate([np.zeros(HOP, np.float32), left])).astype(np.complex64)
        x2 = x.real**2 + x.imag**2
        self._near = 0.8 * self._near + 0.2 * (err.real**2 + err.imag**2)
        # Half of each block is zeros, hence the 0.5s.
        gain = self._p / (0.5 * (self._p * x2).sum((0, 1)) + self._near + _EPS)
        self._w += gain * x.conj() * err
        self._p = _FORGET**2 * np.maximum(1.0 - 0.5 * gain * x2, 0.0) * self._p
        self._p += (1 - _FORGET**2) * (self._w.real**2 + self._w.imag**2) + 1e-9
        # Keep every part a real 10 ms piece of echo; a few parts per step are enough.
        k = np.arange(self._turn, self.parts, 4)
        self._turn = (self._turn + 1) % 4
        t = np.fft.irfft(self._w[:, k], _FFT)
        t[..., HOP:] = 0
        self._w[:, k] = np.fft.rfft(t)
        return left


_REACH = 24  # neighbours used on each side when reading between samples
_STEPS = 64


def _reading_table(ratio: float) -> np.ndarray:
    """Windowed-sinc weights: read a recording at any moment, not only on its own samples.
    ratio: 16 kHz over the recording's rate; everything the microphone can't have is left out."""
    cut = min(1.0, ratio) * 0.94
    at = np.arange(-_REACH + 1, _REACH + 1)[None] - np.arange(_STEPS + 1)[:, None] / _STEPS
    table = cut * np.sinc(cut * at) * (0.5 + 0.5 * np.cos(np.pi * at / (_REACH + 1)))
    return (table / table.sum(1, keepdims=True)).astype(np.float32)


class _Clock:
    """Turns jumpy time stamps into a steady clock: which moment is sample number n?"""

    def __init__(self) -> None:
        self.at: float | None = None  # when the next block starts
        self.rate = 1.0
        self._blocks = 0

    def block(self, when: float, seconds: float) -> tuple[float, bool]:
        """Returns (start of this block, True if the sound skipped)."""
        skipped = self.at is None or abs(when - self.at) > 0.03
        if skipped:
            self.at, self.rate, self._blocks = when, 1.0, 0
        else:
            # Quick to settle, then hard to shake: a wobble of a tenth of a millisecond is
            # enough to spoil the subtraction.
            self._blocks += 1
            off = when - self.at
            pull = max(0.003, 1.0 / (self._blocks + 1))
            self.at += pull * off
            if self._blocks > 100:
                self.rate = min(1.001, max(0.999, self.rate + pull**2 / 4 * off / seconds))
        start = self.at
        self.at += seconds * self.rate
        return start, skipped


class Played:
    """The last few seconds of what the computer played, readable by time."""

    KEEP_S = 6.0

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._fresh = threading.Condition(self._lock)
        self._start_over(48000.0)

    def _start_over(self, rate: float) -> None:
        self.rate = rate
        self._table = _reading_table(SAMPLE_RATE / rate)
        self._size = int(rate * self.KEEP_S)
        self._ring = np.zeros((2, self._size), np.float32)
        self._count = 0  # samples put in so far
        self._clock = _Clock()
        self._end = 0.0  # the moment sample number _count is for
        self.arrived = 0.0

    def put(self, when: float, rate: float, samples: np.ndarray) -> None:
        """samples: (2, n), the first of them for the moment `when`."""
        if not samples.size or rate <= 0:
            return
        with self._lock:
            if rate != self.rate:
                self._start_over(rate)
            n = samples.shape[1]
            start, skipped = self._clock.block(when, n / rate)
            if skipped:
                self._ring[:] = 0
            at = (self._count + np.arange(n)) % self._size
            self._ring[:, at] = samples
            self._count += n
            self._end = start + n / rate
            self.arrived = time.monotonic()
            self._fresh.notify_all()

    def loudest(self) -> float:
        with self._lock:
            return float(np.abs(self._ring).max())

    @property
    def coming_in(self) -> bool:
        return time.monotonic() - self.arrived < 0.3

    def read(self, when: float, n: int, wait: float = 0.0) -> np.ndarray:
        """n samples at 16 kHz from the moment `when`. What isn't known is silence."""
        out = np.zeros((2, n), np.float32)
        until = time.monotonic() + wait
        with self._lock:
            needed = when + n / SAMPLE_RATE + (_REACH + 1) / self.rate
            while self._end < needed and self.coming_in:
                left = until - time.monotonic()
                if left <= 0 or not self._fresh.wait(left):
                    break
            place = self._count + (when - self._end + np.arange(n) / SAMPLE_RATE) * self.rate
            whole = np.floor(place).astype(np.int64)
            ok = (whole >= max(0, self._count - self._size) + _REACH) & (whole < self._count - _REACH)
            if ok.any():
                weights = self._table[np.rint((place[ok] - whole[ok]) * _STEPS).astype(np.int64)]
                around = (whole[ok][:, None] + np.arange(-_REACH + 1, _REACH + 1)) % self._size
                out[:, ok] = np.einsum("cnk,nk->cn", self._ring[:, around], weights)
        return out


_SILENT = 1e-4  # quieter than this, the computer isn't really playing anything
_GOOD_DB = 8.0  # the song must have become at least this much quieter to call it gone
_LEAD_S = 0.03  # where in the canceller's window the sound's arrival should be
_LOOK_S = 3.0  # how much sound it takes to find out how late the microphone hears it
_FARTHEST_S = 0.6
_EARLIEST_S = 0.1  # the two clocks may disagree a little, so "late" can come out below zero


class SongRemover:
    """The whole thing: clean(sound from the microphone, when) -> the same without the song."""

    def __init__(self) -> None:
        self.played = Played()
        self._canceller = EchoCanceller()
        self._mic_clock = _Clock()
        self._delay = 0.0  # how much later the microphone hears it than the computer plays it
        self._found_delay = False
        self._heard = np.zeros(int(_LOOK_S * SAMPLE_RATE), np.float32)
        self._heard_until = 0.0
        self._look_in = 0
        self._playing = 0  # samples in a row with something playing
        self._quiet_for = 10**9
        self._sums = [0.0, 0.0, 0]
        self._db: deque[float] = deque(maxlen=20)  # per half second of playing
        self._process: subprocess.Popen | None = None
        self._stop = threading.Event()

    # ------------------------------------------------------ the Mac's sound

    def start(self) -> bool:
        """Start getting the Mac's own sound. False where that isn't possible."""
        from . import mac_sound

        if not mac_sound.supported():
            return False
        threading.Thread(target=self._keep_reading, name="mac-sound", daemon=True).start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._process is not None:
            self._process.terminate()

    def _keep_reading(self) -> None:
        for wait in (5, 30, 120, 600):
            started = time.monotonic()
            why = ""
            try:
                why = self._read_process()
            except Exception as exc:
                why = f"{type(exc).__name__}: {exc}"
            if self._stop.is_set():
                return
            log.warning("Lost the Mac's own sound after %.0f s, so songs are harder to ignore. %s",
                        time.monotonic() - started, why)
            if self._stop.wait(wait):
                return

    def _read_process(self) -> str:
        from .mac_sound import HEADER, MARK

        self._process = p = subprocess.Popen(
            [sys.executable, "-m", "emporio.mac_sound"], cwd=str(Path(__file__).resolve().parent.parent),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        log.info("Listening to what the Mac plays, to leave it out")
        while True:
            head = p.stdout.read(HEADER.size)
            if len(head) < HEADER.size:
                break
            mark, when, rate, channels, frames = HEADER.unpack(head)
            if mark != MARK or not 1 <= channels <= 64 or frames > 100_000:
                p.terminate()
                return "unreadable sound"
            raw = np.frombuffer(p.stdout.read(4 * channels * frames), np.float32)
            if raw.size < channels * frames:
                break
            samples = raw.reshape(frames, channels).T
            self.played.put(when, rate, samples[[0, 1 if channels > 1 else 0]])
        return p.stderr.read().decode(errors="replace").strip()[-300:]

    # ----------------------------------------------------------- cleaning

    def clean(self, frame: np.ndarray, when: float, wait: float = 0.0) -> np.ndarray:
        """frame: 16 kHz sound the microphone picked up starting at `when`. wait: how long it
        may take for the computer's own sound to arrive."""
        if not self.played.coming_in:
            self._playing = 0
            return frame
        start, skipped = self._mic_clock.block(when, len(frame) / SAMPLE_RATE)
        song = self.played.read(start - self._delay + _LEAD_S, len(frame), wait)
        if float(np.abs(song).max()) < _SILENT:
            self._quiet_for += len(frame)
            if self._quiet_for > SAMPLE_RATE:  # the last of the echo has died away
                self._playing = 0
                return frame
        else:
            self._quiet_for = 0
            self._playing += len(frame)
        self._find_delay(frame, start, skipped)
        out = self._canceller.process(frame, song)
        self._keep_score(frame, out)
        return out

    def _keep_score(self, before: np.ndarray, after: np.ndarray) -> None:
        s = self._sums
        s[0] += float(np.sum(before**2))
        s[1] += float(np.sum(after**2))
        s[2] += len(before)
        if s[2] >= SAMPLE_RATE // 2:
            self._db.append(10 * float(np.log10((s[0] + 1e-9) / (s[1] + 1e-9))))
            self._sums = [0.0, 0.0, 0]

    @property
    def playing(self) -> bool:
        return self._playing > 0

    @property
    def song_gone(self) -> bool:
        """The computer is playing something and he's managing not to hear it."""
        # You talking makes it look worse for a moment, so it's the good moments that count.
        return self.playing and len(self._db) >= 4 and float(np.percentile(self._db, 70)) >= _GOOD_DB

    def _find_delay(self, frame: np.ndarray, start: float, skipped: bool) -> None:
        """Now and then: how much later than the computer plays it does the microphone hear it?
        About 50 ms with the Mac's speakers, a lot more with a wireless one."""
        n = len(frame)
        if skipped:
            self._look_in = len(self._heard)
        self._heard = np.concatenate([self._heard[n:], frame])
        self._look_in -= n
        if self._look_in > 0 or self._playing < len(self._heard):
            return
        self._look_in = SAMPLE_RATE * (5 if not self._found_delay else 20)
        if self.song_gone:
            return
        far = int(_FARTHEST_S * SAMPLE_RATE)
        size = len(self._heard)
        begin = start + (n - size) / SAMPLE_RATE  # the moment self._heard starts
        song = self.played.read(begin - _FARTHEST_S, size + far).sum(0)
        delay = delay_between(self._heard, song, far)
        if delay is None:
            return
        self._found_delay = True
        if abs(delay - self._delay) > 0.02:
            log.info("The microphone hears the computer %.0f ms late", delay * 1000)
            self._delay = delay
            self._canceller.reset()
            self._db.clear()


def delay_between(mic: np.ndarray, song: np.ndarray, far: int) -> float | None:
    """song starts `far` samples before mic. How late (s) does mic hear it? None if it doesn't."""
    size = 1 << int(np.ceil(np.log2(len(song) + len(mic))))
    both = np.fft.rfft(mic, size) * np.fft.rfft(song, size).conj()
    both[: size * 150 // SAMPLE_RATE] = 0  # rumble says little about timing
    match = np.fft.irfft(both / (np.abs(both) + 1e-9), size)
    # mic[i] = song[i + far - late], so the match is at late - far.
    early = int(_EARLIEST_S * SAMPLE_RATE)
    match = np.abs(np.concatenate([match[-far - early:], match[: SAMPLE_RATE // 20]]))
    best = int(np.argmax(match))
    if match[best] < 8 * float(np.sqrt(np.mean(match**2))):
        return None
    return (best - early) / SAMPLE_RATE


def try_mac_sound() -> tuple[bool, str, str]:
    """For --check: plays a short sound and looks whether it comes back as numbers."""
    from . import mac_sound

    what = "Hearing you over the Mac's own music"
    if not mac_sound.supported():
        return False, what, "needs macOS 14.2 or newer"
    remover = SongRemover()
    remover.start()
    try:
        # The first time, macOS asks for permission and everything waits for the answer.
        until = time.monotonic() + 30
        while not remover.played.coming_in and time.monotonic() < until:
            time.sleep(0.1)
        if remover.played.coming_in:
            subprocess.run(["afplay", "/System/Library/Sounds/Pop.aiff"], timeout=10, check=False)
            if remover.played.loudest() > _SILENT:
                return True, what, ""
    finally:
        remover.stop()
    return False, what, ("allow Terminal in System Settings > Privacy & Security > "
                         "Screen & System Audio Recording > System Audio Recording Only")
