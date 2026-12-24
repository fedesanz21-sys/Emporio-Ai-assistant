"""Ties ears, brain, voice and the UI together."""

from __future__ import annotations

import asyncio
import json
import logging
import queue
import random
import sys
import threading
import time
from datetime import datetime
from typing import Any

from . import bus
from . import google_services as google
from . import weather
from .config import settings

log = logging.getLogger("emporio.core")

_WIDGET_REFRESH_S = 5 * 60
_WEATHER_REFRESH_S = 20 * 60
THEMES = ("music", "midnight", "silver", "space")
_THEMES_VERSION = 2  # 2: Music became the default look
# The Spotify app on this Mac answers right away, so ask it often. Spotify's website is asked less.
_MUSIC_POLL_S = 0.8
_MUSIC_POLL_WEB_S = 2.0

# Startup lines by time of day. {u} is the user's name.
_GREETINGS = {
    "morning": [
        "Morning, {u}. Emporio's online and ready.",
        "Good morning, {u}. Let's make today count.",
        "Rise and shine, {u}. I'm up and running.",
    ],
    "afternoon": [
        "Good afternoon, {u}. Emporio's online.",
        "Yo {u}, I'm up. What are we getting into?",
        "Afternoon, {u}. Systems are good, ready when you are.",
    ],
    "evening": [
        "Good evening, {u}. Emporio's online.",
        "Evening, {u}. Everything's running smooth.",
        "Hey {u}, I'm back up. Let's wrap the day strong.",
    ],
    "night": [
        "Hey {u}, how you doing? Ready for some late-night missions?",
        "Night shift, {u}? I'm online.",
        "Up late, {u}? Emporio's here with you.",
    ],
}


def day_part(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 19:
        return "afternoon"
    if 19 <= hour < 23:
        return "evening"
    return "night"
_HISTORY = 30


def _accepts(fn: Any, name: str) -> bool:
    import inspect

    try:
        return name in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


class Emporio:
    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[Any] = set()
        self.state = "starting"
        self.history: list[dict[str, Any]] = []
        self.widgets: dict[str, Any] = {}
        self.health: dict[str, Any] = {}
        self._jobs: queue.Queue[tuple[str, str, str | None, Any]] = queue.Queue()
        self._refresh_now = threading.Event()
        self.theme = self._load_theme()
        self.weather: dict[str, Any] = {}
        self.panel: dict[str, Any] | None = None
        # The Music theme's song: only looked up while that theme is on.
        self.music: dict[str, Any] = {"track": None, "lyrics": None, "next": None}
        self._music_on = threading.Event()
        self._music_lock = threading.Lock()
        if self.theme == "music":
            self._music_on.set()
        bus.connect(self._from_tools)

        from .duck import Ducker
        from .voice import Voice

        self.voice = Voice()
        self.brain = None
        self.ears = None
        self._saying: list[str] = []  # what he's saying right now
        self._cancelled = threading.Event()  # you called him again: drop this answer
        # Turns Spotify / Music down while he listens and answers.
        self.ducker = Ducker(busy=self._busy, answering=self._answering)

    # ------------------------------------------------------------- startup

    def start(self) -> None:
        from . import leo
        from .voice import voice_name

        leo.get_ready(then=self._prepare_lines)
        self.health = {
            "claude": bool(settings.active_brain),
            "brain": settings.active_brain,
            "google": google.is_connected(),
            "voice": voice_name(),
            "mic": "starting",
        }
        try:
            from .brain import brain_label, make_brain

            self.brain = make_brain(on_tool=self._on_tool)
            log.info("Brain: %s", brain_label())
        except Exception as exc:
            log.exception("Brain failed to start")
            self.health["claude"] = False
            self.health["claude_error"] = str(exc)

        threading.Thread(target=self._worker, name="worker", daemon=True).start()
        threading.Thread(target=self._widget_loop, name="widgets", daemon=True).start()
        threading.Thread(target=self._weather_loop, name="weather", daemon=True).start()
        threading.Thread(target=self._music_loop, name="music", daemon=True).start()
        threading.Thread(target=self._start_ears, name="ears-boot", daemon=True).start()

    def _start_ears(self) -> None:
        from .ears import Ears

        self.ducker.recover()
        self.ears = Ears(
            on_heard=self._on_heard,
            on_state=self._set_state_from_ears,
            on_mic_blocked=self._mic_blocked,
            on_speech_begin=self._warm_brain,
            on_name_only=self._name_only,
            music_on=self.ducker.music_on,
            on_wake=self._woken,
            on_ignored=self.ducker.release,
            on_interrupt=self._interrupted,
            saying_name=self._saying_name,
            on_sound=self.ducker.refresh_soon,
        )
        self.ears.start()
        self.ears.ready.wait(timeout=600)
        if self.ears.error:
            self.health["mic"] = "error"
            self.health["mic_error"] = self.ears.error
            self._set_state("idle")
        else:
            self.health["mic"] = "on"
        self.broadcast({"type": "health", "health": self.health})
        if settings.startup_greeting:
            self.submit(self._startup_line(), kind="say")
        threading.Thread(target=self._warm_voice, name="voice-warmup", daemon=True).start()

    def _warm_voice(self) -> None:
        from . import leo

        time.sleep(8)  # after the hello, so it doesn't slow that down
        if not leo.wanted():  # Leo prepares them himself, once he's loaded
            self._prepare_lines(wait=0)

    def _prepare_lines(self, wait: float = 15) -> None:
        from .quick import common_lines
        from .voice import warm_up

        time.sleep(wait)
        warm_up(common_lines())

    def _mic_blocked(self, blocked: bool) -> None:
        if blocked:
            if sys.platform == "darwin":
                hint = ("I can't hear anything. Allow the microphone: System Settings, "
                        "Privacy & Security, Microphone, turn on Terminal, then restart me.")
            else:
                hint = "I can't hear anything. Check that the microphone is on and allowed."
            self.health["mic"] = "error"
            self.health["mic_error"] = hint
            self.broadcast({"type": "notice", "text": hint})
        else:
            self.health["mic"] = "on"
            self.health.pop("mic_error", None)
        self.broadcast({"type": "health", "health": self.health})

    def _startup_line(self) -> str:
        if not self.health.get("claude"):
            return f"Hey {settings.user_name}. I'm online, but I still need my AI key to think. Put a free Gemini key in the settings file."
        lines = _GREETINGS[day_part(datetime.now().hour)]
        return random.choice(lines).format(u=settings.user_name)

    # --------------------------------------------------------------- theme

    def _load_theme(self) -> str:
        """The look you left on. Music is the default, and everyone starts on it once
        after the update that made it so."""
        try:
            saved = json.loads(settings.ui_state_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return THEMES[0]
        if not isinstance(saved, dict) or saved.get("version") != _THEMES_VERSION:
            return THEMES[0]
        return saved["theme"] if saved.get("theme") in THEMES else THEMES[0]

    def set_theme(self, theme: str) -> None:
        if theme not in THEMES:
            return
        self.theme = theme
        settings.ui_state_file.write_text(json.dumps({"theme": theme, "version": _THEMES_VERSION}), encoding="utf-8")
        if theme == "music":
            self._music_on.set()
        else:
            self._music_on.clear()
        self.broadcast({"type": "theme", "theme": theme})

    # --------------------------------------------------------------- music

    def _music_loop(self) -> None:
        from . import music

        while True:
            self._music_on.wait()
            try:
                with self._music_lock:
                    self._music_tick(music)
            except Exception:
                log.exception("Now playing check failed")
            time.sleep(self._music_wait())

    def _music_wait(self) -> float:
        """How long until the next look: sooner when the song is about to end."""
        track = self.music.get("track") or {}
        wait = _MUSIC_POLL_S if track.get("local") else _MUSIC_POLL_WEB_S
        if track.get("playing") and track.get("duration_ms"):
            left = (track["duration_ms"] - self._expected_ms(track)) / 1000
            if left > 0:
                wait = min(wait, left + 0.15)
        return max(0.2, wait)

    @staticmethod
    def _with_art(track: dict[str, Any]) -> dict[str, Any]:
        track["art"] = f"/music/art?v={abs(hash(track['art_url'])) % 10**9}" if track.get("art_url") else ""
        return track

    def _music_tick(self, music: Any) -> None:
        track = music.now_playing()
        if track:
            self._with_art(track)
            track["_at"] = time.monotonic()
        old = self.music.get("track")
        changed = (old or {}).get("id") != (track or {}).get("id")
        if changed:
            self.music = {"track": track, "lyrics": None, "next": None}
            self.broadcast({"type": "music", "track": track, "lyrics": None, "next": None})
            if track:
                # The lyrics come from the internet: don't hold up the next song for them.
                threading.Thread(target=self._music_extras, args=(music, track),
                                 name="music-extras", daemon=True).start()
            return
        if track and old and (track["playing"] != old["playing"]
                              or abs(track["position_ms"] - self._expected_ms(old)) > 1500):
            # Paused, played or skipped ahead: tell the page so the lyrics stay in time.
            self.broadcast({"type": "music", "track": track})
        if track:
            self.music["track"] = track

    def _music_extras(self, music: Any, track: dict[str, Any]) -> None:
        """This song's lyrics, then the next song's cover and lyrics."""
        found = music.lyrics(track)
        if (self.music.get("track") or {}).get("id") != track["id"]:
            return  # already on another song
        self.music["lyrics"] = found
        self.broadcast({"type": "music", "lyrics": found})
        self._music_prepare_next(music, track["id"])

    def _music_prepare_next(self, music: Any, playing_id: str) -> None:
        """Get the next song's cover and lyrics ready, so the change is instant."""
        try:
            track = music.up_next()
            if not track or track["id"] == playing_id:
                return
            music.cover_bytes(track.get("art_url", ""))
            if (self.music.get("track") or {}).get("id") != playing_id:
                return
            self.music["next"] = self._with_art(track)
            self.broadcast({"type": "music", "next": track})
            music.lyrics(track)
        except Exception:
            log.debug("Couldn't prepare the next song", exc_info=True)

    def _music_control(self, msg: dict[str, Any]) -> None:
        from . import music

        action = str(msg.get("action", ""))
        try:
            position = int(msg.get("position_ms") or 0)
        except (TypeError, ValueError):
            position = 0
        playing = bool((self.music.get("track") or {}).get("playing", True))
        if not music.control(action, position, playing):
            self.broadcast({"type": "notice", "text": "Couldn't control Spotify. Is the Spotify app open?"})
            return
        # Show the new song or moment as soon as Spotify has it, instead of at the next check.
        before = (self.music.get("track") or {}).get("id")
        skipping = action in ("next", "previous")
        try:
            for wait in (0.12, 0.15, 0.2, 0.3, 0.5) if skipping else (0.25,):
                time.sleep(wait)
                with self._music_lock:
                    self._music_tick(music)
                if (self.music.get("track") or {}).get("id") != before:
                    break
            else:
                if skipping:  # the page may already show the next song: put it right
                    self.broadcast({"type": "music", **self.music})
        except Exception:
            log.exception("Now playing check after a control failed")

    @staticmethod
    def _expected_ms(old: dict[str, Any]) -> float:
        if not old.get("playing"):
            return old["position_ms"]
        return old["position_ms"] + (time.monotonic() - old.get("_at", time.monotonic())) * 1000

    def music_art(self, version: str = "") -> tuple[bytes, str] | None:
        """The cover of the song playing now, or of the one after it."""
        from . import music

        track, following = self.music.get("track") or {}, self.music.get("next") or {}
        if version and following.get("art", "").endswith(f"?v={version}"):
            track = following
        return music.cover_bytes(track.get("art_url", "")) if track.get("art_url") else None

    def _from_tools(self, payload: dict[str, Any]) -> None:
        if payload.get("type") == "theme":
            self.set_theme(payload.get("theme", ""))
            return
        if payload.get("type") == "panel":
            self.panel = payload if payload.get("panel") else None
        if payload.get("type") == "open_gmail":
            self.open_gmail()
            return
        if payload.get("type") == "classroom_checked":
            self._classroom_checked(payload)
            return
        if payload.get("type") == "google_connected":
            self._refresh_now.set()
            if payload.get("school"):
                self._alert(f"Done, {settings.user_name}. I'll read Classroom from your school account now.")
            else:
                self._alert(f"Done, {settings.user_name}. Gmail and Classroom are connected.")
            return
        if payload.get("type") == "google_connect_failed":
            self._alert(f"The Google sign-in didn't finish. {payload.get('error', '')}".strip())
            return
        if payload.get("type") == "projects_changed":
            if self.panel and self.panel.get("panel") == "projects":
                self.panel = {"type": "panel", "panel": "projects", "data": payload["data"]}
                self.broadcast(self.panel)
            return
        self.broadcast(payload)

    # --------------------------------------------------------------- input

    def submit(self, text: str, kind: str = "ask", language: str | None = None, audio: Any = None) -> None:
        """kind 'ask' sends to the brain; 'say' just speaks the text."""
        if kind == "ask":
            google.note_user_turn()  # lets a waiting email be sent once you say so
        self._jobs.put((kind, text, language, audio))

    def _woken(self) -> None:
        """His name was heard: turn the music down, and tell the screen."""
        self.ducker.duck_soon()
        self._called()

    def _called(self) -> None:
        """You called him: the screen leaves the Music screensaver (unless it's pinned)."""
        self.broadcast({"type": "called"})

    def _on_heard(self, text: str, language: str | None = None, audio: Any = None,
                  accurate: bool = False) -> None:
        # The AI gets the recording only when the text might be wrong: it answers sooner
        # without it.
        self.submit(text, language=language, audio=None if accurate else audio)

    def _interrupted(self) -> None:
        """You said his name while he was thinking or talking: he stops, and listens."""
        log.info("Interrupted")
        while True:  # and forgets what he was still going to say
            try:
                self._jobs.get_nowait()
            except queue.Empty:
                break
        self._cancelled.set()
        self.voice.stop()
        self._set_state("hearing")

    def _busy(self) -> bool:
        """You're talking, or he's still working on or saying an answer."""
        return bool((self.ears and self.ears.talking) or self._answering())

    def _answering(self) -> bool:
        """He's working on or saying an answer."""
        return self.state in {"thinking", "speaking"} or not self._jobs.empty()

    def _name_only(self) -> None:
        """He heard just his name: a short "yes?" sound, then he waits for the question."""
        from .voice import chime

        if settings.ack_sound:
            chime()
        self._called()
        self.ducker.duck_soon()
        # No question after all: the music comes back soon. He keeps listening for the
        # question, and turns it down again the moment you start asking.
        self.ducker.release(after=settings.follow_up_seconds)
        self._set_state("listening")

    def _warm_brain(self) -> None:
        """You started talking: get the AI connection and the voice ready meanwhile."""
        if self.brain is not None and hasattr(self.brain, "warm"):
            self.brain.warm()
        self.ducker.refresh_soon()  # is music playing? (so his name can turn it down)
        from .voice import warm_voice

        warm_voice()

    def _on_tool(self, name: str, args: dict[str, Any]) -> None:
        self.broadcast({"type": "tool", "name": name, "args": args})
        if name in {"check_email", "read_email", "check_homework", "class_posts"}:
            self._refresh_now.set()
        if name in {"check_email", "read_email"}:
            # Anything about email: the big Gmail view opens, like the investments page.
            self.open_gmail(quiet_if_open=True)

    # ------------------------------------------------------------- Gmail view

    def open_gmail(self, quiet_if_open: bool = False) -> None:
        """Show the big Gmail view (important and other emails) over the screen."""
        if quiet_if_open and self.panel and self.panel.get("panel") == "gmail":
            return

        def load() -> None:
            self._from_tools({"type": "panel", "panel": "gmail", "data": {"loading": True}})
            try:
                data = google.gmail_overview()
            except Exception as exc:
                data = {"error": google.friendly_error(exc)}
            if self.panel and self.panel.get("panel") == "gmail":  # still open
                self._from_tools({"type": "panel", "panel": "gmail", "data": data})

        threading.Thread(target=load, name="gmail-view", daemon=True).start()

    def _send_email_body(self, message_id: str) -> None:
        try:
            data = google.read_email(message_id)
        except Exception as exc:
            data = {"error": google.friendly_error(exc)}
        self.broadcast({"type": "email_body", "id": message_id, "email": data})

    # -------------------------------------------------------------- worker

    def _worker(self) -> None:
        while True:
            kind, text, language, audio = self._jobs.get()
            self._cancelled.clear()
            try:
                self._handle(kind, text, language, audio)
            except Exception:
                log.exception("Failed handling %r", text)
            finally:
                if self.ears:
                    self.ears.resume(follow_up=kind == "ask", reply_seconds=self._waiting_for_yes())
                if not (self.ears and (self.ears.muted or self.ears.talking)):
                    self._set_state("listening" if self.health.get("mic") == "on" else "idle")
                if not self._cancelled.is_set():
                    self.ducker.release(after=1.0)

    def _saying_name(self) -> bool:
        """His own "Emporio" out of the speakers mustn't interrupt him."""
        from .ears import find_wake

        return self.state == "speaking" and find_wake(" ".join(self._saying), settings.wake_words)

    @staticmethod
    def _waiting_for_yes() -> float:
        """He has just asked "Send it?" about an email: a yes or no counts without his name."""
        return 8.0 if (google.current_draft() or {}).get("status") == "draft" else 0.0

    def _handle(self, kind: str, text: str, language: str | None = None, audio: Any = None) -> None:
        if self.ears:
            self.ears.pause()
        started = time.time()
        if kind == "ask":
            self._add_history("user", text)
            reply = self._quick(text, language)
            if reply is not None:
                log.info("Instant command handled in %.2fs", time.time() - started)
            elif not self.brain:
                reply = "I can't think yet: my AI key is missing. Put a free Gemini key in the settings file and restart me."
            elif getattr(self.brain, "streams", False):
                self._answer_streaming(text, language, audio, started)
                return
            else:
                self._set_state("thinking")
                reply = self.brain.respond(text, language, audio)
                log.info("AI answered in %.2fs", time.time() - started)
        else:
            reply = text
        self._add_history("assistant", reply)
        self._saying = [reply]
        self._set_state("speaking")
        try:
            self.voice.speak(reply, on_start=self._on_speech_start)
        except Exception:
            log.exception("Speaking failed")
            self.broadcast({"type": "notice", "text": "Voice output failed. Check the speakers."})

    def _answer_streaming(self, text: str, language: str | None, audio: Any, started: float) -> None:
        """Ask the AI and start talking as soon as its first sentence is written."""
        from .voice import TextStream, chime

        if settings.ack_sound:
            chime()  # instant "got it" while the AI thinks
        self._set_state("thinking")
        first = {"done": False}

        marks = {"text": 0.0}
        voice_end = self.ears.last_voice_at if self.ears else 0.0
        transcribe = self.ears.last_transcribe_s if self.ears else 0.0

        def on_start(env: list[float], seconds: float) -> None:
            if not first["done"]:
                first["done"] = True
                now = time.time()
                log.info("Started talking %.2fs after you finished", now - started)
                if voice_end and started - voice_end < 30:
                    first_text = (marks["text"] - started) if marks["text"] else 0.0
                    log.info(
                        "SPEED: total %.2fs from your last word to his voice = waiting for you to "
                        "finish %.2fs + transcribe %.2fs + AI first words %.2fs + voice %.2fs",
                        now - voice_end, max(0.0, started - voice_end - transcribe), transcribe,
                        first_text, (now - marks["text"]) if marks["text"] else 0.0,
                    )
                self._set_state("speaking")
            self._on_speech_start(env, seconds)

        # With a known language, use it; otherwise the voice follows the reply itself.
        spanish = True if language == "es" else (False if language == "en" else None)
        speaker = self.voice.stream(on_start=on_start, spanish=spanish)
        self._saying = speaker.spoken
        reply = ""
        try:
            stream = TextStream(speaker.add)

            def feed(delta: str) -> None:
                if not marks["text"] and delta.strip():
                    marks["text"] = time.time()
                stream.feed(delta)

            extra = {k: v for k, v in (("on_heard", self._heard), ("cancelled", self._cancelled.is_set))
                     if _accepts(self.brain.respond, k)}
            reply = self.brain.respond(text, language, audio, on_text=feed, **extra)
            if self._cancelled.is_set():
                return
            stream.close()
            if not marks["text"]:
                marks["text"] = time.time()  # the answer came all at once (after a tool)
            if not speaker.said_anything:
                from .voice import split_sentences

                for sentence in split_sentences(reply):
                    speaker.add(sentence)
            log.info("AI finished in %.2fs", time.time() - started)
        finally:
            shown = " ".join(speaker.spoken) or reply
            if shown:
                self._add_history("assistant", shown)
            speaker.finish()
            if self.voice.failed:
                self.broadcast({"type": "notice", "text": "Voice output failed. Check the speakers."})

    def _heard(self, said: str) -> None:
        """Gemini heard your words better than the quick local guess: fix the chat."""
        for entry in reversed(self.history):
            if entry["role"] == "user":
                if entry["text"] != said:
                    entry["text"] = said
                    self.broadcast({"type": "heard", "text": said})
                break

    def _quick(self, text: str, language: str | None) -> str | None:
        """Do simple commands at once, without the AI. None means: ask the AI."""
        from .quick import match
        from .voice import is_spanish

        found = match(text)
        if not found:
            return None
        spanish = language == "es" or is_spanish(text)
        self._on_tool(found.tool, found.args)
        if found.background:
            def work() -> None:
                try:
                    out = found.run()
                except Exception as exc:
                    out = f"ERROR: {exc}"
                log.info("Instant %s: %s", found.tool, out)
                if found.failed(out) or out.startswith("ERROR") or "isn't" in out or "may be" in out:
                    self.broadcast({"type": "notice", "text": out.replace("ERROR: ", "")})

            threading.Thread(target=work, name="instant", daemon=True).start()
            reply = found.reply(spanish)
        else:
            try:
                out = found.run()
            except Exception:
                log.exception("Instant command failed; asking the AI instead")
                return None
            log.info("Instant %s: %s", found.tool, out)
            if found.failed(out):
                reply = "No hay nada sonando ahora mismo." if spanish else out
            else:
                reply = found.reply(spanish)
        if self.brain and hasattr(self.brain, "note"):
            self.brain.note(text, reply)
        return reply

    def _on_speech_start(self, env: list[float], seconds: float) -> None:
        self.broadcast({"type": "speech", "envelope": env, "rate": 30, "seconds": seconds})

    # ------------------------------------------------------------- widgets

    def _widget_loop(self) -> None:
        while True:
            try:
                self.refresh_widgets()
            except Exception:
                log.exception("Widget refresh failed")
            self._refresh_now.wait(timeout=_WIDGET_REFRESH_S)
            self._refresh_now.clear()
            time.sleep(1)

    def _weather_loop(self) -> None:
        while True:
            try:
                self.weather = weather.forecast(3)
                self.broadcast({"type": "weather", "weather": self.weather})
            except Exception as exc:
                log.warning("Weather failed: %s", exc)
            time.sleep(_WEATHER_REFRESH_S)

    def refresh_widgets(self) -> None:
        from . import classroom_browser

        connected = google.is_connected()
        self.health["google"] = connected
        widgets: dict[str, Any] = {"google": connected, "updated": datetime.now().strftime("%H:%M")}
        alerts: list[str] = []
        if not connected:
            # Classroom read through Chrome works without the Google sign-in.
            if classroom_browser.has_signed_in():
                alerts += self._homework_widget(widgets)
            self.widgets = widgets
            self.broadcast({"type": "widgets", "widgets": widgets})
            for line in alerts:
                self._alert(line, asked=False)
            return
        try:
            today = google.unread_important_today()
            widgets["mail"] = {"today": today["count"], "senders": today["senders"]}
            if settings.announce_email:
                fresh = google.list_emails(
                    "is:unread in:inbox category:primary newer_than:1d -from:classroom.google.com", 10
                )
                alerts += self._new_alerts("mail", fresh["emails"], self._mail_alert)
        except Exception as exc:
            log.warning("Mail widget failed: %s", exc)
            widgets["mail"] = {"error": str(exc)}
        alerts += self._homework_widget(widgets)
        self.widgets = widgets
        self.broadcast({"type": "widgets", "widgets": widgets})
        for line in alerts:
            self._alert(line, asked=False)

    def _homework_widget(self, widgets: dict[str, Any], hw: dict[str, Any] | None = None) -> list[str]:
        """Fill the Classroom card. Returns lines to say about new homework."""
        try:
            hw = hw or google.homework(7)
        except Exception as exc:
            log.warning("Homework widget failed: %s", exc)
            widgets["homework"] = {"error": str(exc),
                                   "needs_sign_in": "sign in" in str(exc).lower()}
            return []
        widgets["homework"] = homework_card(hw)
        if settings.announce_homework:
            return self._new_alerts("homework", hw["due_soon"], self._homework_alert)
        return []

    def _classroom_checked(self, payload: dict[str, Any]) -> None:
        """'Check my Classroom' finished reading it in Chrome."""
        hw = payload.get("homework")
        if hw:
            widgets = dict(self.widgets or {})
            widgets.setdefault("google", google.is_connected())
            widgets["homework"] = homework_card(hw)
            # Already said in the summary: don't announce these again as "new".
            self._new_alerts("homework", hw.get("due_soon", []), lambda new: "")
            self.widgets = widgets
            self.broadcast({"type": "widgets", "widgets": widgets})
        if payload.get("text"):
            self._alert(payload["text"])

    # -------------------------------------------------------------- alerts

    def _load_seen(self) -> dict[str, list[str]]:
        try:
            return json.loads(settings.seen_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _new_alerts(self, key: str, items: list[dict[str, Any]], fmt) -> list[str]:
        """Lines for items not seen before. The first run only remembers, so a fresh
        install doesn't read out a whole backlog."""
        seen = self._load_seen()
        first_run = key not in seen
        known = set(seen.get(key, []))
        new = [i for i in items if i["id"] not in known]
        seen[key] = (list(known) + [i["id"] for i in new])[-500:]
        settings.seen_file.write_text(json.dumps(seen), encoding="utf-8")
        if first_run or not new:
            return []
        return [fmt(new)]

    @staticmethod
    def _mail_alert(new: list[dict[str, Any]]) -> str:
        if len(new) == 1:
            return f"Heads up, {settings.user_name}: new email from {new[0]['from']} about {new[0]['subject']}."
        senders = ", ".join(dict.fromkeys(e["from"] for e in new[:3]))
        return f"Heads up, {settings.user_name}: {len(new)} new emails, from {senders}."

    @staticmethod
    def _homework_alert(new: list[dict[str, Any]]) -> str:
        if len(new) == 1:
            h = new[0]
            due = f", due {h['due_local']}" if h.get("due_local") else ""
            return f"Heads up, {settings.user_name}: new homework in {h['course']}: {h['title']}{due}."
        return f"Heads up, {settings.user_name}: {len(new)} new assignments in Classroom. Ask me for the details."

    def _alert(self, line: str, asked: bool = True) -> None:
        """asked: you're waiting to hear this (a sign-in you started, a check you asked
        for). News he brings up himself only shows on screen, unless SPEAK_ALERTS is on."""
        self.broadcast({"type": "notice", "text": line})
        muted = bool(self.ears and self.ears.muted)
        if muted or settings.is_quiet_time(datetime.now().hour) or not (asked or settings.speak_alerts):
            self._add_history("assistant", line)
            return
        self.submit(line, kind="say")

    # ----------------------------------------------------------- UI events

    def _set_state_from_ears(self, state: str) -> None:
        if self.state in {"thinking", "speaking"} and state != "muted":
            return
        self._set_state(state)

    def _set_state(self, state: str) -> None:
        self.state = state
        self.broadcast({"type": "state", "state": state})

    def _add_history(self, role: str, text: str) -> None:
        entry = {"role": role, "text": text, "time": datetime.now().strftime("%H:%M")}
        self.history = (self.history + [entry])[-_HISTORY:]
        self.broadcast({"type": "message", **entry})

    def snapshot(self) -> dict[str, Any]:
        return {
            "type": "snapshot",
            "state": self.state,
            "history": self.history,
            "widgets": self.widgets,
            "health": self.health,
            "names": {"user": settings.user_name, "assistant": settings.assistant_name},
            "muted": bool(self.ears and self.ears.muted),
            "theme": self.theme,
            "weather": self.weather,
            "location": {
                "city": settings.city,
                "lat": settings.latitude,
                "lon": settings.longitude,
            },
            "panel": self.panel,
            "music": self.music,
        }

    def handle_ui(self, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if kind == "text" and str(msg.get("text", "")).strip():
            self.submit(str(msg["text"]).strip()[:2000])
        elif kind == "mute" and self.ears:
            self.ears.set_muted(bool(msg.get("muted")))
        elif kind == "stop":
            self.voice.stop()
        elif kind == "refresh":
            self._refresh_now.set()
        elif kind == "theme":
            self.set_theme(str(msg.get("theme", "")))
        elif kind == "panel_closed":
            self.panel = None
        elif kind == "open_gmail":
            self.open_gmail()
        elif kind == "read_email" and msg.get("id"):
            threading.Thread(target=self._send_email_body, args=(str(msg["id"]),),
                             daemon=True).start()
        elif kind == "open_classroom":
            from . import classroom_browser

            def go() -> None:
                try:
                    classroom_browser.open_visible(classroom_browser.PAGES["assigned"])
                except Exception:
                    import webbrowser

                    webbrowser.open(classroom_browser.PAGES["assigned"])

            threading.Thread(target=go, daemon=True).start()
        elif kind == "music_control":
            threading.Thread(target=self._music_control, args=(msg,), name="music-control", daemon=True).start()
        elif kind == "open_link":
            url = str(msg.get("url", ""))
            if url.startswith("https://mail.google.com/"):
                import webbrowser

                webbrowser.open(url)
            elif url.startswith("https://classroom.google.com/"):
                from . import classroom_browser

                # In Emporio's Chrome, where the school account is signed in.
                threading.Thread(target=classroom_browser.open_visible, args=(url,),
                                 daemon=True).start()

    def broadcast(self, payload: dict[str, Any]) -> None:
        if not self.loop or not self.clients:
            return
        data = json.dumps(payload, ensure_ascii=False, default=str)
        for ws in list(self.clients):
            asyncio.run_coroutine_threadsafe(self._send(ws, data), self.loop)

    async def _send(self, ws: Any, data: str) -> None:
        try:
            await ws.send_text(data)
        except Exception:
            self.clients.discard(ws)


def homework_card(hw: dict[str, Any]) -> dict[str, Any]:
    """What the Classroom card on screen shows."""
    items = [dict(i, overdue=True) for i in hw.get("overdue", [])] + \
            [dict(i, overdue=False) for i in hw.get("due_soon", [])]
    return {
        "overdue": len(hw.get("overdue", [])),
        "due_soon": len(hw.get("due_soon", [])),
        "source": hw.get("source", ""),
        "updated": hw.get("updated", ""),
        "note": hw.get("note", ""),
        "hint": hw.get("hint", ""),
        "items": [
            {
                "course": i.get("course", ""),
                "title": i.get("title", ""),
                "description": i.get("description", ""),
                "due": i.get("due_iso"),
                "due_text": i.get("due_text", ""),
                "link": i.get("link", ""),
                "overdue": i["overdue"],
            }
            for i in items[:12]
        ],
    }
