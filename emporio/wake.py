"""Knows one word: "Emporio".

Whisper used to do this job, and it's the wrong tool for it: told to expect his name, it
"hears" it in songs, and it needs seconds of the whole processor for every try. This is a
small network trained only to tell "Emporio" (said in many voices, in English and Spanish
accents, over songs, chatter and noise) from everything else. It listens non-stop, checks
every 80 ms and uses a few percent of one core.

The first two models turn sound into speech features (Google's speech embedding, as
packaged by openWakeWord, Apache 2.0). wake_emporio.npz is the part trained for his name.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

MODELS = Path(__file__).resolve().parent / "models"
STEP = 1280  # 80 ms at 16 kHz: how often it checks
_CONTEXT = 480  # sound from the previous step the mel model needs
_MEL_WINDOW = 76
_MEL_STEP = 8


def _session(name: str):
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1  # tiny models: more threads only cost more
    opts.inter_op_num_threads = 1
    return ort.InferenceSession(str(MODELS / name), opts, providers=["CPUExecutionProvider"])


class WakeWord:
    """feed() it sound as it arrives; it answers how sure it is that the name was just said."""

    def __init__(self, weights: str = "wake_emporio.npz"):
        self._mel = _session("melspectrogram.onnx")
        self._emb = _session("embedding_model.onnx")
        with np.load(MODELS / weights) as w:
            self.frames = int(w["frames"])
            groups = sorted({k.split("_")[0] for k in w.files if "_" in k})
            self._groups = [{k.split("_", 1)[1]: w[k].astype(np.float32)
                             for k in w.files if k.startswith(g + "_")} for g in groups]
        self.reset()

    def reset(self) -> None:
        self._raw = np.zeros(_CONTEXT, dtype=np.float32)
        self._mels = np.zeros((_MEL_WINDOW, 32), dtype=np.float32)
        self._feats = np.zeros((self.frames, 96), dtype=np.float32)
        self._seen = 0
        self._last = 0.0

    def feed(self, samples: np.ndarray) -> float | None:
        """samples: 16 kHz mono, -1..1. The score (0..1) when a new check was made, else None."""
        self._raw = np.concatenate([self._raw, samples.astype(np.float32, copy=False) * 32767.0])
        score = None
        while len(self._raw) >= _CONTEXT + STEP:
            got = self._step(self._raw[: _CONTEXT + STEP])
            self._raw = self._raw[STEP:]
            score = got if score is None else max(score, got)
        return score

    def _step(self, chunk: np.ndarray) -> float:
        mel = self._mel.run(None, {self._mel.get_inputs()[0].name: chunk[None]})[0]
        mel = mel.reshape(-1, 32) / 10.0 + 2.0
        self._mels = np.concatenate([self._mels, mel])[-_MEL_WINDOW:]
        emb = self._emb.run(None, {self._emb.get_inputs()[0].name: self._mels[None, :, :, None]})[0]
        self._feats = np.concatenate([self._feats[1:], emb.reshape(1, 96)])
        self._seen += 1
        if self._seen < self.frames + _MEL_WINDOW // _MEL_STEP:
            return 0.0  # not enough sound yet
        now = self.score(self._feats)
        # Two checks in a row have to agree: a click or a drum hit never lasts that long.
        both, self._last = min(now, self._last), now
        return both

    def score(self, feats: np.ndarray) -> float:
        """How sure it is, from the last 1.3 s of features. Six small networks vote: two
        groups of three that learned from different mixes of voices and music."""
        votes = []
        for w in self._groups:
            x = (feats - w["mean"]) / w["std"]
            x = np.concatenate([x[:-2], x[1:-1], x[2:]], axis=1)  # each moment with its neighbours
            a = np.maximum(0, np.einsum("tf,mfh->mth", x, w["a"]) + w["ab"][:, None, :])
            a = a.reshape(a.shape[0], -1)
            b = np.maximum(0, np.einsum("mi,mih->mh", a, w["b"]) + w["bb"])
            votes.append(np.einsum("mh,mh->m", b, w["c"]) + w["cb"])
        z = float(np.concatenate(votes).mean())
        return float(1.0 / (1.0 + np.exp(-min(30.0, max(-30.0, z)))))



class SpeechDetector:
    """Is this a voice (Silero VAD, MIT)? Fed 32 ms at a time; returns the last answer."""

    SIZE = 512

    def __init__(self) -> None:
        self._net = _session("silero_vad.onnx")
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((2, 1, 64), dtype=np.float32)
        self._c = np.zeros((2, 1, 64), dtype=np.float32)
        self._raw = np.zeros(0, dtype=np.float32)
        self.prob = 0.0

    def feed(self, samples: np.ndarray) -> float:
        self._raw = np.concatenate([self._raw, samples.astype(np.float32, copy=False)])
        while len(self._raw) >= self.SIZE:
            out = self._net.run(None, {"x": self._raw[None, : self.SIZE], "h": self._h, "c": self._c})
            self._raw = self._raw[self.SIZE:]
            self.prob, self._h, self._c = float(out[0].reshape(-1)[0]), out[1], out[2]
        return self.prob
