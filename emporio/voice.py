"""Emporio's voice: Leo (free, made on this computer, see leo.py). Until Leo is downloaded,
or if you choose another: ElevenLabs with a key, the Mac's own voice, or Microsoft's."""

from __future__ import annotations

import asyncio
import logging
import queue
import re
import threading
import time
from typing import Callable

import numpy as np
import requests

from . import leo
from .config import DATA_DIR, IS_MAC, settings

log = logging.getLogger("emporio.voice")

PLAY_RATE = 24000
ENVELOPE_HZ = 30  # loudness samples per second sent to the orb


def _clean_for_speech(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_#`>]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


_ELEVEN = "https://api.elevenlabs.io/v1"
_eleven_session: requests.Session | None = None
_eleven_off_until = 0.0  # out of credits or a bad key: use the free voice for a while
_eleven_used_at = 0.0


def _session() -> requests.Session:
    """One kept-open connection: saves the connection setup on every sentence."""
    global _eleven_session
    if _eleven_session is None:
        _eleven_session = requests.Session()
        _eleven_session.headers["xi-api-key"] = settings.elevenlabs_api_key
    return _eleven_session


def eleven_on() -> bool:
    return bool(settings.elevenlabs_api_key and settings.elevenlabs_voice_id) \
        and time.time() >= _eleven_off_until


def _elevenlabs(text: str) -> bytes:
    """A WAV file of text in the ElevenLabs voice. Raw audio comes back (nothing to
    unpack), from the fastest model, so the first words are ready in a few tenths of a second."""
    global _eleven_off_until, _eleven_used_at
    resp = _session().post(
        f"{_ELEVEN}/text-to-speech/{settings.elevenlabs_voice_id}/stream",
        params={"output_format": f"pcm_{PLAY_RATE}"},
        json={
            "text": text,
            "model_id": settings.elevenlabs_model,
            # A little looser than default: sounds more like someone talking than reading.
            "voice_settings": {"stability": 0.4, "similarity_boost": 0.8, "style": 0.0,
                               "use_speaker_boost": True},
        },
        timeout=20,
    )
    _eleven_used_at = time.time()
    if resp.status_code in (401, 402, 403, 429):
        # Bad key or the month's free characters are used up: the free voice takes over
        # for a while instead of failing on every sentence.
        _eleven_off_until = time.time() + 600
        log.warning("ElevenLabs said %s (%s); using the free voice for 10 minutes",
                    resp.status_code, resp.text[:200])
    resp.raise_for_status()
    pcm = np.frombuffer(resp.content[: len(resp.content) // 2 * 2], dtype="<i2")
    if pcm.size == 0:
        raise RuntimeError("ElevenLabs sent no sound")
    return _wav_bytes(pcm.astype(np.float32) / 32768.0)


def warm_elevenlabs() -> None:
    """Open the connection while you're still talking, so the first sentence goes straight out."""
    if not eleven_on() or time.time() - _eleven_used_at < 20:
        return

    def work() -> None:
        global _eleven_used_at
        try:
            _session().get(f"{_ELEVEN}/models", timeout=5)
            _eleven_used_at = time.time()
        except Exception:
            log.debug("ElevenLabs warm-up failed", exc_info=True)

    threading.Thread(target=work, name="eleven-warm", daemon=True).start()


_SPANISH_HINTS = set(
    "que de el la los las un una es en por para con no sí si muy pero tu tú tus mi te "
    "hay tienes tengo está están hoy mañana ahora vale bueno qué cómo dónde cuándo también "
    "tarea correo correos música buenos buenas días tardes noches hola".split()
)
_ENGLISH_HINTS = set(
    "the and you your is are to of it what's what how good got today tomorrow now "
    "music homework email emails hey yo back let's i'm you've have has with for".split()
)


def is_spanish(text: str) -> bool:
    if re.search(r"[ñ¿¡]", text):
        return True
    words = re.findall(r"[a-záéíóúüñ']+", text.lower())
    es = sum(w in _SPANISH_HINTS for w in words)
    en = sum(w in _ENGLISH_HINTS for w in words)
    return es > en


def _edge(text: str, voice: str | None = None) -> bytes:
    import edge_tts

    voice = voice or (settings.edge_voice_es if is_spanish(text) else settings.edge_voice)

    async def run() -> bytes:
        audio = bytearray()
        async for chunk in edge_tts.Communicate(text, voice).stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
        return bytes(audio)

    return asyncio.run(run())


# ------------------------------------------------------------------ Mac voice
#
# macOS's own speech engine ("say"): starts in a fraction of a second and works
# offline. Downloaded Premium/Enhanced voices sound the most natural
# (System Settings > Accessibility > Spoken Content > System voice > Manage Voices).

_NOVELTY = {
    "albert", "bad news", "bahh", "bells", "boing", "bubbles", "cellos", "good news", "jester",
    "organ", "superstar", "trinoids", "whisper", "wobble", "zarvox", "fred", "junior", "kathy",
    "ralph", "eddy", "flo", "grandma", "grandpa", "reed", "rocko", "sandy", "shelley", "deranged",
    "hysterical", "pipe organ", "princess",
}
_MAC_EN = ["Evan", "Nathan", "Tom", "Alex", "Daniel", "Oliver", "Aaron", "Arthur", "Samantha", "Ava", "Zoe", "Allison"]
_MAC_ES = ["Jorge", "Juan", "Diego", "Carlos", "Mónica", "Marisol", "Paulina", "Angélica"]
_mac_voice_list: list[tuple[str, str]] | None = None


def mac_voices() -> list[tuple[str, str]]:
    """Installed Mac voices as (name, locale), e.g. ("Evan (Enhanced)", "en_US")."""
    global _mac_voice_list
    if _mac_voice_list is None:
        import subprocess

        out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
        found = []
        for line in out.splitlines():
            m = re.match(r"^(.+?)\s+([a-z]{2,3}[_-][A-Za-z0-9]+)\s+#", line)
            if m:
                found.append((m.group(1).strip(), m.group(2).replace("-", "_")))
        _mac_voice_list = found
    return _mac_voice_list


def pick_mac_voice(spanish: bool, voices: list[tuple[str, str]] | None = None) -> str | None:
    wanted = (settings.mac_voice_es if spanish else settings.mac_voice).strip()
    voices = mac_voices() if voices is None else voices
    names = {n.lower(): n for n, _ in voices}
    if wanted and wanted.lower() in names:
        return names[wanted.lower()]
    prefix = "es" if spanish else "en"
    mine = [(n, loc) for n, loc in voices if loc.lower().startswith(prefix)
            and re.sub(r"\s*\(.*\)", "", n).strip().lower() not in _NOVELTY]
    if not mine:
        return None
    order = _MAC_ES if spanish else _MAC_EN
    home = ("es_es", "es_mx") if spanish else ("en_us", "en_gb")

    def rank(item: tuple[str, str]) -> tuple:
        name, loc = item
        base = re.sub(r"\s*\(.*\)", "", name).strip()
        low = name.lower()
        quality = 0 if "premium" in low else 1 if "enhanced" in low else 2
        known = order.index(base) if base in order else len(order)
        # Natural (Premium/Enhanced) voices first, then the list order (male voices
        # first: Emporio is a "he"), then the home accent.
        return (quality == 2, known, quality, 0 if loc.lower() in home else 1, name)

    return sorted(mine, key=rank)[0][0]


def _mac_say(text: str, voice: str) -> bytes:
    """Speak into a WAV file with the Mac's voice and return its bytes."""
    import os
    import subprocess
    import tempfile

    fd, path = tempfile.mkstemp(prefix="emporio-say-", suffix=".wav")
    os.close(fd)
    try:
        subprocess.run(
            ["say", "-v", voice, "-o", path, "--file-format=WAVE", f"--data-format=LEI16@{PLAY_RATE}"],
            input=text, text=True, capture_output=True, timeout=30, check=True,
        )
        with open(path, "rb") as f:
            data = f.read()
        if len(data) <= 44:
            raise RuntimeError("the Mac voice made no sound")
        return data
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


_last_warm = 0.0


def warm_voice() -> None:
    """Wake the Mac's speech engine while you talk, so his first words come out at once."""
    global _last_warm
    if leo.on():
        return  # already loaded, nothing to wake
    if eleven_on():
        warm_elevenlabs()
        return
    if _engine() != "mac" or time.time() - _last_warm < 60:
        return
    _last_warm = time.time()

    def work() -> None:
        for spanish in (False, True):
            try:
                voice = pick_mac_voice(spanish)
                if voice:
                    _mac_say("Hm.", voice)
            except Exception:
                log.debug("Voice warm-up failed", exc_info=True)

    threading.Thread(target=work, name="voice-warm", daemon=True).start()


def voice_name() -> str:
    if leo.on():
        return "Leo"
    if eleven_on():
        return "ElevenLabs"
    return "Mac voice" if _engine() == "mac" else "Microsoft neural"


def _engine() -> str:
    engine = settings.voice_engine
    if engine not in ("mac", "edge"):
        engine = "mac" if IS_MAC else "edge"
    if engine == "mac" and not IS_MAC:
        engine = "edge"
    return engine


# Short lines ("Next one.", "Opening Spotify.") are kept on disk, so saying them
# again is instant instead of waiting for the voice service.
_CACHE_MAX_CHARS = 80
_CACHE_MAX_FILES = 400


def _cache_path(engine: str, text: str):
    import hashlib

    key = hashlib.sha1(f"{engine}|{text}".encode("utf-8")).hexdigest()
    return DATA_DIR / "voice_cache" / f"{key}.mp3"


def _cached(engine: str, text: str, make: Callable[[], bytes]) -> bytes:
    if len(text) > _CACHE_MAX_CHARS:
        return make()
    path = _cache_path(engine, text)
    try:
        return path.read_bytes()
    except OSError:
        pass
    audio = make()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        files = list(path.parent.glob("*.mp3"))
        if len(files) >= _CACHE_MAX_FILES:  # forget the oldest
            for old in sorted(files, key=lambda f: f.stat().st_mtime)[: len(files) // 4]:
                old.unlink(missing_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(audio)
        tmp.replace(path)
    except OSError:
        log.debug("Couldn't cache voice line", exc_info=True)
    return audio


def live_mac_voice(text: str, spanish: bool) -> str | None:
    """The Mac voice to speak this straight to the speaker with, or None to prepare a file.

    Speaking live starts in a fraction of a second, because `say` plays while it's still
    working out the rest. Lines saved earlier (common replies) still play from the file.
    """
    if leo.on() or eleven_on():
        return None
    if _engine() != "mac":
        return None
    try:
        voice = pick_mac_voice(spanish)
    except Exception:
        return None
    if not voice:
        return None
    if len(text) <= _CACHE_MAX_CHARS and _cache_path(f"mac|{voice}", text).exists():
        return None
    return voice


def say_live(text: str, voice: str, stop: threading.Event | None = None) -> None:
    """Speak with the Mac's voice straight to the current speaker; waits until done."""
    import subprocess

    proc = subprocess.Popen(["say", "-v", voice], stdin=subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        proc.stdin.write(text)
        proc.stdin.close()
    except OSError:
        pass
    limit = time.time() + 10 + len(text) / 5
    while proc.poll() is None:
        if (stop is not None and stop.wait(0.02)) or time.time() > limit:
            proc.terminate()
            proc.wait(2)
            return
        if stop is None:
            time.sleep(0.02)
    if proc.returncode != 0:
        err = (proc.stderr.read() or "").strip() if proc.stderr else ""
        raise RuntimeError(f"say failed: {err or proc.returncode}")


def estimated_envelope(text: str) -> tuple[list[float], float]:
    """A made-up loudness curve and length for live speech, so the orb still moves."""
    import math

    seconds = max(0.6, len(text.split()) / 2.8)
    n = int(seconds * ENVELOPE_HZ)
    env = [round(0.45 + 0.4 * abs(math.sin(i * 0.85)) * (0.75 + 0.25 * math.sin(i * 0.23)), 3)
           for i in range(n)]
    return env, seconds


def _leo(text: str, spanish: bool, first: bool) -> bytes:
    samples, rate = leo.make(text, spanish, first)
    return _wav_bytes(samples, rate)


def synthesize(text: str, spanish: bool | None = None, first: bool = False) -> bytes:
    """The sound of text. first: his first words of a reply, where speed counts most."""
    if leo.on():
        es = is_spanish(text) if spanish is None else spanish
        try:
            return _cached(f"leo1|{'es' if es else 'en'}", text, lambda: _leo(text, es, first))
        except Exception as exc:
            log.warning("Leo failed, using a backup voice: %s", exc)
    if eleven_on():
        try:
            engine = f"11pcm|{settings.elevenlabs_voice_id}|{settings.elevenlabs_model}"
            return _cached(engine, text, lambda: _elevenlabs(text))
        except Exception as exc:
            log.warning("ElevenLabs failed, using backup voice: %s", exc)
    if spanish is None:
        spanish = is_spanish(text)
    if _engine() == "mac":
        try:
            mac = pick_mac_voice(spanish)
            if mac:
                return _cached(f"mac|{mac}", text, lambda: _mac_say(text, mac))
            log.warning("No %s Mac voice installed; using the online voice", "Spanish" if spanish else "English")
        except Exception as exc:
            log.warning("Mac voice failed, using the online voice: %s", exc)
    voice = settings.edge_voice_es if spanish else settings.edge_voice
    try:
        return _cached(f"edge|{voice}", text, lambda: _edge(text, voice))
    except Exception as exc:
        if not IS_MAC:
            raise
        log.warning("Online voice failed, using the Mac voice: %s", exc)
        mac = pick_mac_voice(spanish) or pick_mac_voice(not spanish)
        if not mac:
            raise
        return _mac_say(text, mac)


def warm_up(lines: list[str]) -> None:
    """Prepare common short lines in the background so they play instantly later."""
    for line in lines:
        try:
            synthesize(_clean_for_speech(line))
        except Exception:
            log.debug("Warm-up failed for %r", line, exc_info=True)
            return  # offline: try again next start


def decode(mp3: bytes) -> np.ndarray:
    import miniaudio

    sound = miniaudio.decode(
        mp3,
        output_format=miniaudio.SampleFormat.FLOAT32,
        nchannels=1,
        sample_rate=PLAY_RATE,
    )
    return np.frombuffer(sound.samples, dtype=np.float32).copy()


def envelope(samples: np.ndarray) -> list[float]:
    """Loudness curve (0..1) so the orb moves with the voice."""
    step = PLAY_RATE // ENVELOPE_HZ
    n = len(samples) // step
    if n == 0:
        return []
    rms = np.sqrt(np.mean(samples[: n * step].reshape(n, step) ** 2, axis=1))
    peak = float(np.percentile(rms, 95)) or 1.0
    return [round(float(min(1.0, v / peak)), 3) for v in rms]


_SENTENCE_END = re.compile(r"(?<=[.!?…])[\"')\]]*\s+")
# Before he has said anything, a long first sentence is split at its first comma, so the
# voice can start on the short part while the rest is still being prepared.
_FIRST_CLAUSE = re.compile(r"(?<=,)\s+")


def split_sentences(text: str) -> list[str]:
    """Break a reply into sentences, so the first one can play while the rest is prepared."""
    parts = [p.strip() for p in _SENTENCE_END.split(text) if p.strip()]
    out: list[str] = []
    for p in parts:
        # Very short bits ("Yo." "Okay.") ride along with the next sentence.
        if out and len(out[-1]) < 12:
            out[-1] = f"{out[-1]} {p}"
        else:
            out.append(p)
    return out


class TextStream:
    """Collects text as the AI writes it and hands out whole sentences."""

    def __init__(self, on_sentence: Callable[[str], None]):
        self.on_sentence = on_sentence
        self.buf = ""
        self.in_think = False
        self.sent_any = False

    def feed(self, delta: str) -> None:
        if not delta:
            return
        self.buf += delta
        # Some models think out loud in <think> tags: never speak that part.
        while True:
            if self.in_think:
                end = self.buf.find("</think>")
                if end < 0:
                    return
                self.buf = self.buf[end + len("</think>"):]
                self.in_think = False
            start = self.buf.find("<think>")
            if start < 0:
                break
            before, after = self.buf[:start], self.buf[start + len("<think>"):]
            self._emit(before, final=True)
            self.buf = after
            self.in_think = True
        self._emit(self.buf, final=False)

    def _emit(self, text: str, final: bool) -> None:
        last = 0
        for m in _SENTENCE_END.finditer(text):
            piece = text[last:m.start()].strip()
            # The first sentence goes out as soon as possible; later ones a bit bigger.
            if len(piece) >= (2 if not self.sent_any else 12):
                self._send(piece)
                last = m.end()
        if not self.sent_any and not final:
            for m in _FIRST_CLAUSE.finditer(text, last):
                piece = text[last:m.start()].strip()
                if len(piece.split()) >= 4:
                    self._send(piece)
                    last = m.end()
                    break
        rest = text[last:]
        if final:
            if rest.strip():
                self._send(rest.strip())
            rest = ""
        self.buf = rest

    def _send(self, sentence: str) -> None:
        self.sent_any = True
        self.on_sentence(sentence)

    def close(self) -> None:
        if not self.in_think and self.buf.strip():
            self._send(self.buf.strip())
        self.buf = ""


# ------------------------------------------------------------------ playback
#
# On a Mac the sound goes through macOS's own player (afplay), so it always comes
# out of the speaker that is selected right now, even one connected after Emporio
# started. (The audio library picks the output once, at start.)


def _wav_bytes(samples: np.ndarray, rate: int = PLAY_RATE) -> bytes:
    import io
    import wave

    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def _use_afplay() -> bool:
    import shutil

    return IS_MAC and shutil.which("afplay") is not None


def play_samples(samples: np.ndarray, stop: threading.Event | None = None) -> None:
    """Play and wait until done, or until stop is set."""
    total = len(samples) / PLAY_RATE
    if _use_afplay():
        import os
        import subprocess
        import tempfile

        fd, path = tempfile.mkstemp(prefix="emporio-", suffix=".wav")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(_wav_bytes(samples))
            proc = subprocess.Popen(["afplay", path], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            limit = time.time() + total + 5
            while proc.poll() is None:
                if (stop is not None and stop.wait(0.02)) or time.time() > limit:
                    proc.terminate()
                    break
                if stop is None:
                    time.sleep(0.02)
            if proc.returncode not in (None, 0, -15):
                err = (proc.stderr.read() or b"").decode(errors="replace").strip()
                raise RuntimeError(f"afplay failed: {err or proc.returncode}")
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        return
    import sounddevice as sd

    sd.play(samples, PLAY_RATE)
    waited = 0.0
    while waited < total + 0.05:
        if stop is not None and stop.wait(0.02):
            sd.stop()
            return
        if stop is None:
            time.sleep(0.02)
        waited += 0.02
    sd.stop()


class Speaker:
    """Speaks sentences as they arrive: the next one is prepared while one plays."""

    def __init__(self, voice: "Voice", on_start=None, spanish: bool | None = None):
        self.voice = voice
        self.on_start = on_start
        self.spanish = spanish
        self.spoken: list[str] = []
        self._todo: "queue.Queue[str | None]" = queue.Queue()
        self._ready: "queue.Queue[np.ndarray | tuple[str, str] | None]" = queue.Queue()
        self._synth = threading.Thread(target=self._prepare, name="voice-prepare", daemon=True)
        self._play = threading.Thread(target=self._playback, name="voice-play", daemon=True)
        self._started = time.time()
        self._synth.start()
        self._play.start()

    @property
    def said_anything(self) -> bool:
        return bool(self.spoken)

    def add(self, text: str) -> None:
        text = _clean_for_speech(text)
        if not text or not settings.voice_enabled:
            return
        if self.spanish is None:  # pick the voice once, from the first sentence
            self.spanish = is_spanish(text)
        self.spoken.append(text)
        self._todo.put(text)

    def finish(self) -> None:
        """Wait until everything added has been said (or stop() was pressed)."""
        self._todo.put(None)
        while self._play.is_alive():
            self._play.join(0.1)

    def _prepare(self) -> None:
        first = True
        while True:
            text = self._todo.get()
            if text is None or self.voice._stop.is_set():
                self._ready.put(None)
                return
            live = live_mac_voice(text, bool(self.spanish))
            if live:
                self._ready.put((text, live))  # spoken live: nothing to prepare
                continue
            try:
                samples = decode(synthesize(text, self.spanish, first))
                first = False
            except Exception:
                log.exception("Voice failed for %r", text)
                self.voice.failed = True
                continue
            self._ready.put(samples)

    def _playback(self) -> None:
        first = True
        while True:
            samples = self._ready.get()
            if samples is None or self.voice._stop.is_set():
                return
            if first:
                log.info("Voice started %.2fs after the reply began", time.time() - self._started)
                first = False
            try:
                if isinstance(samples, tuple):
                    self._say_live(*samples)
                else:
                    if self.on_start:
                        self.on_start(envelope(samples), len(samples) / PLAY_RATE)
                    play_samples(samples, self.voice._stop)
            except Exception:
                log.exception("Playing the voice failed")
                self.voice.failed = True
            if self.voice._stop.is_set():
                return


    def _say_live(self, text: str, voice: str) -> None:
        if self.on_start:
            self.on_start(*estimated_envelope(text))
        try:
            say_live(text, voice, self.voice._stop)
        except Exception as exc:
            # The live voice didn't work: prepare it the usual way (another voice if needed).
            log.warning("Live Mac voice failed (%s); preparing it instead", exc)
            play_samples(decode(synthesize(text, self.spanish)), self.voice._stop)


class Voice:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self.failed = False

    def stream(self, on_start=None, spanish: bool | None = None) -> Speaker:
        self._stop.clear()
        self.failed = False
        return Speaker(self, on_start, spanish)

    def speak(
        self,
        text: str,
        on_start: Callable[[list[float], float], None] | None = None,
    ) -> None:
        """Say text out loud. Blocks until finished or interrupted."""
        text = _clean_for_speech(text)
        if not text or not settings.voice_enabled:
            return
        speaker = self.stream(on_start)
        for sentence in split_sentences(text):
            speaker.add(sentence)
        speaker.finish()
        if self.failed and not speaker.voice._stop.is_set():
            raise RuntimeError("voice output failed")

    def stop(self) -> None:
        self._stop.set()


_CHIME: "np.ndarray | None" = None


def chime() -> None:
    """A soft two-note "got it", made on the spot (no internet), played without waiting."""
    global _CHIME
    if not settings.voice_enabled:
        return
    if _CHIME is None:
        notes = []
        for freq, dur in ((880.0, 0.07), (1318.5, 0.09)):
            t = np.arange(int(PLAY_RATE * dur)) / PLAY_RATE
            fade = np.minimum(1.0, np.minimum(t, dur - t) / 0.012)
            notes.append((np.sin(2 * np.pi * freq * t) * fade * 0.18).astype(np.float32))
        _CHIME = np.concatenate(notes)

    def run() -> None:
        try:
            play_samples(_CHIME)
        except Exception:
            log.debug("Chime failed", exc_info=True)

    threading.Thread(target=run, name="chime", daemon=True).start()
