"""Always-on listening. Everything stays on the PC: audio is turned into text
locally with Whisper, and only sentences that contain "Emporio" (or replies right
after he speaks) are passed on."""

from __future__ import annotations

import difflib
import logging
import os
import queue
import re
import threading
import time
import unicodedata
from typing import Callable

import numpy as np

from .config import settings

log = logging.getLogger("emporio.ears")

SAMPLE_RATE = 16000
FRAME = 480  # 30 ms
_MIN_SPEECH_S = 0.35
_BLOCKED_AFTER_S = 6.0  # this long of exact zeros means the OS is blocking the mic
_END_SILENCE_S = 0.6  # this much quiet means you finished talking
_MAX_UTTERANCE_S = 20.0
_PRE_ROLL_FRAMES = 10  # keep 300 ms before speech starts so the first word isn't cut
# While music plays, listen for his name every this often during speech, so the music
# can be turned down right away instead of after you've finished talking.
_SPOT_EVERY_S = 0.4
_SPOT_WINDOW_S = 2.5
_SPOT_BACK_S = 0.3  # start the kept recording a little before the name (never clip it)
# Over music, a line only counts as his name when Whisper is sure of it: songs make it
# "hear" words that aren't there, and the name is what it's told to expect.
_MUSIC_MAX_NO_SPEECH = 0.4
_MUSIC_MIN_LOGPROB = -1.0
# After his name over music, the end of your sentence is found against the (turned
# down) song's own level, not the quiet room's, so he doesn't wait for 20 s of song.
_FLOOR_FRAMES = 50  # 1.5 s
_FLOOR_RATIO = 2.0


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9' ]+", " ", text)


def find_wake(text: str, wake_words: list[str], strict: bool = False) -> bool:
    """True if the sentence addresses the assistant by name (fuzzy, accent-proof).

    strict (while music plays): only the known spellings, or something very close to his
    real name, so song words like "empire" don't wake him."""
    words = _normalize(text).split()
    targets = [_normalize(w).strip() for w in wake_words]
    name = _normalize(settings.assistant_name).strip()
    candidates = words + [a + b for a, b in zip(words, words[1:])]  # "em porio"
    for cand in candidates:
        cand = cand.strip("'")
        if len(cand) < 5:
            continue
        if strict:
            if cand in targets or difflib.SequenceMatcher(None, cand, name).ratio() >= 0.86:
                return True
            continue
        for t in targets:
            if cand == t or difflib.SequenceMatcher(None, cand, t).ratio() >= 0.8:
                return True
    return False


def wake_index(words: list[str], wake_words: list[str]) -> int | None:
    """Position of the first word that is his name, or None."""
    for i, w in enumerate(words):
        # "Em porio": the name split in two counts from its first half.
        if (i + 1 < len(words) and len(_normalize(w).strip()) <= 4
                and find_wake(w + words[i + 1], wake_words)) or find_wake(w, wake_words):
            return i
    return None


def from_the_name(text: str, wake_words: list[str]) -> str:
    """'...song lyrics... Emporio, what time is it?' -> 'Emporio, what time is it?'

    Used while music plays: words before his name are usually the song. When the name
    comes last ("what time is it, Emporio?") everything is kept."""
    words = text.split()
    i = wake_index(words, wake_words)
    if not i:
        return text
    rest = words[i:]
    if len(_normalize(" ".join(rest[1:])).split()) < 2:
        return text
    return " ".join(rest)


def clean_audio(audio: np.ndarray) -> np.ndarray:
    """Remove any DC offset and lift a quiet recording, so speech is easier to make out."""
    if audio.size == 0:
        return audio
    audio = audio - np.float32(audio.mean())
    peak = float(np.max(np.abs(audio)))
    if 0.005 < peak < 0.35:
        audio = audio * np.float32(min(8.0, 0.6 / peak))
    return audio.astype(np.float32, copy=False)


def vocabulary() -> tuple[str, str]:
    """(initial prompt, hotwords): the words he should expect to hear."""
    extra = [w.strip() for w in settings.extra_words.split(",") if w.strip()]
    names = [settings.assistant_name, settings.user_name, "Spotify", "Gmail", "Google Classroom",
             "YouTube", "Chrome", "Discord", "WhatsApp"] + extra
    prompt = (f"{settings.assistant_name}, {settings.user_name}, Spotify, Gmail, Classroom, homework, "
              "investments, weather, lock in mode, play Passionfruit by Drake, next song, "
              "turn it up, open Chrome, come back, what time is it?")
    if extra:
        prompt += " " + ", ".join(extra) + "."
    return prompt, " ".join(dict.fromkeys(names))


def _physical_cores() -> int:
    """Real cores, not hyper-threads: Whisper runs slower when given the doubled count."""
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


_HAS_ENGLISH_MODEL = {"tiny", "base", "small", "medium"}


def english_only() -> bool:
    """True when the transcript is always English (Gemini still hears Spanish in the recording)."""
    if settings.language in ("en", "es"):
        return settings.language == "en"
    return settings.whisper_language == "en"


def _warm(model) -> None:
    """The first transcription is slow while Whisper sets itself up: do it now, on silence."""
    try:
        started = time.time()
        segments, _ = model.transcribe(
            np.zeros(SAMPLE_RATE, dtype=np.float32), language="en", beam_size=1,
            vad_filter=False, without_timestamps=True, condition_on_previous_text=False,
        )
        list(segments)
        log.info("Whisper warmed up in %.2fs", time.time() - started)
    except Exception:
        log.debug("Whisper warm-up failed", exc_info=True)


_UNFINISHED_WAIT_S = 2.0  # how long he waits for the rest of a sentence that stopped midway
# After just his name ("Emporio..."), he waits this long for you to think and ask.
_NAME_WAIT_S = 20.0
_DANGLING = {
    # Only words a sentence can't end on, so a normal question is never held back.
    "the", "a", "an", "to", "and", "or", "but", "of", "for", "with", "my", "your", "about",
    "if", "so", "because", "um", "uh", "umm", "uhh", "hmm", "de", "el", "la", "los", "las",
    "y", "o", "que", "por", "para", "con", "mi", "tu", "un", "una", "del", "al",
}
# Thinking noises after his name: still just his name, so he keeps waiting.
_THINKING = {
    "um", "umm", "uh", "uhh", "uhm", "hmm", "hm", "mm", "mhm", "so", "like", "wait", "well",
    "let", "me", "think", "see", "bro", "yeah", "eh", "este", "pues", "a", "ver", "bueno",
}


def _looks_unfinished(text: str) -> bool:
    """'What do you...' or 'open the' : you paused mid-sentence, so the rest is coming."""
    t = text.strip()
    if t.endswith(("...", "…")):
        return True
    if t.endswith("?"):
        return False
    words = re.findall(r"[\wáéíóúñü']+", t.lower())
    return bool(words) and words[-1] in _DANGLING


def _just_the_name(text: str) -> bool:
    """'Emporio.' / 'Hey Emporio?' with nothing after it."""
    from .quick import _strip

    rest = [w for w in _strip(text).split() if w not in _THINKING]
    return len(" ".join(rest)) < 2


class Ears:
    def __init__(
        self,
        on_heard: Callable[..., None],
        on_state: Callable[[str], None],
        on_mic_blocked: Callable[[bool], None] | None = None,
        on_speech_begin: Callable[[], None] | None = None,
        on_name_only: Callable[[], None] | None = None,
        music_on: Callable[[], bool] | None = None,
        on_wake: Callable[[], None] | None = None,
        on_ignored: Callable[[], None] | None = None,
    ):
        """on_heard(text, addressed, language): addressed=True when the name was said or
        we're inside the follow-up window. on_state('listening'|'hearing'|'muted')."""
        self.on_heard = on_heard
        self.on_state = on_state
        self._frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=2000)
        self._paused = threading.Event()  # set while Emporio is talking
        self.muted = False
        self._follow_up_until = 0.0
        # After you say just "Emporio": your question comes next. While music plays this is
        # the only time he listens without hearing his name in the same sentence.
        self._name_until = 0.0
        self._speech_started = 0.0
        self._stop = threading.Event()
        self._model = None
        self.ready = threading.Event()
        self.error: str | None = None
        # macOS gives an app pure digital silence (not an error) when it has no
        # microphone permission, so watch for that and tell the user how to fix it.
        self.on_mic_blocked = on_mic_blocked
        # Called the moment someone starts talking, to get things ready early.
        self.on_speech_begin = on_speech_begin
        self.model_name = settings.whisper_model
        self._pending: tuple[np.ndarray, float] | None = None  # first half of a paused sentence
        # Called when only his name was said ("Emporio." ... pause ... question).
        self.on_name_only = on_name_only
        self.last_voice_at = 0.0  # when the last loud frame arrived
        self.last_transcribe_s = 0.0
        self._zero_frames = 0
        self.mic_blocked = False
        # Music: music_on() says if a song is playing; on_wake() turns it down the
        # moment his name is heard.
        self.music_on = music_on
        self.on_wake = on_wake
        # Called when a sentence turned out not to be for him (nothing heard, no name),
        # so music turned down for it always comes back.
        self.on_ignored = on_ignored
        self._spotted = False  # his name was heard by the quick check over the music
        self.talking = False  # you're in the middle of a sentence
        self._music_utt = False  # music was playing during this sentence
        self._woke = False  # his name was already heard in this sentence

    # ------------------------------------------------------------ control

    def pause(self) -> None:
        self._paused.set()

    def resume(self, follow_up: bool = True) -> None:
        # Drop anything the mic caught while Emporio was speaking (his own voice).
        while not self._frames.empty():
            try:
                self._frames.get_nowait()
            except queue.Empty:
                break
        if follow_up:
            self._follow_up_until = time.time() + settings.follow_up_seconds
        self._paused.clear()

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        self.on_state("muted" if muted else "listening")

    def stop(self) -> None:
        self._stop.set()

    # ------------------------------------------------------------- engine

    def start(self) -> None:
        threading.Thread(target=self._run, name="ears", daemon=True).start()

    def _load_model(self):
        from faster_whisper import WhisperModel

        compute = "int8" if settings.whisper_device == "cpu" else "float16"
        name = settings.whisper_model
        names = [name]
        if english_only() and name in _HAS_ENGLISH_MODEL:
            names.insert(0, f"{name}.en")  # same speed, hears English better
        for n, candidate in enumerate(names):
            log.info("Loading Whisper '%s' on %s", candidate, settings.whisper_device)
            try:
                model = WhisperModel(
                    candidate,
                    device=settings.whisper_device,
                    compute_type=compute,
                    cpu_threads=_physical_cores(),
                )
            except Exception:
                if n == len(names) - 1:
                    raise
                log.warning("Couldn't load Whisper '%s'; using '%s'", candidate, names[-1], exc_info=True)
                continue
            self.model_name = candidate
            _warm(model)
            return model

    def _callback(self, indata, frames, time_info, status) -> None:  # audio thread
        if self._paused.is_set() or self.muted:
            return
        try:
            self._frames.put_nowait(indata[:, 0].copy())
        except queue.Full:
            pass

    def _run(self) -> None:
        try:
            import sounddevice as sd

            self._model = self._load_model()
            device = settings.mic_device or None
            if device and device.isdigit():
                device = int(device)
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                blocksize=FRAME,
                device=device,
                callback=self._callback,
            )
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            log.exception("Microphone or Whisper failed to start")
            self.ready.set()
            return

        with stream:
            self.ready.set()
            self.on_state("listening")
            self._segment_loop()

    def _segment_loop(self) -> None:
        noise = 0.004  # running estimate of the room's background level (RMS)
        pre_roll: list[np.ndarray] = []
        speech: list[np.ndarray] = []
        in_speech = False
        voiced = 0
        silent = 0
        end_frames = int(_END_SILENCE_S * SAMPLE_RATE / FRAME)
        max_frames = int(_MAX_UTTERANCE_S * SAMPLE_RATE / FRAME)
        spot_every = int(_SPOT_EVERY_S * SAMPLE_RATE / FRAME)
        last_spot = 0
        recent: list[float] = []  # loudness of the last frames, while his name is being answered

        while not self._stop.is_set():
            self._flush_pending(in_speech)
            try:
                frame = self._frames.get(timeout=0.5)
            except queue.Empty:
                if in_speech and self._paused.is_set():
                    speech, in_speech = [], False
                    self.talking = False
                continue

            self._watch_for_blocked_mic(frame)
            rms = float(np.sqrt(np.mean(frame**2)) + 1e-9)
            loud = rms > noise * settings.mic_sensitivity and rms > 0.006

            if not in_speech:
                # Adapt slowly to the room so fans or music don't count as speech.
                noise = 0.98 * noise + 0.02 * min(rms, noise * 4)
                pre_roll.append(frame)
                if len(pre_roll) > _PRE_ROLL_FRAMES:
                    pre_roll.pop(0)
                if loud:
                    in_speech, voiced, silent = True, 1, 0
                    speech = list(pre_roll)
                    last_spot = 0
                    self._begin()
                continue

            speech.append(frame)
            if self._woke and self._music_utt:
                recent.append(rms)
                if len(recent) > _FLOOR_FRAMES:
                    recent.pop(0)
                if len(recent) == _FLOOR_FRAMES:
                    # The song keeps the mic busy: you've stopped when it's back to its level.
                    loud = loud and rms > float(np.percentile(recent, 20)) * _FLOOR_RATIO
            else:
                recent = []
            if loud:
                voiced += 1
                silent = 0
                self.last_voice_at = time.time()
            else:
                silent += 1

            if not self._woke and len(speech) - last_spot >= spot_every and self._music_playing():
                last_spot = len(speech)
                cut = self._spot(speech)
                if cut is not None:
                    # His name: keep only from there on (the song before it is dropped),
                    # and the 20 s limit counts from the name.
                    speech = speech[cut:]
                    last_spot = 0

            if silent >= end_frames or len(speech) >= max_frames:
                in_speech = False
                self.talking = False
                pre_roll = []
                if self._music_utt and not self._woke and self._speech_started >= self._name_until:
                    # Only the song so far: just check its last seconds for his name
                    # instead of writing out the whole song (that would make him slow).
                    speech = speech[-int(_SPOT_WINDOW_S * SAMPLE_RATE / FRAME) - spot_every:]
                audio = np.concatenate(speech)
                speech = []
                recent = []
                if voiced * FRAME / SAMPLE_RATE >= _MIN_SPEECH_S:
                    self._handle(audio)
                else:
                    self._not_for_me()
                if not self._paused.is_set() and not self.muted:
                    self.on_state("listening")

    def _begin(self) -> None:
        """You started talking."""
        self._speech_started = time.time()
        self.last_voice_at = self._speech_started
        self.talking = True
        self._woke = False
        self._spotted = False
        self._music_utt = False
        self.on_state("hearing")
        if self.on_speech_begin:
            try:
                self.on_speech_begin()
            except Exception:
                log.debug("speech-begin hook failed", exc_info=True)
        # Your question right after "Emporio": turn the music down straight away.
        # (Anything else over music waits until his name is heard.)
        if self._speech_started < self._name_until and self._music_playing():
            self._music_utt = True
            self._wake()

    def _music_playing(self) -> bool:
        if self.music_on is None:
            return False
        try:
            return bool(self.music_on())
        except Exception:
            return False

    def _not_for_me(self) -> None:
        """The sentence wasn't for him: let the music come back (unless he's still
        waiting for your question after his name)."""
        if self.on_ignored and time.time() >= self._name_until:
            try:
                self.on_ignored()
            except Exception:
                log.debug("ignored hook failed", exc_info=True)

    def _wake(self) -> None:
        self._woke = True
        if self.on_wake:
            try:
                self.on_wake()
            except Exception:
                log.debug("wake hook failed", exc_info=True)

    def _spot(self, speech: list[np.ndarray]) -> int | None:
        """Music is on and you're talking: is his name in the last couple of seconds?
        Returns the frame to keep the recording from, or None."""
        self._music_utt = True
        window = int(_SPOT_WINDOW_S * SAMPLE_RATE / FRAME)
        start = max(0, len(speech) - window)
        audio = clean_audio(np.concatenate(speech[start:]))
        try:
            segments, _ = self._model.transcribe(
                audio, language="en", beam_size=1, vad_filter=False, without_timestamps=False,
                word_timestamps=True, condition_on_previous_text=False,
                initial_prompt=f"{settings.assistant_name}.",
            )
            segments = list(segments)
        except Exception:
            log.debug("Listening for the name failed", exc_info=True)
            return None
        text = " ".join(s.text.strip() for s in segments if _sure(s))
        if not find_wake(text, settings.wake_words, strict=True):
            return None
        log.info("Heard his name over the music; turning it down")
        self._spotted = True
        self._wake()
        at = 0.0
        for seg in segments:
            for w in getattr(seg, "words", None) or []:
                if find_wake(w.word, settings.wake_words):
                    at = max(0.0, float(w.start) - _SPOT_BACK_S)
                    break
            else:
                continue
            break
        return start + int(at * SAMPLE_RATE / FRAME)

    def _watch_for_blocked_mic(self, frame: np.ndarray) -> None:
        if np.any(frame):
            self._zero_frames = 0
            if self.mic_blocked:
                self.mic_blocked = False
                if self.on_mic_blocked:
                    self.on_mic_blocked(False)
            return
        self._zero_frames += 1
        if not self.mic_blocked and self._zero_frames * FRAME / SAMPLE_RATE >= _BLOCKED_AFTER_S:
            self.mic_blocked = True
            log.warning("Microphone gives only silence; permission is probably off")
            if self.on_mic_blocked:
                self.on_mic_blocked(True)

    def _flush_pending(self, in_speech: bool) -> None:
        """Nothing more came after a half sentence: answer what was said."""
        if self._pending is not None and not in_speech \
                and time.time() - self._pending[1] > _UNFINISHED_WAIT_S:
            audio, _ = self._pending
            self._pending = None
            self._handle(audio, final=True)

    def _handle(self, audio: np.ndarray, final: bool = False) -> None:
        if self._pending is not None:
            # The rest of a sentence you paused in: hear both halves together.
            first, _ = self._pending
            self._pending = None
            audio = np.concatenate([first, np.zeros(SAMPLE_RATE // 4, dtype=np.float32), audio])
            final = True
        follow_up = self._speech_started < self._follow_up_until
        name_wait = self._speech_started < self._name_until
        music = self._music_utt or self._music_playing()
        audio = clean_audio(audio)
        if settings.language in ("en", "es"):
            lang = settings.language
        elif settings.whisper_language in ("", "auto"):
            lang = None
        else:
            lang = settings.whisper_language  # skips language guessing: much faster
        if self.model_name.endswith(".en"):
            lang = "en"  # the English-only model can't do anything else
        started = time.time()
        prompt, hotwords = vocabulary()
        try:
            segments, info = self._model.transcribe(
                audio,
                language=lang,
                beam_size=1,
                vad_filter=True,
                condition_on_previous_text=False,
                without_timestamps=True,
                initial_prompt=prompt,
                hotwords=hotwords,
            )
            segments = [s for s in segments if s.no_speech_prob < 0.6]
            text = " ".join(s.text.strip() for s in segments).strip()
        except Exception:
            log.exception("Transcription failed")
            self._not_for_me()
            return
        self.last_transcribe_s = time.time() - started
        log.info("Transcribed %.1fs of speech in %.2fs", len(audio) / SAMPLE_RATE, self.last_transcribe_s)
        if not text or len(_normalize(text).strip()) < 2:
            self._not_for_me()
            return
        if music and self._spotted:
            # The quick check already heard his name clearly: any spelling of it will do.
            named = find_wake(text, settings.wake_words)
        elif music:
            # Only the parts Whisper is sure were said, so a song can't put his name there.
            sure = " ".join(s.text.strip() for s in segments if _sure(s))
            named = find_wake(sure, settings.wake_words, strict=True)
        else:
            named = find_wake(text, settings.wake_words)
        # With music on, only his name (or the question right after it) counts: the
        # usual "answer without his name" window is off, so songs and chatter are ignored.
        addressed = named or name_wait or (follow_up and not music)
        if music and named:
            text = from_the_name(text, settings.wake_words)  # drop the lyrics before his name
            if not self._woke:
                self._wake()
        if named and _just_the_name(text):
            # Only his name: wait for the question instead of answering "Emporio." on its own.
            log.info("Heard his name; waiting for the question")
            # Take your time: he keeps listening for the question without the name.
            self._follow_up_until = time.time() + max(settings.follow_up_seconds, _NAME_WAIT_S)
            self._name_until = self._follow_up_until
            if self.on_name_only:
                self.on_name_only()
            return
        if addressed and not final and _looks_unfinished(text) \
                and len(audio) < _MAX_UTTERANCE_S * SAMPLE_RATE:
            log.info("Sounds unfinished (%s); waiting for the rest", text)
            self._pending = (audio, time.time())
            self._follow_up_until = time.time() + _UNFINISHED_WAIT_S + 1
            self._name_until = self._follow_up_until  # the rest of it counts, music or not
            return
        log.info("Heard (%s): %s", "to me" if addressed else "ignored", text)
        if addressed:
            self._follow_up_until = 0.0
            self._name_until = 0.0
        # The language is only passed on when it was really detected (not forced).
        language = getattr(info, "language", None) if lang is None else (
            lang if settings.language in ("en", "es") else None)
        # The recording goes along too: Gemini can listen to it directly, which is more
        # accurate than the fast local transcript.
        self.on_heard(text, addressed, language, audio)


def _sure(segment) -> bool:
    """Whisper is confident this part was really said (not made up from the music)."""
    return (getattr(segment, "no_speech_prob", 0.0) < _MUSIC_MAX_NO_SPEECH
            and getattr(segment, "avg_logprob", 0.0) > _MUSIC_MIN_LOGPROB)
