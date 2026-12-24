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

import numpy as np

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
        self.mic_power = self.left_power = 1e-9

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
        power = float(np.mean(mic**2))
        if float(np.mean(self._x**2)) < 1e-10 and float(np.abs(x[:, :, 1:]).max()) < 1e-3:
            return left  # nothing playing: nothing to learn
        self.mic_power = 0.99 * self.mic_power + 0.01 * power
        self.left_power = 0.99 * self.left_power + 0.01 * float(np.mean(left**2))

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

    @property
    def removed_db(self) -> float:
        """How much quieter it has been making the microphone lately."""
        return 10 * float(np.log10(max(self.mic_power, 1e-12) / max(self.left_power, 1e-12)))
