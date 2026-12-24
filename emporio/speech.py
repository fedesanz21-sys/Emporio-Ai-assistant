"""Turns what you said into text, on this computer.

Parakeet (NVIDIA, 25 languages, English and Spanish included) is far more accurate than
the tiny Whisper used before and just as quick, because it only works on the seconds you
actually spoke. It's a one-time 490 MB download. Until it's there, or on a computer too
slow for it, Whisper does the job.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import tarfile
import threading
import time
from pathlib import Path

import numpy as np

from .config import DATA_DIR, settings

log = logging.getLogger("emporio.speech")

RATE = 16000
_NAME = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{_NAME}.tar.bz2"
_SHA256 = "a2bc508667e1016024d4a335627c1f3d866a0b9e70a2279fed299b18e756e3d1"
_FILES = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
_TOO_SLOW_S = 1.8  # for 3 s of sound; slower than this and Whisper is used instead
_HAS_ENGLISH_MODEL = {"tiny", "base", "small", "medium"}


def parakeet_dir() -> Path:
    return DATA_DIR / "models" / _NAME


def parakeet_ready() -> bool:
    return all((parakeet_dir() / f).exists() for f in _FILES)


def download_parakeet(show: bool = False) -> bool:
    return parakeet_ready() or fetch_model(_URL, _SHA256, _FILES, parakeet_dir(), "speech", show)


def fetch_model(url: str, sha256: str, files: tuple[str, ...], target: Path, what: str,
                show: bool = False) -> bool:
    """Fetch a model once. A half download is never used."""
    import requests

    folder = target.parent
    part = folder / f"{what}.part"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        digest, done, shown = hashlib.sha256(), 0, -1
        with requests.get(url, stream=True, timeout=30) as resp, open(part, "wb") as out:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            for block in resp.iter_content(1 << 20):
                out.write(block)
                digest.update(block)
                done += len(block)
                pct = done * 100 // total if total else 0
                if show and pct // 10 != shown:
                    shown = pct // 10
                    print(f"    {pct}%", flush=True)
        if digest.hexdigest() != sha256:
            raise RuntimeError("the download was damaged")
        unpacked = folder / f"unpacking-{what}"
        shutil.rmtree(unpacked, ignore_errors=True)
        unpacked.mkdir()
        with tarfile.open(part, "r:bz2") as tar:
            for member in tar:
                name = Path(member.name).name
                if member.isfile() and name in files:
                    with tar.extractfile(member) as src, open(unpacked / name, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        shutil.rmtree(target, ignore_errors=True)
        unpacked.rename(target)
        log.info("The %s model is downloaded", what)
        return all((target / f).exists() for f in files)
    except Exception as exc:
        log.warning("Couldn't download the %s model: %s", what, exc)
        return False
    finally:
        part.unlink(missing_ok=True)


def _physical_cores() -> int:
    """Real cores, not hyper-threads: speech models run slower when given the doubled count."""
    import subprocess
    import sys

    if sys.platform == "darwin":
        try:
            out = subprocess.run(["sysctl", "-n", "hw.physicalcpu"], capture_output=True, text=True, timeout=3)
            n = int(out.stdout.strip())
            if n > 0:
                return n
        except Exception:
            pass
    return max(1, (os.cpu_count() or 4) // 2) if (os.cpu_count() or 0) > 4 else (os.cpu_count() or 4)


def _threads() -> int:
    """Leave one real core free, so listening for his name never waits its turn."""
    return max(1, min(4, _physical_cores() - 1))


def english_only() -> bool:
    """True when Whisper's transcript is always English (Gemini still hears Spanish in the recording)."""
    if settings.language in ("en", "es"):
        return settings.language == "en"
    return settings.whisper_language == "en"


class Parakeet:
    name = "parakeet"
    accurate = True  # good enough that the AI doesn't need the recording too

    def __init__(self) -> None:
        import sherpa_onnx

        d = parakeet_dir()
        self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(d / _FILES[0]), decoder=str(d / _FILES[1]), joiner=str(d / _FILES[2]),
            tokens=str(d / _FILES[3]), model_type="nemo_transducer", num_threads=_threads(),
        )

    def transcribe(self, audio: np.ndarray) -> tuple[str, str | None]:
        stream = self._rec.create_stream()
        stream.accept_waveform(RATE, audio)
        self._rec.decode_stream(stream)
        return stream.result.text.strip(), None  # the AI sees the language in the words


class Whisper:
    accurate = False

    def __init__(self) -> None:
        from faster_whisper import WhisperModel

        compute = "int8" if settings.whisper_device == "cpu" else "float16"
        name = settings.whisper_model
        names = [name]
        if english_only() and name in _HAS_ENGLISH_MODEL:
            names.insert(0, f"{name}.en")  # same speed, hears English better
        for n, candidate in enumerate(names):
            log.info("Loading Whisper '%s' on %s", candidate, settings.whisper_device)
            try:
                self.model = WhisperModel(candidate, device=settings.whisper_device,
                                          compute_type=compute, cpu_threads=_threads())
                self.name = candidate
                return
            except Exception:
                if n == len(names) - 1:
                    raise
                log.warning("Couldn't load Whisper '%s'; using '%s'", candidate, names[-1], exc_info=True)

    def _language(self) -> str | None:
        if self.name.endswith(".en"):
            return "en"  # the English-only model can't do anything else
        if settings.language in ("en", "es"):
            return settings.language
        return None if settings.whisper_language in ("", "auto") else settings.whisper_language

    def transcribe(self, audio: np.ndarray) -> tuple[str, str | None]:
        lang = self._language()
        segments, info = self.model.transcribe(
            audio, language=lang, beam_size=1, vad_filter=False, without_timestamps=True,
            condition_on_previous_text=False,
            # One try. By default Whisper retries unclear sound up to 5 more times, which
            # turned 3 seconds of song into 30 seconds of work.
            temperature=0.0,
            max_new_tokens=96,
        )
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
        if lang is None:
            return text, getattr(info, "language", None)
        return text, lang if settings.language in ("en", "es") else None


def _speed(engine) -> float:
    """Seconds to work on 3 s of sound. The first run also gets it warmed up."""
    noise = (np.random.default_rng(0).standard_normal(3 * RATE) * 0.01).astype(np.float32)
    engine.transcribe(noise)
    started = time.time()
    engine.transcribe(noise)
    return time.time() - started


def load():
    """The best engine this computer can run right now."""
    if settings.speech_model != "whisper" and parakeet_ready():
        try:
            engine = Parakeet()
            took = _speed(engine)
            log.info("Speech model ready: Parakeet, 3 s of sound in %.2fs", took)
            if took <= _TOO_SLOW_S or settings.speech_model == "parakeet":
                return engine
            log.warning("Parakeet is too slow on this computer; using Whisper")
        except Exception:
            log.exception("Parakeet didn't start; using Whisper")
    engine = Whisper()
    log.info("Speech model ready: Whisper %s, 3 s of sound in %.2fs", engine.name, _speed(engine))
    return engine


def upgrade_later(use) -> None:
    """Whisper is standing in: get Parakeet in the background, then call use(engine)."""
    if settings.speech_model == "whisper" or parakeet_ready():
        return

    def work() -> None:
        if download_parakeet():
            engine = load()
            if engine.accurate:
                use(engine)

    threading.Thread(target=work, name="speech-download", daemon=True).start()
