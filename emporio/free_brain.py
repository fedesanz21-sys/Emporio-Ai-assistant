"""Emporio's free brain: Google Gemini (free tier) or Groq (free tier).

Both speak the OpenAI-style "chat completions" format, so one small client covers
them, using plain HTTPS (no extra packages). It uses the same tools, memory and
personality as the Claude brain in brain.py.

When a model is busy or over its free limit, the next one in line answers instead:
the main Gemini model, then the backup Gemini model, then Groq if a Groq key is set
(or the other way round when Groq is chosen).
"""

from __future__ import annotations

import base64
import copy
import io
import json
import logging
import queue
import re
import threading
import time
import wave
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

import requests

from .brain import TOOLS, run_tool, system_prompt
from .config import settings

log = logging.getLogger("emporio.free_brain")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

_IDLE_RESET_SECONDS = 30 * 60
_MAX_MESSAGES = 60
_MAX_TOOL_ROUNDS = 8
# Only the most recent part of the conversation is sent, to stay inside free limits.
_WINDOW = 16
_TIMEOUT = 45


# No first word from the main model after this long: ask the next one too, and go with
# whichever starts answering first. (Gemini usually starts in 1.5 s, but on a busy evening
# it takes 5 to 9.)
_SECOND_OPINION_S = 1.8


class Cancelled(Exception):
    """You called him again: nobody is waiting for this answer anymore."""


class _Race:
    """Several models asked at once: only the first to start answering gets to talk."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.winner: Route | None = None

    def claim(self, route: "Route") -> bool:
        with self._lock:
            if self.winner is None:
                self.winner = route
            return self.winner is route


class _TooLate(Exception):
    """Another model started answering first."""


class BrainError(Exception):
    """Every model in line failed. .kind says why: key, quota, busy, network or other."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(detail or kind)
        self.kind = kind
        self.detail = detail


@dataclass
class Route:
    provider: str  # "gemini" or "groq"
    url: str
    key: str
    model: str


def routes(first: str) -> list[Route]:
    gemini = [
        Route("gemini", GEMINI_URL, settings.gemini_api_key, m)
        for m in dict.fromkeys([settings.gemini_model, settings.gemini_backup_model])
        if m
    ] if settings.gemini_api_key else []
    groq = [
        Route("groq", GROQ_URL, settings.groq_api_key, m)
        for m in dict.fromkeys([settings.groq_model, settings.groq_backup_model])
        if m
    ] if settings.groq_api_key else []
    return groq + gemini if first == "groq" else gemini + groq


def _clean_schema(schema: Any) -> Any:
    """Drop the Claude-only bits ("strict", "additionalProperties") from a schema."""
    if isinstance(schema, dict):
        return {k: _clean_schema(v) for k, v in schema.items() if k != "additionalProperties"}
    if isinstance(schema, list):
        return [_clean_schema(v) for v in schema]
    return schema


def openai_tools() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": _clean_schema(t["input_schema"]),
            },
        }
        for t in TOOLS
    ]


_SCHEMAS = {t["name"]: t["input_schema"] for t in TOOLS}
_TYPE_DEFAULTS = {"string": "", "integer": 0, "number": 0, "boolean": False, "array": []}


def fill_defaults(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Free models sometimes leave out fields; give them harmless empty values."""
    props = _SCHEMAS.get(name, {}).get("properties", {})
    out = dict(args)
    for key, spec in props.items():
        if key not in out and "enum" not in spec and spec.get("type") in _TYPE_DEFAULTS:
            out[key] = copy.copy(_TYPE_DEFAULTS[spec["type"]])
    return out


# Simple actions: when they work, the tool's own result is the reply, so there's no
# need to wait for a second trip to the AI just to say "done".
ACTION_TOOLS = {
    "open_app", "close_app", "open_website", "play_spotify", "media_control",
    "set_theme", "close_panel", "concentrate_mode", "show_emporio", "connect_google",
}
_TROUBLE = ("couldn't", "can't", "cannot", "isn't", "no app", "nothing", "error", "won't",
            "may ", "needs", "unknown", "not ", "failed", "denied", "only work")
_ES_MEDIA = {"next": "Siguiente.", "previous": "La anterior.", "stop": "En pausa.",
             "volume_up": "Subiendo.", "volume_down": "Bajando.", "mute": "Hecho.",
             "play_pause": "Hecho."}
_ES_THEME = {"gold": "Modo dorado.", "midnight": "Modo medianoche.", "silver": "Modo plata.", "space": "Modo espacio.",
             "crimson": "Modo carmesí.", "music": "Modo música."}


def action_went_fine(output: str) -> bool:
    low = output.lower()
    return not any(t in low for t in _TROUBLE)


def confirmation(name: str, args: dict[str, Any], output: str, spanish: bool) -> str:
    if name == "show_emporio":
        return "Aquí estoy." if spanish else "I'm back."
    if not spanish:
        return output.strip()
    if name == "open_app":
        return f"Listo, {args.get('name', '')} abierto."
    if name == "close_app":
        return f"Listo, {args.get('name', '')} cerrado."
    if name == "open_website":
        return f"Abriendo {args.get('target', '')}."
    if name == "play_spotify":
        return f"Poniendo {args['query']}." if args.get("query") else "Dale, música."
    if name == "media_control":
        return _ES_MEDIA.get(str(args.get("action")), "Hecho.")
    if name == "concentrate_mode":
        return "Modo concentración. A trabajar."
    if name == "connect_google":
        from .google_services import connect_reply_es

        return connect_reply_es(output)
    if name == "set_theme":
        return _ES_THEME.get(str(args.get("theme")), "Listo.")
    return "Hecho."


_EN_MEDIA = {"next": "Next one.", "previous": "Going back.", "stop": "Paused.",
             "volume_up": "Turning it up.", "volume_down": "Turning it down.", "mute": "Muted.",
             "play_pause": "Done."}
_EN_THEME = {"gold": "Gold mode.", "midnight": "Midnight mode.", "silver": "Silver mode.", "space": "Space mode.",
             "crimson": "Crimson mode.", "music": "Music mode."}
# Said while a tool that looks something up is working, so he isn't silent meanwhile.
_LOOKING = {
    "check_email": ("Checking your email.", "Miro tu correo."),
    "read_email": ("Opening that email.", "Abro ese correo."),
    "check_homework": ("Checking Classroom.", "Miro Classroom."),
    "class_posts": ("Checking your class posts.", "Miro los avisos de clase."),
    "draft_email": ("Writing it.", "Lo escribo."),
    "get_weather": ("Checking the weather.", "Miro el tiempo."),
    "show_investments": ("Pulling up your investments.", "Te enseño tus inversiones."),
    "show_projects": ("Pulling up your projects.", "Te enseño tus proyectos."),
    "pc_status": ("Checking your Mac.", "Miro tu Mac."),
}
# Actions whose result he can announce before they finish (play_spotify reports what it found).
_ANNOUNCE_FIRST = {"open_app", "close_app", "open_website", "media_control", "set_theme",
                   "close_panel", "concentrate_mode"}


def heads_up(name: str, args: dict[str, Any], spanish: bool) -> str:
    """What he says the moment the AI picks a tool, before it has run. "" says nothing."""
    if name in _LOOKING:
        return _LOOKING[name][1 if spanish else 0]
    if name not in _ANNOUNCE_FIRST:
        return ""
    if spanish:
        return confirmation(name, args, "", True)
    if name == "open_app" and args.get("name"):
        return f"Opening {args['name']}."
    if name == "close_app" and args.get("name"):
        return f"Closing {args['name']}."
    if name == "open_website" and args.get("target"):
        return f"Opening {args['target']}."
    if name == "media_control":
        return _EN_MEDIA.get(str(args.get("action")), "Done.")
    if name == "set_theme":
        return _EN_THEME.get(str(args.get("theme")), "Done.")
    if name == "concentrate_mode":
        return "Concentrate mode. Let's lock in."
    if name == "close_panel":
        return "Done."
    return ""


class HeardFilter:
    """Takes "<heard>what you said</heard>" out of Gemini's answer, wherever it is.

    Gemini writes down what it heard in the recording (far more accurate than the fast
    local transcript), so the chat can show your real words. It writes it at the END,
    so he starts talking just as fast as before; the tag is never spoken."""

    OPEN, CLOSE = "<heard>", "</heard>"

    def __init__(self, on_heard: Callable[[str], None] | None = None):
        self.on_heard = on_heard
        self.buf = ""  # held back: could be (the start of) the tag
        self.heard: str | None = None

    def feed(self, delta: str) -> str:
        s, out = self.buf + delta, ""
        self.buf = ""
        while s:
            i = s.find("<")
            if i < 0:
                out += s
                break
            out += s[:i]
            rest = s[i:]
            if rest.startswith(self.OPEN):
                end = rest.find(self.CLOSE)
                if end < 0:
                    self.buf = rest
                    break
                self._found(rest[len(self.OPEN):end])
                s = rest[end + len(self.CLOSE):]
                continue
            if self.OPEN.startswith(rest):
                self.buf = rest
                break
            out += "<"
            s = rest[1:]
        if self.buf and not (out and out[-1].isspace()):
            out += " "  # so the sentence before the tag is spoken right away
        return out

    def _found(self, said: str) -> None:
        said = " ".join(said.split())
        if not said or self.heard is not None:
            return
        self.heard = said
        if self.on_heard:
            try:
                self.on_heard(said)
            except Exception:
                log.debug("heard hook failed", exc_info=True)

    def close(self) -> str:
        """End of the answer: an unclosed tag is dropped, anything else let through."""
        out, self.buf = self.buf, ""
        return "" if out.startswith(self.OPEN) else out

    def strip(self, text: str | None) -> str | None:
        if text is None:
            return None
        return (self.feed(text) + self.close()).strip()


def wav_base64(audio: Any, rate: int = 16000) -> str:
    """16 kHz mono float samples -> base64 WAV, the format Gemini listens to."""
    import numpy as np

    pcm = (np.clip(np.asarray(audio, dtype="float32"), -1.0, 1.0) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return base64.b64encode(buf.getvalue()).decode("ascii")


_THINK = re.compile(r"<think>.*?</think>", re.S | re.I)


def _clean_text(text: str | None) -> str:
    return _THINK.sub("", text or "").strip()


def _error_detail(resp: requests.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return resp.text[:200]
    if isinstance(data, list) and data:
        data = data[0]
    err = data.get("error", data) if isinstance(data, dict) else data
    if isinstance(err, dict):
        return str(err.get("message") or err.get("status") or err)[:300]
    return str(err)[:300]


def _for_provider(message: dict[str, Any], provider: str) -> dict[str, Any]:
    """Gemini wants its hidden "extra_content" back; Groq only takes standard fields.
    Keys starting with "_" are Emporio's own notes and are never sent."""
    if any(k.startswith("_") for k in message):
        message = {k: v for k, v in message.items() if not k.startswith("_")}
    if provider == "gemini":
        return message
    m = {k: v for k, v in message.items() if k != "extra_content"}
    if m.get("role") == "tool":
        m.pop("name", None)
    if m.get("tool_calls"):
        m["tool_calls"] = [
            {k: v for k, v in c.items() if k != "extra_content"} for c in m["tool_calls"]
        ]
    return m


class FreeBrain:
    def __init__(
        self,
        on_tool: Callable[[str, dict[str, Any]], None] | None = None,
        provider: str | None = None,
    ):
        self.provider = provider or settings.active_brain or "gemini"
        self.routes = routes(self.provider)
        if not self.routes:
            raise RuntimeError("No GEMINI_API_KEY or GROQ_API_KEY in the settings file")
        self.on_tool = on_tool
        self.tools = openai_tools()
        self._lock = threading.Lock()
        self._no_effort: set[str] = set()  # models that refused the reasoning_effort field
        # Least thinking first (fastest); a model that refuses a level gets the next one.
        self._effort_step: dict[str, int] = {}
        self._cancelled: Callable[[], bool] = lambda: False
        self._on_heard: Callable[[str], None] | None = None
        self._no_audio = False  # set if Gemini ever refuses the recording
        self._audio_msg: dict[str, Any] | None = None  # this turn's user message
        self._audio_b64 = ""
        self._spanish = False
        self._on_text: Callable[[str], None] | None = None  # streaming listener for this turn
        self._emitted = False
        self.session = requests.Session()
        self._warmed = 0.0
        self._reset()

    def warm(self) -> None:
        """Open the connection to Gemini while he's still talking, so the real request
        doesn't pay for the handshake. Free: it only lists one model."""
        route = next((r for r in self.routes if r.provider == "gemini"), None)
        if route is None or time.time() - self._warmed < 20:
            return
        self._warmed = time.time()

        def run() -> None:
            try:
                self.session.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"pageSize": 1},
                    headers={"x-goog-api-key": route.key},
                    timeout=5,
                ).close()
            except Exception:
                log.debug("Warm-up request failed", exc_info=True)

        threading.Thread(target=run, name="brain-warm", daemon=True).start()

    def _reset(self) -> None:
        self.messages: list[dict[str, Any]] = []
        self.system = system_prompt()
        self.last_activity = time.time()

    # ------------------------------------------------------------ requests

    def _window(self) -> list[dict[str, Any]]:
        """The latest messages, starting at a user turn so tool calls stay paired."""
        msgs = self.messages
        if len(msgs) <= _WINDOW:
            return msgs
        start = len(msgs) - _WINDOW
        while start < len(msgs) and not (
            msgs[start]["role"] == "user" and isinstance(msgs[start].get("content"), str)
        ):
            start += 1
        if start >= len(msgs):  # one huge turn: send it all
            start = max(i for i, m in enumerate(msgs) if m["role"] == "user")
        return msgs[start:]

    def _payload(self, route: Route) -> dict[str, Any]:
        attach = self._audio_attached(route)
        msgs = [
            self._with_audio(m) if attach and m is self._audio_msg else _for_provider(m, route.provider)
            for m in self._window()
        ]
        body: dict[str, Any] = {
            "model": route.model,
            "messages": [{"role": "system", "content": self.system}] + msgs,
            "tools": self.tools,
            "tool_choice": "auto",
            "max_tokens": 4096,
        }
        levels = self._effort_levels(route)
        if levels and route.model not in self._no_effort:
            body["reasoning_effort"] = levels[min(self._effort_step.get(route.model, 0), len(levels) - 1)]
        return body

    @staticmethod
    def _effort_levels(route: Route) -> list[str]:
        if route.provider == "gemini":
            return ["minimal", "low"]  # minimal: barely thinks, answers soonest
        if route.model.startswith("openai/gpt-oss"):
            return ["low"]
        return []

    def _refused_effort(self, route: Route) -> None:
        step = self._effort_step.get(route.model, 0) + 1
        if step < len(self._effort_levels(route)):
            self._effort_step[route.model] = step
        else:
            self._no_effort.add(route.model)

    def _audio_attached(self, route: Route) -> bool:
        return bool(route.provider == "gemini" and self._audio_msg is not None
                    and self._audio_b64 and not self._no_audio)

    def _with_audio(self, message: dict[str, Any]) -> dict[str, Any]:
        heard = message.get("_heard", "")
        return {
            "role": "user",
            "content": [
                {"type": "input_audio", "input_audio": {"data": self._audio_b64, "format": "wav"}},
                {"type": "text", "text": (
                    f"{message.get('_tag', '')} The recording above is what was actually said: "
                    "go by what you hear in it. After your answer, add exactly what the person said, "
                    "in the words and language they used (not any song lyrics), between <heard> and "
                    "</heard>. "
                    f"A speech model wrote it down as \"{heard}\", which "
                    "can be wrong. Music may be playing in the background: ignore any singing or "
                    "song lyrics and only follow the person talking to you. If you can't make out a "
                    "clear request, don't use a tool.")},
            ],
        }

    def _post(self, route: Route) -> requests.Response:
        body = self._payload(route)
        streaming = self._on_text is not None
        if streaming:
            body["stream"] = True  # words arrive as they're written, so he can start talking
        return self.session.post(
            route.url,
            headers={"Authorization": f"Bearer {route.key}", "Content-Type": "application/json"},
            json=body,
            timeout=_TIMEOUT,
            stream=streaming,
        )

    def _emit_text(self, piece: str, text: list[str], heard: HeardFilter | None = None) -> None:
        if heard is not None:
            piece = heard.feed(piece)
        if not piece:
            return
        text.append(piece)
        self._emitted = True
        if self._on_text:
            self._on_text(piece)

    def _got_heard(self, heard: str) -> None:
        """Gemini wrote down what you said: keep that instead of the rough local guess."""
        msg = self._audio_msg
        if msg is not None and msg.get("_heard") != heard:
            msg["_heard"] = heard
            msg["content"] = f"{msg.get('_tag', '')} {heard}"
        if self._on_heard:
            self._on_heard(heard)

    def _read_stream(self, resp: requests.Response, go: Callable[[], None] = lambda: None,
                     heard: HeardFilter | None = None) -> dict[str, Any]:
        """Read a streamed answer, passing text on as it arrives. go() is called before
        anything is passed on, and raises when this answer isn't wanted anymore."""
        text: list[str] = []
        calls: dict[int, dict[str, Any]] = {}
        extra = None
        for raw in resp.iter_lines():
            if not raw:
                continue
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if isinstance(chunk, list) and chunk:
                chunk = chunk[0]
            if not isinstance(chunk, dict):
                continue
            if chunk.get("error"):
                err = chunk["error"]
                raise BrainError("other", str(err.get("message") if isinstance(err, dict) else err))
            for choice in chunk.get("choices") or []:
                delta = choice.get("delta") or {}
                if delta.get("content") or delta.get("tool_calls"):
                    go()
                if delta.get("content"):
                    self._emit_text(delta["content"], text, heard)
                if delta.get("extra_content"):
                    extra = delta["extra_content"]
                for n, tc in enumerate(delta.get("tool_calls") or []):
                    idx = tc.get("index", n)
                    entry = calls.setdefault(
                        idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
                    )
                    for key, value in tc.items():
                        if key in ("index", "function") or value is None:
                            continue
                        entry[key] = value
                    fn = tc.get("function") or {}
                    if fn.get("name") and not entry["function"]["name"]:
                        entry["function"]["name"] = fn["name"]
                    args = fn.get("arguments")
                    if isinstance(args, dict):
                        entry["function"]["arguments"] = json.dumps(args)
                    elif args:
                        entry["function"]["arguments"] += args
        go()
        if heard is not None:
            rest = heard.close()
            if rest:
                self._emit_text(rest, text)
        message: dict[str, Any] = {"role": "assistant", "content": "".join(text) or None}
        if calls:
            message["tool_calls"] = [calls[i] for i in sorted(calls)]
            for i, c in enumerate(message["tool_calls"]):
                c["id"] = c.get("id") or f"call_{i}"
                if not c["function"]["arguments"]:
                    c["function"]["arguments"] = "{}"
        if extra:
            message["extra_content"] = extra
        return message

    def _try(self, route: Route, race: _Race) -> dict[str, Any]:
        """One answer from one model. Raises BrainError if it can't."""
        def go() -> None:
            if self._cancelled():
                raise Cancelled
            if not race.claim(route):
                raise _TooLate

        try:
            resp = self._post(route)
            if resp.status_code == 400 and self._audio_attached(route):
                log.warning("Gemini refused the recording (%s); sending text only", _error_detail(resp))
                self._no_audio = True
                resp = self._post(route)
            for _ in range(2):
                if resp.status_code == 400 and "reasoning" in resp.text.lower() \
                        and route.model not in self._no_effort:
                    self._refused_effort(route)
                    resp = self._post(route)
        except requests.RequestException as exc:
            raise BrainError("network", str(exc)) from exc
        if resp.ok:
            heard = HeardFilter(self._got_heard) if self._audio_attached(route) else None
            try:
                if self._on_text is not None:
                    return self._read_stream(resp, go, heard)
                message = resp.json()["choices"][0]["message"]
                go()
                if heard is not None:
                    message["content"] = heard.strip(message.get("content"))
                return message
            except (ValueError, KeyError, IndexError, TypeError, requests.RequestException,
                    BrainError) as exc:
                if self._emitted and race.winner is route:
                    raise BrainError("network", str(exc)) from exc
                raise BrainError("other", f"Unexpected answer from {route.model}: {exc}") from exc
            finally:
                resp.close()
        detail = _error_detail(resp)
        log.warning("%s %s failed (%s): %s", route.provider, route.model, resp.status_code, detail)
        low = detail.lower()
        if "location is not supported" in low or "not available in your country" in low:
            kind = "region"
        elif resp.status_code in (401, 403) or "api key" in low or "api_key" in low:
            kind = "key"
        elif resp.status_code == 429:
            kind = "quota"
        elif resp.status_code >= 500:
            kind = "busy"
        elif resp.status_code == 404:
            kind = "model"
        else:
            kind = "other"
        raise BrainError(kind, f"{route.model}: {detail}")

    def _race(self) -> tuple[dict[str, Any] | None, Route | None, list[BrainError]]:
        """Ask the models in line: the next one joins in when the one before it fails, or
        hasn't said a word yet after a moment."""
        race, results = _Race(), queue.Queue()
        waiting, running, problems = list(self.routes), 0, []

        def ask(route: Route) -> None:
            try:
                results.put((route, self._try(route, race)))
            except Exception as exc:
                results.put((route, exc))

        def start() -> float:
            threading.Thread(target=ask, args=(waiting.pop(0),), name="brain-ask", daemon=True).start()
            return time.time()

        started, running = start(), 1
        while running:
            try:
                route, got = results.get(timeout=0.05)
            except queue.Empty:
                if self._cancelled():
                    raise Cancelled from None
                if waiting and race.winner is None and running < 2 \
                        and time.time() - started > _SECOND_OPINION_S:
                    log.info("No answer yet; asking %s too", waiting[0].model)
                    started = start()
                    running += 1
                continue
            running -= 1
            if isinstance(got, dict):
                return got, route, problems
            if isinstance(got, _TooLate):
                continue
            if not isinstance(got, BrainError):
                raise got
            if race.winner is not None:
                if race.winner is not route:
                    continue
                if self._emitted:  # he already started talking: can't switch models now
                    raise got
                race.winner = None
            problems.append(got)
            if waiting and not running:
                started = start()
                running += 1
        return None, None, problems

    def _complete(self) -> tuple[dict[str, Any], Route]:
        """One answer from the first model that gives one."""
        for attempt in range(2):
            message, route, problems = self._race()
            if message is not None:
                return message, route
            # Everyone was busy or over the per-minute limit: wait a moment, try once more.
            if attempt == 0 and problems and all(p.kind in ("quota", "busy") for p in problems):
                time.sleep(6)
                continue
            break
        order = ["key", "region", "model", "quota", "busy", "network", "other"]
        raise min(problems, key=lambda p: order.index(p.kind)) if problems else BrainError("other")

    # ---------------------------------------------------------------- turn

    def note(self, user_text: str, reply: str) -> None:
        """Remember an instant command that was handled without asking the AI."""
        with self._lock:
            self.messages.append({"role": "user", "content": user_text})
            self.messages.append({"role": "assistant", "content": reply})

    streams = True  # core passes on_text to hear the answer as it's written

    def respond(
        self,
        text: str,
        language: str | None = None,
        audio: Any = None,
        on_text: Callable[[str], None] | None = None,
        on_heard: Callable[[str], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> str:
        from .voice import is_spanish

        with self._lock:
            if (
                time.time() - self.last_activity > _IDLE_RESET_SECONDS
                or len(self.messages) > _MAX_MESSAGES
            ):
                self._reset()
            self.last_activity = time.time()
            stamp = datetime.now().strftime("%A %d %B %Y, %H:%M")
            start = len(self.messages)
            spoken = {"en": "English", "es": "Spanish"}.get(language or "", language or "")
            tag = f"[{stamp} · spoken in {spoken}]" if spoken else f"[{stamp} · typed]"
            message = {"role": "user", "content": f"{tag} {text}", "_tag": tag, "_heard": text}
            self.messages.append(message)
            self._spanish = language == "es" or is_spanish(text)
            self._audio_msg, self._audio_b64 = None, ""
            self._on_text, self._emitted = on_text, False
            self._on_heard = on_heard
            self._cancelled = cancelled or (lambda: False)
            if audio is not None and not self._no_audio and len(audio) > 0:
                try:
                    self._audio_b64 = wav_base64(audio)
                    self._audio_msg = message
                except Exception:
                    log.exception("Couldn't encode the recording")
            try:
                return self._loop()
            except Cancelled:
                # Remember what was asked, so "no, I meant tomorrow" makes sense.
                self.messages[start:] = [message, {"role": "assistant", "content": "(interrupted)"}]
                return ""
            except Exception as exc:
                del self.messages[start:]
                line = self.error_line(exc)
                if self._emitted and self._on_text:
                    self._on_text(" " + line)  # he already started talking: say it too
                return line
            finally:
                # The recording is only sent while answering it; later turns use the text.
                self._audio_msg, self._audio_b64 = None, ""
                self._on_text = None
                self._on_heard = None

    def _loop(self) -> str:
        reply = ""
        for _ in range(_MAX_TOOL_ROUNDS):
            message, route = self._complete()
            calls = message.get("tool_calls") or []
            entry: dict[str, Any] = {"role": "assistant", "content": message.get("content")}
            if calls:
                # Kept exactly as received: Gemini needs its hidden signatures back.
                entry["tool_calls"] = calls
            if route.provider == "gemini" and message.get("extra_content"):
                entry["extra_content"] = message["extra_content"]
            if entry["content"] is None and not calls:
                entry["content"] = ""
            self.messages.append(entry)
            text = _clean_text(message.get("content"))
            if text:
                reply = text
            if not calls:
                break
            early = "" if text else self._announce(calls)
            done: list[tuple[str, dict[str, Any], str]] = []
            for call in calls:
                if self._cancelled():
                    raise Cancelled
                fn = call.get("function", {})
                name = fn.get("name", "")
                try:
                    raw = fn.get("arguments") or "{}"
                    args = raw if isinstance(raw, dict) else json.loads(raw)
                    if not isinstance(args, dict):
                        raise ValueError("arguments must be an object")
                    args = fill_defaults(name, args)
                except (ValueError, TypeError) as exc:
                    output = f"ERROR: the arguments were not valid JSON ({exc}). Try again."
                else:
                    log.info("Tool %s %s", name, args)
                    if self.on_tool:
                        self.on_tool(name, args)
                    output = run_tool(name, args)
                    done.append((name, args, output))
                self.messages.append(
                    {"role": "tool", "tool_call_id": call.get("id", ""), "name": name, "content": output}
                )
            if len(done) == len(calls) and all(
                n in ACTION_TOOLS and action_went_fine(o) for n, _, o in done
            ):
                if text:
                    quick = text
                else:
                    parts = [early] if early else []
                    for n, a, o in done:
                        if early and heads_up(n, a, self._spanish) and n in _ANNOUNCE_FIRST:
                            continue  # already said
                        line = confirmation(n, a, o, self._spanish)
                        parts.append(line)
                        if early and self._on_text:
                            self._on_text(" " + line)  # he's talking already: add it
                    quick = " ".join(p for p in parts if p)
                self.messages.append({"role": "assistant", "content": quick})
                return quick
        else:
            return "That took more steps than I expected, so I stopped there."
        return reply or "Done."

    def _announce(self, calls: list[dict[str, Any]]) -> str:
        """Say what he's doing as soon as the AI picks its tools, instead of after."""
        if self._on_text is None or self._emitted:
            return ""
        lines: list[str] = []
        for call in calls:
            fn = call.get("function", {})
            try:
                raw = fn.get("arguments") or "{}"
                args = raw if isinstance(raw, dict) else json.loads(raw)
                line = heads_up(fn.get("name", ""), fill_defaults(fn.get("name", ""), args)
                                if isinstance(args, dict) else {}, self._spanish)
            except (ValueError, TypeError):
                line = ""
            if line and line not in lines:
                lines.append(line)
        said = " ".join(lines)
        if said:
            self._on_text(said + " ")
            self._emitted = True
        return said

    @staticmethod
    def error_line(exc: Exception) -> str:
        if isinstance(exc, BrainError):
            log.error("Free brain failed (%s): %s", exc.kind, exc.detail)
            if exc.kind == "key":
                return "My free AI key isn't working. Check GEMINI_API_KEY (or GROQ_API_KEY) in the settings file."
            if exc.kind == "region":
                return ("Google says its free AI isn't available where you are. Add a free Groq key "
                        "to the settings file and I'll use that instead.")
            if exc.kind == "model":
                return "The AI model in my settings doesn't exist anymore. Check GEMINI_MODEL in the settings file."
            if exc.kind == "quota":
                return "I've hit my free limit for the moment. Give me a minute and try again."
            if exc.kind == "busy":
                return "The AI service is busy right now. Try again in a few seconds."
            if exc.kind == "network":
                return "I can't reach the internet right now."
            return f"The AI service returned an error: {exc.detail[:160]}"
        log.exception("Unexpected error in free brain", exc_info=exc)
        return "Something broke on my side. Try that again."
