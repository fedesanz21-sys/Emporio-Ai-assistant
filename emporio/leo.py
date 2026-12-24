"""Leo: Emporio's own voice. Upbeat, free, and made on this computer, so he needs no
account and works offline. English and Spanish.

The voice model (Supertonic 3, 129 MB) is downloaded once. Until it's there, the
Mac's voice (or the online one on Windows) speaks for him.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

from .config import DATA_DIR, settings
from .say_as import spoken

log = logging.getLogger("emporio.leo")

_NAME = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{_NAME}.tar.bz2"
_SHA256 = "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"
_FILES = ("duration_predictor.int8.onnx", "text_encoder.int8.onnx", "vector_estimator.int8.onnx",
          "vocoder.int8.onnx", "tts.json", "unicode_indexer.bin", "voice.bin")
_SPEAKER = 5  # "M1" in the model
_SPEED = 1.05
_STEPS = 8
_FIRST_STEPS = 5  # his first words: a third quicker, and just as clear
_LOUDNESS = 0.14  # the model speaks softly; bring it up to a normal voice

_lock = threading.Lock()  # one line at a time
_tts = None
_broken = False


def model_dir() -> Path:
    return DATA_DIR / "models" / _NAME


def ready() -> bool:
    return not _broken and all((model_dir() / f).exists() for f in _FILES)


def wanted() -> bool:
    return settings.voice_engine in ("auto", "leo", "")


def on() -> bool:
    """True when Leo is the voice you hear."""
    return wanted() and ready()


def download(show: bool = False) -> bool:
    from .speech import fetch_model

    return ready() or fetch_model(_URL, _SHA256, _FILES, model_dir(), "voice", show)


def get_ready(then: Callable[[], None] | None = None) -> None:
    """Download him if needed and load him, in the background, so his first line is quick."""
    if not wanted():
        return

    def work() -> None:
        if not download():
            return
        try:
            make("Hm.", False)
        except Exception:
            return
        if then:
            then()

    threading.Thread(target=work, name="leo", daemon=True).start()


def _load():
    global _tts, _broken
    if _tts is None:
        import sherpa_onnx as so

        from .speech import _threads

        began, d = time.time(), model_dir()
        config = so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(
            supertonic=so.OfflineTtsSupertonicModelConfig(
                duration_predictor=str(d / _FILES[0]), text_encoder=str(d / _FILES[1]),
                vector_estimator=str(d / _FILES[2]), vocoder=str(d / _FILES[3]),
                tts_json=str(d / _FILES[4]), unicode_indexer=str(d / _FILES[5]),
                voice_style=str(d / _FILES[6])),
            num_threads=min(2, _threads())))
        try:
            _tts = so.OfflineTts(config)
        except Exception:
            _broken = True  # the other voices speak instead
            raise
        log.info("Leo loaded in %.1fs", time.time() - began)
    return _tts


def make(text: str, spanish: bool, first: bool = False) -> tuple[np.ndarray, int]:
    """The sound of one sentence and its sample rate."""
    import sherpa_onnx as so

    words = spoken(text, spanish)
    if words and words[-1].isalnum():
        words += "."  # an open end can trail off
    how = so.GenerationConfig()
    how.sid, how.speed = _SPEAKER, _SPEED
    how.num_steps = _FIRST_STEPS if first else _STEPS
    how.extra["lang"] = "es" if spanish else "en"
    with _lock:
        audio = _load().generate(words, how)
    samples = np.array(audio.samples, dtype=np.float32)
    if not samples.size:
        raise RuntimeError("Leo made no sound")
    return _tidy(samples, audio.sample_rate), audio.sample_rate


def _tidy(samples: np.ndarray, rate: int) -> np.ndarray:
    """Cut the third of a second of silence he starts with, and even out the loudness."""
    loud = np.flatnonzero(np.abs(samples) > 0.01)
    if loud.size:
        samples = samples[max(0, loud[0] - int(0.03 * rate)):loud[-1] + int(0.18 * rate)]
    level = float(np.sqrt(np.mean(samples ** 2)))
    peak = float(np.max(np.abs(samples)))
    if level > 1e-4:
        samples = samples * min(_LOUDNESS / level, 0.95 / peak, 6.0)
    return samples
