"""Always-on listening. Everything stays on this computer: a small detector waits for one
word, "Emporio", and nothing else is written down, sent anywhere or answered.

What the Mac itself is playing is taken out first (echo.py), so to him a loud song is
close to a quiet room.

Two threads share the work, so he is never deaf:
  - "ears" takes in the sound, looks for his name and notices when you stop talking.
    It never does anything slow.
  - "words" turns what you said after his name into text. It starts while you're still
    finishing, so the text is usually ready the moment you stop.
"""

from __future__ import annotations

import difflib
import logging
import queue
import re
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from .config import settings

log = logging.getLogger("emporio.ears")

SAMPLE_RATE = 16000
FRAME = 480  # 30 ms
_BLOCKED_AFTER_S = 6.0  # this long of exact zeros means the OS is blocking the mic


def _frames(seconds: float) -> int:
    return round(seconds * SAMPLE_RATE / FRAME)


# How sure the detector must be. In between, the words have to show his name too.
_NAME_SURE = 0.85
_NAME_MAYBE = 0.3
_NAME_CERTAIN = 0.95  # his name even if the words came out as something else
_NAME_OVER_HIMSELF = 0.95  # while he's talking, his own voice is in the room as well
_NAME_BACK = _frames(1.3)  # the name (and a "hey" before it) is in the last 1.3 s
_NAME_AGAIN = _frames(1.0)  # one "Emporio" counts once
_MEMORY = _frames(7.0)  # recent sound, for "what time is it, Emporio?"
_SOUND_EVERY = _frames(4.0)
_GAP = _frames(0.45)  # a pause this long separates sentences

# When you've stopped talking.
_START_WRITING = _frames(0.24)  # quiet for this long: start turning it into text already
_END_SURE = _frames(0.36)  # a question, or a command he knows: answer now
_END = _frames(0.6)  # anything else
_END_UNFINISHED = _frames(1.6)  # it stopped midway ("open the..."): the rest is coming
_ALONE = _frames(0.8)  # nothing after his name: just "Emporio"
_MAX_S = 15.0
_CHECK_AFTER = _frames(0.24)  # not sure: let the word finish, then read it
_CHECK = -1  # a recording to look for his name in, not a finished sentence
# After just "Emporio" he waits this long for you to think and ask.
_NAME_WAIT_S = 15.0
_NAME_WAIT_MUSIC_S = 8.0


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


# Short answers that count without his name, right after he asked "Send it?".
_ANSWERS = {
    "yes", "yeah", "yep", "yup", "sure", "ok", "okay", "send", "go", "do", "no", "nope", "nah",
    "cancel", "stop", "don't", "wait", "si", "vale", "dale", "claro", "envialo", "mandalo", "cancela",
}


def _name_ratio(word: str) -> float:
    word = _normalize(word).replace(" ", "").strip("'")
    for heard, sound in (("np", "mp"), ("nf", "mp"), ("ll", "li")):  # "en Forio", "en pollo"
        word = word.replace(heard, sound)
    names = [_normalize(settings.assistant_name).strip()] + [_normalize(w).strip() for w in settings.wake_words]
    return max((difflib.SequenceMatcher(None, word, n).ratio() for n in names), default=0.0) if word else 0.0


def fix_name(text: str) -> tuple[str, bool]:
    """The detector heard his name, so the closest thing to it in the text is his name,
    however it was spelled ("Emporia", "Imporio", "In porio"). Returns (text, found)."""
    words = text.split()
    best, at, size = 0.0, 0, 1
    for i in range(len(words)):
        for n in (1, 2):
            if i + n > len(words):
                break
            r = _name_ratio("".join(words[i:i + n])) - (0.02 if n == 2 else 0.0)
            if r > best:
                best, at, size = r, i, n
    if best < 0.65:
        return text, False
    old = " ".join(words[at:at + size])
    end = re.search(r"[^\w']*$", old).group(0)
    words[at:at + size] = [settings.assistant_name + end]
    return " ".join(words), True


@dataclass
class _Capture:
    """What you're saying to him right now."""

    audio: list[np.ndarray]
    kind: str  # "name": his name is in it; "question": right after just his name; "reply"
    score: float
    music: bool  # there's a song in it
    noisy: bool  # hard to make out: the AI should listen to the recording too
    floor: float  # a sound counts as you only above this level
    began: int  # frame number
    quiet: int = 0  # frames of silence since you last spoke
    voiced: int = 0  # frames of speech after his name
    run: int = 0
    version: int = 0  # goes up when you say more, so old text isn't used
    asked: int = -1  # version sent to be turned into text
    text: str | None = None
    text_version: int = -1
    language: str | None = None
    took: float = 0.0
    lead: int = 0  # samples before the moment his name was heard
    check: str | None = None  # not sure it was his name: what the words say
    wait: int = 0  # "question"/"reply": give up after this many frames without speech
    lock: threading.Lock = field(default_factory=threading.Lock)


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
        on_interrupt: Callable[[], None] | None = None,
        saying_name: Callable[[], bool] | None = None,
        on_sound: Callable[[], None] | None = None,
    ):
        """on_heard(text, language, audio, accurate): something said to him.
        on_state('listening'|'hearing'|'muted')."""
        self.on_heard = on_heard
        self.on_state = on_state
        # macOS gives an app pure digital silence (not an error) when it has no
        # microphone permission, so watch for that and tell the user how to fix it.
        self.on_mic_blocked = on_mic_blocked
        # His name was heard: get the AI and the voice ready while you're still asking.
        self.on_speech_begin = on_speech_begin
        # Only his name was said ("Emporio." ... pause ... question).
        self.on_name_only = on_name_only
        self.music_on = music_on
        # His name was heard: the music goes down, the screen wakes up.
        self.on_wake = on_wake
        # It turned out not to be for him: the music comes back.
        self.on_ignored = on_ignored
        # You called him while he was talking: he stops and listens.
        self.on_interrupt = on_interrupt
        # True while he is saying his own name out loud (that mustn't wake him).
        self.saying_name = saying_name
        # There's sound in the room (now and then): time to check whether music is playing.
        self.on_sound = on_sound
        self._sound_at = -10**9

        self.muted = False
        self.ready = threading.Event()
        self.error: str | None = None
        self.talking = False  # you're in the middle of telling him something
        self.last_voice_at = 0.0
        self.last_transcribe_s = 0.0
        self.mic_blocked = False
        self._zero_frames = 0
        self._sound: queue.Queue[tuple[np.ndarray, float]] = queue.Queue(maxsize=2000)
        self._todo: queue.Queue[tuple[_Capture, int, np.ndarray]] = queue.Queue()
        self._stop = threading.Event()
        self._paused = threading.Event()  # set while he's thinking or talking
        self._open_reply = 0.0  # seconds to listen for a short answer without his name
        self._engine: Any = None
        self._wake: Any = None
        self._remover: Any = None  # takes the Mac's own sound out of the microphone's
        self._vad: Any = None
        self._cap: _Capture | None = None
        self._n = 0  # frames heard so far
        self._memory: deque[tuple[np.ndarray, float, bool]] = deque(maxlen=_MEMORY)
        self._room = 0.004  # the room's background level
        self._name_at = -10**9
        self._maybe: tuple[int, float] | None = None

    # ------------------------------------------------------------ control

    def pause(self) -> None:
        """He's thinking or talking: only his name (to interrupt him) counts now."""
        self._paused.set()

    def resume(self, follow_up: bool = True, reply_seconds: float = 0.0) -> None:
        """He's done. reply_seconds: he asked you something, so a short answer counts
        without his name."""
        seconds = max(reply_seconds, settings.follow_up_seconds) if follow_up else 0.0
        self._open_reply = seconds
        self._paused.clear()

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        self.on_state("muted" if muted else "listening")

    def stop(self) -> None:
        self._stop.set()
        if self._remover is not None:
            self._remover.stop()

    # ------------------------------------------------------------- engine

    def start(self) -> None:
        threading.Thread(target=self._run, name="ears", daemon=True).start()

    def _load(self) -> None:
        from . import speech, wake

        self._wake = wake.WakeWord()
        self._vad = wake.SpeechDetector()
        if settings.cancel_music:
            from .echo import SongRemover

            remover = SongRemover()
            if remover.start():
                self._remover = remover
        self._engine = speech.load()
        if not self._engine.accurate:
            speech.upgrade_later(lambda engine: setattr(self, "_engine", engine))

    def _callback(self, indata, frames, time_info, status) -> None:  # audio thread
        if self.muted:
            return
        now = time.monotonic()
        when = time_info.inputBufferAdcTime  # the same clock, on a Mac
        if not now - 5 < when <= now:
            when = now - frames / SAMPLE_RATE
        try:
            self._sound.put_nowait((indata[:, 0].copy(), when))
        except queue.Full:
            pass

    def _run(self) -> None:
        try:
            import sounddevice as sd

            self._load()
            device = settings.mic_device or None
            if device and device.isdigit():
                device = int(device)
            stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                    blocksize=FRAME, device=device, callback=self._callback)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            log.exception("Microphone or speech model failed to start")
            self.ready.set()
            return
        threading.Thread(target=self._write_loop, name="words", daemon=True).start()
        with stream:
            self.ready.set()
            self.on_state("listening")
            while not self._stop.is_set():
                try:
                    frame, when = self._sound.get(timeout=0.5)
                except queue.Empty:
                    if self.muted and self._cap is not None:
                        self._drop("muted")
                    continue
                try:
                    self.hear(self._without_song(frame, when))
                except Exception:
                    log.exception("Listening hiccup")
                    self._cap = None

    # ---------------------------------------------------------- listening

    def _without_song(self, frame: np.ndarray, when: float) -> np.ndarray:
        if self._remover is None:
            return frame
        try:
            # Never fall behind: with sound piling up, don't wait for the song.
            return self._remover.clean(frame, when, 0.1 if self._sound.qsize() < 6 else 0.0)
        except Exception:
            log.exception("Can't take the Mac's own sound out; listening without that")
            remover, self._remover = self._remover, None
            remover.stop()
            return frame

    def hear(self, frame: np.ndarray) -> None:
        """One 30 ms piece of sound."""
        self._n += 1
        self._watch_for_blocked_mic(frame)
        level = float(np.sqrt(np.mean(frame**2)) + 1e-9)
        voice = self._vad.feed(frame) > 0.45 and level > max(0.0025, self._room * 1.4)
        if not voice:
            self._room = 0.98 * self._room + 0.02 * min(level, self._room * 4)
        elif self.on_sound and self._n - self._sound_at > _SOUND_EVERY:
            self._sound_at = self._n
            self._call(self.on_sound)
        self._memory.append((frame, level, voice))

        score = self._wake.feed(frame)
        if score is not None and self._heard_name(score):
            self._name(score)
        if self._cap is not None:
            self._follow(frame, level)
        elif self._open_reply and not self._paused.is_set():
            seconds, self._open_reply = self._open_reply, 0.0
            self._cap = _Capture([], "reply", 1.0, self._music(), self._music(), self._floor(), self._n,
                                 wait=_frames(seconds))
            self._vad.reset()

    def _heard_name(self, score: float) -> bool:
        cap = self._cap
        if cap is not None and cap.score < _NAME_SURE <= score:
            log.info("Heard his name (%.2f)", score)  # a moment ago it was only a maybe
            cap.score = score
            self._woken()
            return False
        if cap is not None and cap.kind == "name" and self._n - cap.began < _NAME_AGAIN:
            if cap.score >= _NAME_SURE:
                cap.score = max(cap.score, score)
            return False
        if score < _NAME_MAYBE or self._n - self._name_at < _NAME_AGAIN:
            return False
        if self._paused.is_set():
            # With the Mac's own sound taken out, his voice is hardly there either.
            if score < (_NAME_SURE if self._song_gone() else _NAME_OVER_HIMSELF):
                return False
            if self.saying_name is not None and self.saying_name():
                return False
        return True

    def _song_gone(self) -> bool:
        """The Mac is playing something, but it has been taken out of what he hears."""
        return self._remover is not None and self._remover.song_gone

    def _music(self) -> bool:
        """Is there a song in what he hears?"""
        if self._song_gone():
            return False
        try:
            return bool(self.music_on and self.music_on())
        except Exception:
            return False

    def _floor(self, name: bool = False) -> float:
        """How loud a sound must be to count as you talking to him.

        Songs have voices in them too. Over music you're the one near the microphone, and
        the song goes down as soon as he hears his name: what's left of it is far quieter
        than you were, saying it."""
        quiet = max(0.0025, self._room * 1.4)
        if not name:
            return quiet
        said, behind = self._loudness()
        if self._music():
            return max(quiet, 0.25 * said)
        # Sound he can't turn down (a video, the TV): you have to be above it.
        return max(quiet, min(behind * 1.2, 0.5 * said))

    def _loudness(self) -> tuple[float, float]:
        """How loud his name just was, and what was behind it before that."""
        levels = [lv for _, lv, _ in self._memory]
        before = levels[:-_NAME_BACK]
        return float(np.percentile(levels[-_NAME_BACK:], 85)), float(np.median(before)) if len(before) > 20 else 0.0

    def _name(self, score: float) -> None:
        self._name_at = self._n
        old = self._cap
        if old is not None and old.kind != "reply" and old.voiced > _frames(0.3) and old.quiet < _END:
            return  # "...Emporio" in the middle of what you're already telling him
        sure = score >= _NAME_SURE
        log.info("Heard his name (%.2f%s)", score, "" if sure else ", checking the words")
        if self._paused.is_set() and self.on_interrupt:
            self._call(self.on_interrupt)
        music = self._music()
        frames = [f for f, _, _ in self._memory]
        start = max(0, len(frames) - _NAME_BACK)
        if not music:
            start = min(start, self._sentence_start())
        said, behind = self._loudness()
        # Even with the song taken out, a very loud one leaves something behind.
        noisy = music or (self._song_gone() and said < 4 * behind)
        self._cap = _Capture(frames[start:-1], "name", score, music, noisy, self._floor(name=True), self._n)
        self._cap.lead = sum(map(len, self._cap.audio))
        self.talking = True
        self.last_voice_at = time.time()
        if self.on_speech_begin:
            self._call(self.on_speech_begin)
        if sure:
            self._woken()

    def _woken(self) -> None:
        self.on_state("hearing")
        if self.on_wake:
            self._call(self.on_wake)

    def _sentence_start(self) -> int:
        """Where the sentence his name ended began ("what time is it, Emporio?")."""
        gap, voices = 0, [v for _, _, v in self._memory]
        for i in range(len(voices) - 1, -1, -1):
            gap = 0 if voices[i] else gap + 1
            if gap >= _GAP:
                return min(len(voices) - 1, i + _GAP - 3)
        return 0

    def _follow(self, frame: np.ndarray, level: float) -> None:
        """You're (maybe) talking to him: notice when you've finished."""
        cap = self._cap
        cap.audio.append(frame)
        # Over a song the voice detector gets confused, but there the level says it all.
        if level > cap.floor and (cap.music or self._vad.prob > 0.4):
            cap.run += 1
            if cap.run >= 3:  # 90 ms: a voice, not a click
                if cap.voiced == 0 and cap.kind != "name":
                    self.talking = True
                    cap.audio = [f for f, _, _ in list(self._memory)[-_frames(0.5):]]
                    self._woken()
                cap.voiced += 1
                if cap.quiet and len(cap.audio) < _frames(_MAX_S):
                    cap.version += 1
                cap.quiet = 0
                self.last_voice_at = time.time()
        else:
            cap.run = 0
            cap.quiet += 1

        if cap.score < _NAME_SURE and self._n - cap.began == _CHECK_AFTER:
            self._write(cap, _CHECK, np.concatenate(cap.audio))
        if cap.check is not None and cap.score < _NAME_SURE:
            text, cap.check = cap.check, None
            if not fix_name(text)[1]:
                self._name_at = -10**9  # the next one may be real
                self._drop(f"no name in {text!r}")
                return
            cap.score = 1.0  # the words agree: it was his name
            self._woken()
        if cap.kind != "name" and not cap.voiced:
            if self._n - cap.began >= cap.wait:
                self._drop("no question came")
            return
        if cap.quiet >= _START_WRITING and cap.asked != cap.version:
            cap.asked = cap.version
            self._write(cap, cap.version, np.concatenate(cap.audio))
        if len(cap.audio) >= _frames(_MAX_S) and cap.asked != cap.version:
            cap.asked = cap.version
            self._write(cap, cap.version, np.concatenate(cap.audio))
        with cap.lock:
            done = cap.text is not None and cap.text_version == cap.version
        if done:
            self._decide(cap)

    def _write(self, cap: _Capture, version: int, audio: np.ndarray) -> None:
        self._todo.put((cap, version, audio))

    def _write_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.write_next(timeout=0.5)
            except queue.Empty:
                continue

    def write_next(self, timeout: float | None = None) -> None:
        cap, version, audio = self._todo.get(timeout=timeout)
        if cap is not self._cap or version not in (cap.version, _CHECK):
            return  # you've said more since: that version is on its way
        started = time.time()
        try:
            text, language = self._engine.transcribe(clean_audio(audio))
            rest = audio[cap.lead:]
            if not text and cap.kind == "name" and len(rest) > SAMPLE_RATE // 2 and cap.voiced > 8:
                # The loud song around his name drowned everything: read only what came
                # after it, when the song was already down.
                text, language = self._engine.transcribe(clean_audio(rest))
                text = text and f"{settings.assistant_name}, {text}"
        except Exception:
            log.exception("Transcription failed")
            text, language = "", None
        took = time.time() - started
        log.info("Wrote down %.1fs of speech in %.2fs", len(audio) / SAMPLE_RATE, took)
        if version == _CHECK:
            cap.check = text
            return
        with cap.lock:
            cap.text, cap.language, cap.took, cap.text_version = text, language, took, version

    def _decide(self, cap: _Capture) -> None:
        """The text so far is ready: is it for him, and have you finished?"""
        text, named = cap.text, True
        if cap.kind == "name":
            if cap.score < _NAME_SURE:
                return  # still checking
            text, named = fix_name(text)
            if not named and cap.score < _NAME_CERTAIN and len(_normalize(text).split()) > 1:
                self._drop(f"no name in {text!r}")  # a song after all
                return
            if named:
                text = from_the_name(text, settings.wake_words)
            if _just_the_name(text) or (not named and not cap.voiced):
                if cap.quiet >= _ALONE:
                    self._only_name(cap)
                return
        elif len(_normalize(text).strip()) < 2:
            if cap.quiet >= _END:
                self._drop("nothing said")
            return
        if cap.kind == "reply" and not self._good_reply(text):
            if cap.quiet >= _END:
                self._drop(f"not an answer: {text!r}")
            return
        full = len(cap.audio) >= _frames(_MAX_S)
        if not full and cap.quiet < self._patience(text):
            return
        self._deliver(cap, text)

    @staticmethod
    def _patience(text: str) -> int:
        from .quick import match

        if _looks_unfinished(text):
            return _END_UNFINISHED
        if text.rstrip().endswith("?") or match(text):
            return _END_SURE
        return _END

    @staticmethod
    def _good_reply(text: str) -> bool:
        """With FOLLOW_UP_SECONDS on, anything counts. Otherwise only yes, no and the like."""
        if settings.follow_up_seconds > 0:
            return True
        words = _normalize(text).split()
        return 0 < len(words) <= 6 and bool(_ANSWERS & set(words))

    def _only_name(self, cap: _Capture) -> None:
        log.info("Just his name; waiting for the question")
        wait = _NAME_WAIT_MUSIC_S if cap.music else _NAME_WAIT_S
        self._cap = _Capture([], "question", 1.0, cap.music, cap.noisy, cap.floor, self._n, wait=_frames(wait))
        self.talking = False
        if self.on_name_only:
            self._call(self.on_name_only)

    def _deliver(self, cap: _Capture, text: str) -> None:
        self._cap = None
        self.talking = False
        self.last_transcribe_s = cap.took
        log.info("Heard (to me): %s", text)
        # The recording goes along: the AI listens to it when a song was in the way, or when
        # the text comes from the small model.
        self.on_heard(text, cap.language, clean_audio(np.concatenate(cap.audio)),
                      bool(getattr(self._engine, "accurate", False)) and not cap.noisy)

    def _drop(self, why: str) -> None:
        log.info("Not for him: %s", why)
        self._cap = None
        self.talking = False
        if self.on_ignored:
            self._call(self.on_ignored)
        if not self._paused.is_set() and not self.muted:
            self.on_state("listening")

    @staticmethod
    def _call(hook: Callable[[], None]) -> None:
        try:
            hook()
        except Exception:
            log.debug("listening hook failed", exc_info=True)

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
