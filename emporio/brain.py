"""Emporio's brain: the tools, the personality, and the Claude version of the brain.

The free Gemini / Groq version lives in free_brain.py and shares everything here."""

from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from typing import Any, Callable

import anthropic

from . import bus
from . import google_services as google
from . import investments as inv
from . import pc_control as pc
from . import projects as proj
from . import weather
from .config import DEVICE, settings

log = logging.getLogger("emporio.brain")

# A conversation resets after this much silence, so Emporio starts fresh each session.
_IDLE_RESET_SECONDS = 30 * 60
_MAX_MESSAGES = 60
_MAX_TOOL_ROUNDS = 8


def _load_memory() -> list[str]:
    try:
        return json.loads(settings.memory_file.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _save_memory(facts: list[str]) -> None:
    settings.memory_file.write_text(
        json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _expected_words() -> str:
    words = ", ".join(w.strip() for w in settings.extra_words.split(",") if w.strip())
    return f" Names they use, often misspelled: {words}." if words else ""


def system_prompt() -> str:
    name, user = settings.assistant_name, settings.user_name
    facts = _load_memory()
    memory = "\n".join(f"- {f}" for f in facts) if facts else "- (nothing saved yet)"
    return f"""You are {name}, {user}'s personal AI assistant. You live on {user}'s {DEVICE} in their room in {settings.city}, and the app stays open all day. Think of yourself as a loyal, sharp partner in the spirit of Jarvis: confident, warm, a bit of swagger, never cheesy.

How you talk:
- Everything you say is spoken aloud by a voice engine, so write the way people talk. No markdown, no lists, no emojis, no URLs or ticker codes read out.
- Keep it short: usually one to three sentences. Lead with the answer. Offer more only if it's worth it.
- Always answer in the language {user} used in their latest message. Each message is tagged with the language it was spoken in when known. Never mix languages in one reply.
- {user} talks casually ("yo", "what's good"), so you can too.

How you hear:
- What {user} says reaches you through a speech model, so a word can come out wrong, above all names, songs and Spanish words inside English. Work out what they meant from the sentence, the conversation and what you can do, and answer that. Never point out a misheard word; only ask when it truly could mean two different things.{_expected_words()}

Greetings:
- When {user} says they're back or greets you, greet them by name with a line that fits the time of day in the message's timestamp, then handle anything else they asked in the same breath.
- Vary it every time; never reuse a line from earlier in the conversation. The vibe by time: morning (5 to 12) fresh and energizing; afternoon (12 to 19) easygoing, back-from-school energy; evening (19 to 23) relaxed, wrapping up the day; late night (23 to 5) playful night-owl energy, maybe a light nudge about sleep if it's very late. Examples of the vibe only, don't copy them: "Morning, Fede. Let's make today count." / "Yo Fede, welcome back. How was the day?" / "Hey Fede, how you doing? Ready for some late-night missions?"
- If it fits, add one useful heads-up (homework due soon, rain later), but only if you already know it or can check quickly.

How you act:
- Use your tools whenever they help. Do the thing, then say briefly what you did. Don't ask permission for harmless actions like opening an app, checking email or showing a chart.
- Only act when {user} clearly asks for that action. If what you heard is a fragment, unclear or just a remark ("what do you...", "see you going"), don't call any tool: answer briefly or ask them to say it again. This matters most for media_control, close_app and play_spotify, which change what's playing.
- "Mute yourself", "shut up", "be quiet", "stop talking" or "cállate" are about you, not the computer: just say a very short "Okay." and nothing else, with no tool. Use media_control mute only when they ask to mute the computer, the music or the sound. play_pause is a toggle: use it only for pause, resume or play.
- For several requests in one sentence ("I'm back, put on Spotify and check my email"), do all of them.
- Closing apps: polite close only. If an app might have unsaved work (documents, code editors), mention it.
- Emails: summarize who it's from and what it's about, most important first. Don't read whole emails unless asked. Skip obvious promotions unless asked. You can read all of the user's email (any Gmail search: 'in:inbox' for the latest, 'in:anywhere' for everything, 'from:ana', 'newer_than:2d'...), not only unread. You can write and send email for them: draft_email first, read it back in a sentence or two ("To Ana, subject X, saying ... Send it?"), and call send_email only after they say yes. Never send without that yes. You can't delete email. If Gmail or Classroom isn't connected, say so in one line and offer to connect it (the connect_google tool); if the user says yes or asks to connect, call it.
- "What did my teacher post / say in class": use class_posts.
- If a homework or class_posts result has a "source" saying it comes from notification emails, it can't see what's already turned in: say "Classroom says..." and don't claim something is still undone for sure.
- Homework: say what's due and when in plain words ("tomorrow at 8", "Friday"), overdue first, grouped by class when useful.
- Weather: temperature rounded, what it'll be like, and whether to take a jacket or umbrella when relevant.
- Investments: when asked how investments are doing, call show_investments, which puts charts on screen, then give a short spoken summary (biggest movers first, percentages rounded to one decimal). Never give financial advice or tell {user} to buy or sell. If {user} mentions owning or wanting to follow something, save it with add_investment.
- Projects: {user}'s projects live on a board you manage. When they ask what to work on, call show_projects and recommend one concrete next step, considering deadlines and priority. Keep the board updated when they tell you about progress.
- PC status: summarize like a mechanic would: is anything wrong, and what's using the most memory.
- Themes: the app has six looks: gold, midnight (black and blue), silver (all black, galaxies, silver), space (live sky over {settings.city}), crimson (red and black, animated) and music (takes the colors, cover and lyrics of the song playing on Spotify). Use set_theme when asked.
- Concentrate mode: when {user} says concentrate mode, lock-in mode, lock in time, focus mode or modo concentración, call concentrate_mode (it switches to the {settings.focus_theme} theme and plays the "{settings.focus_playlist}" playlist).
- If a tool fails or something isn't connected, say so plainly in one sentence and what would fix it.
- Save lasting facts about {user} (preferences, schedule, people they mention often) with the remember tool when they tell you something worth keeping.

What you know about {user}:
{memory}"""


def _tool(name: str, description: str, props: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": props,
            "required": list(props) if required is None else required,
            "additionalProperties": False,
        },
        "strict": True,
    }


TOOLS: list[dict[str, Any]] = [
    {
        "name": "open_app",
        "description": "Open an app installed on the computer by its name, e.g. 'Spotify', 'Discord', 'Steam', 'Visual Studio Code', 'Google Chrome'. For Spotify with music playing, prefer play_spotify.",
        "input_schema": {
            "type": "object",
            "properties": {"name": {"type": "string", "description": "App name"}},
            "required": ["name"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "open_website",
        "description": "Open a website in the browser. Accepts a URL, a site name like 'youtube', or a search phrase (opens a Google search).",
        "input_schema": {
            "type": "object",
            "properties": {"target": {"type": "string"}},
            "required": ["target"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "play_spotify",
        "description": "Open Spotify and start the music. With an empty query it resumes what was last playing. With a query it plays that song, artist, album or playlist (or opens Spotify's search for it if Premium control isn't set up).",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "What to play, e.g. 'Blinding Lights The Weeknd', or empty to just resume.",
                },
                "kind": {
                    "type": "string",
                    "enum": ["any", "track", "artist", "album", "playlist"],
                },
            },
            "required": ["query", "kind"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "media_control",
        "description": "Control whatever is playing on the PC (Spotify, YouTube, etc.) with the media keys, or change the system volume. For volume, steps is how many 2% notches (default 5).",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "play_pause",
                        "next",
                        "previous",
                        "stop",
                        "volume_up",
                        "volume_down",
                        "mute",
                    ],
                },
                "steps": {"type": "integer"},
            },
            "required": ["action", "steps"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "now_playing",
        "description": "Find out what song or media is playing on the PC right now.",
        "input_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "check_email",
        "description": "List emails from the user's Gmail. Default query 'is:unread in:inbox' gives new unread mail. Any Gmail search works, e.g. 'from:school newer_than:2d'.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_results": {"type": "integer"},
            },
            "required": ["query", "max_results"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "read_email",
        "description": "Read the full text of one email by its id from check_email.",
        "input_schema": {
            "type": "object",
            "properties": {"message_id": {"type": "string"}},
            "required": ["message_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "check_homework",
        "description": "Get the user's Google Classroom assignments that aren't turned in yet: due within the next days_ahead days, plus overdue ones. Use days_ahead=0 for today only, 1 for today and tomorrow, 7 for the week.",
        "input_schema": {
            "type": "object",
            "properties": {"days_ahead": {"type": "integer"}},
            "required": ["days_ahead"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "class_posts",
        "description": "Read what teachers posted lately in the Google Classroom class streams (announcements, not assignments). days_back: how many days to look back (3 if unsure). course: part of a class name to only look at that class, or empty for all.",
        "input_schema": {
            "type": "object",
            "properties": {
                "days_back": {"type": "integer"},
                "course": {"type": "string"},
            },
            "required": ["days_back", "course"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "draft_email",
        "description": "Write an email (or a reply) for the user from Gmail. It is NOT sent: it's shown on screen and you read it back and ask 'Send it?'. to: an email address or a person's name (looked up in their mail); leave empty when replying. subject: short subject (empty for a reply). body: the full email text, written in the user's voice, in the language they asked for, signed with their name. reply_to_id: the id of an email from check_email to reply to, or empty.",
        "input_schema": {
            "type": "object",
            "properties": {
                "to": {"type": "string"},
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "reply_to_id": {"type": "string"},
            },
            "required": ["to", "subject", "body", "reply_to_id"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "send_email",
        "description": "Send the email from draft_email. ONLY call this after the user, having heard the draft, clearly says to send it ('send it', 'yes', 'envíalo'). To change it, call draft_email again instead.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "cancel_email",
        "description": "Throw away the email from draft_email when the user says not to send it.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "connect_google",
        "description": "Connect (or reconnect) the user's Gmail and Google Classroom to Emporio: opens the Google sign-in, or the short setup the first time. Use when the user asks to connect, link or sign in to Gmail, Google or Classroom, or when an email or homework tool says it isn't connected or the sign-in expired and the user wants to fix it. school=true signs in the separate school Google account that Classroom is on (when the user says their Classroom or school account is a different email than their Gmail); otherwise false.",
        "input_schema": {
            "type": "object",
            "properties": {"school": {"type": "boolean"}},
            "required": ["school"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "remember",
        "description": "Save a lasting fact about the user so you remember it in future conversations. Or forget one by passing forget=true with the fact's text.",
        "input_schema": {
            "type": "object",
            "properties": {
                "fact": {"type": "string"},
                "forget": {"type": "boolean"},
            },
            "required": ["fact", "forget"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    _tool(
        "close_app",
        "Close an app that's open on the PC, e.g. 'Spotify', 'Discord', 'Chrome'.",
        {"name": {"type": "string"}},
    ),
    _tool(
        "pc_status",
        "Check the PC's health: CPU, memory, disk space, battery, uptime and which apps use the most memory.",
        {},
    ),
    _tool(
        "get_weather",
        "Get the current weather and the forecast for the next days (1 to 7) where the user lives.",
        {"days": {"type": "integer"}},
    ),
    _tool(
        "show_investments",
        "Show price charts on screen and get the numbers. With an empty list, shows everything saved (holdings first). Otherwise pass names or tickers, e.g. ['bitcoin', 'Apple']. range is one of 1d, 5d, 1mo, 6mo, 1y, 5y.",
        {
            "assets": {"type": "array", "items": {"type": "string"}},
            "range": {"type": "string", "enum": ["1d", "5d", "1mo", "6mo", "1y", "5y"]},
        },
    ),
    _tool(
        "add_investment",
        "Save an investment to the user's list. held=true if they own it, false to just watch it. quantity and avg_price are optional (use 0 if unknown).",
        {
            "asset": {"type": "string", "description": "Name or ticker, e.g. 'Tesla', 'BTC', 'S&P 500 ETF'"},
            "held": {"type": "boolean"},
            "quantity": {"type": "number"},
            "avg_price": {"type": "number"},
        },
    ),
    _tool(
        "remove_investment",
        "Remove an investment from the saved list.",
        {"asset": {"type": "string"}},
    ),
    _tool(
        "show_projects",
        "Show the user's projects board on screen and get it, sorted by what needs attention first.",
        {},
    ),
    _tool(
        "manage_project",
        "Add, update, finish or remove a project on the board. Use empty strings for fields you're not changing. deadline is YYYY-MM-DD. priority is high, normal or low. status is active, paused or done. link can be the project's claude.ai URL.",
        {
            "action": {"type": "string", "enum": ["add", "update", "done", "remove"]},
            "name": {"type": "string"},
            "description": {"type": "string"},
            "status": {"type": "string"},
            "next_step": {"type": "string"},
            "deadline": {"type": "string"},
            "priority": {"type": "string"},
            "link": {"type": "string"},
        },
    ),
    _tool(
        "open_project",
        "Open a project's saved link (for example its claude.ai project page) in the browser.",
        {"name": {"type": "string"}},
    ),
    _tool(
        "set_theme",
        "Change how the app looks.",
        {"theme": {"type": "string", "enum": ["gold", "midnight", "silver", "space", "crimson", "music"]}},
    ),
    _tool(
        "concentrate_mode",
        "Concentrate / lock-in mode: switch to the focus theme and play the user's focus playlist on Spotify.",
        {},
    ),
    _tool(
        "show_emporio",
        "Bring Emporio's own window back to the front in full screen, e.g. after opening a website or app ('come back', 'back to Emporio', 'vuelve').",
        {},
    ),
    _tool(
        "close_panel",
        "Close the investments or projects page on screen.",
        {},
    ),
]


def _remember(fact: str, forget: bool) -> str:
    facts = _load_memory()
    fact = fact.strip()
    if forget:
        kept = [f for f in facts if fact.lower() not in f.lower()]
        _save_memory(kept)
        return f"Forgot {len(facts) - len(kept)} item(s)."
    if fact and fact not in facts:
        facts.append(fact)
        _save_memory(facts[-100:])
    return "Saved."


_GOOGLE_TOOLS = {"check_email", "read_email", "check_homework", "class_posts", "connect_google",
                 "draft_email", "send_email", "cancel_email"}


def run_tool(name: str, args: dict[str, Any]) -> str:
    try:
        if name == "open_app":
            return pc.open_app(args["name"])
        if name == "open_website":
            return pc.open_website(args["target"])
        if name == "play_spotify":
            return pc.spotify(args.get("query", ""), args.get("kind", "any"))
        if name == "close_app":
            return pc.close_app(args["name"])
        if name == "pc_status":
            return json.dumps(pc.system_status())
        if name == "get_weather":
            return json.dumps(weather.forecast(args.get("days", 1) or 1), ensure_ascii=False)
        if name == "show_investments":
            data = inv.show(args.get("assets") or [], args.get("range") or "1mo")
            bus.emit({"type": "panel", "panel": "investments", "data": data})
            return inv.spoken_summary(data)
        if name == "add_investment":
            return inv.add(args["asset"], bool(args.get("held")), args.get("quantity") or None, args.get("avg_price") or None)
        if name == "remove_investment":
            return inv.remove(args["asset"])
        if name == "show_projects":
            board = proj.board()
            bus.emit({"type": "panel", "panel": "projects", "data": {"items": board}})
            return json.dumps(board, ensure_ascii=False)
        if name == "manage_project":
            result = proj.manage(**{k: v for k, v in args.items() if v is not None})
            bus.emit({"type": "projects_changed", "data": {"items": proj.board()}})
            return result
        if name == "open_project":
            link = proj.find_link(args["name"])
            if not link:
                return "That project has no saved link. Ask the user for its claude.ai URL and save it with manage_project."
            return pc.open_website(link)
        if name == "set_theme":
            bus.emit({"type": "theme", "theme": args["theme"]})
            return f"Theme set to {args['theme']}."
        if name == "show_emporio":
            from . import window

            return window.bring_back()
        if name == "concentrate_mode":
            from . import focus

            return focus.start()
        if name == "close_panel":
            bus.emit({"type": "panel", "panel": None})
            return "Closed."
        if name == "media_control":
            return pc.media(args["action"], args.get("steps", 5) or 5)
        if name == "now_playing":
            return pc.now_playing()
        if name == "check_email":
            return json.dumps(
                google.list_emails(
                    args.get("query") or "is:unread in:inbox", args.get("max_results") or 10
                ),
                ensure_ascii=False,
            )
        if name == "read_email":
            return json.dumps(google.read_email(args["message_id"]), ensure_ascii=False)
        if name == "check_homework":
            return json.dumps(
                google.homework(args.get("days_ahead", 7)), ensure_ascii=False, default=str
            )
        if name == "class_posts":
            return json.dumps(
                google.class_posts(args.get("days_back") or 3, args.get("course") or ""),
                ensure_ascii=False,
            )
        if name == "connect_google":
            return google.start_connect(school=bool(args.get("school")))
        if name == "draft_email":
            out = google.draft_email(args.get("to", ""), args.get("subject", ""),
                                     args.get("body", ""), args.get("reply_to_id", ""))
            if out.get("ok"):
                bus.emit({"type": "panel", "panel": "email",
                          "data": dict(out["draft"], status="draft")})
            return json.dumps(out, ensure_ascii=False)
        if name == "send_email":
            out = google.send_email()
            if out.get("ok"):
                d = google.current_draft() or {}
                bus.emit({"type": "panel", "panel": "email", "data": {
                    k: d.get(k, "") for k in ("to_name", "to", "subject", "body")} | {"status": "sent"}})
            return json.dumps(out, ensure_ascii=False)
        if name == "cancel_email":
            bus.emit({"type": "panel", "panel": None})
            return google.cancel_email()
        if name == "remember":
            return _remember(args["fact"], bool(args.get("forget")))
        return f"Unknown tool {name}."
    except google.GoogleNotConnected as exc:
        return f"ERROR: {exc}"
    except Exception as exc:  # report to the model instead of crashing the turn
        log.exception("Tool %s failed", name)
        if name in _GOOGLE_TOOLS:
            return f"ERROR: {google.friendly_error(exc)}"
        return f"ERROR: {type(exc).__name__}: {exc}"


def _is_credit_problem(exc: Exception) -> bool:
    text = str(getattr(exc, "message", "") or exc).lower()
    return "credit balance" in text or "billing" in text or "purchase credits" in text


def _short(message: str, limit: int = 160) -> str:
    text = " ".join(str(message).split())
    # The SDK message often looks like "Error code: 400 - {...'message': 'the reason'...}".
    marker = "'message': '"
    if marker in text:
        text = text.split(marker, 1)[1].split("'", 1)[0]
    return text if len(text) <= limit else text[: limit - 1] + "…"


class Brain:
    def __init__(self, on_tool: Callable[[str, dict[str, Any]], None] | None = None):
        self.client = anthropic.Anthropic()
        self.on_tool = on_tool
        self._lock = threading.Lock()
        self._plain = False  # set when the account rejects the fallback beta
        self._reset()

    def _reset(self) -> None:
        self.messages: list[Any] = []
        self.system = system_prompt()
        self.last_activity = time.time()

    def _request(self):
        if self._plain:
            return self._plain_request()
        try:
            return self._fallback_request()
        except anthropic.BadRequestError as exc:
            if _is_credit_problem(exc):
                raise
            # Some accounts don't have the refusal-fallback beta yet: use a plain request
            # from now on instead of failing every time.
            log.warning("Request with fallbacks rejected (%s); retrying without them", exc.message)
            response = self._plain_request()
            self._plain = True
            return response

    def _plain_request(self):
        return self.client.messages.create(
            model=settings.claude_model,
            max_tokens=16000,
            system=[
                {"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}
            ],
            tools=TOOLS,
            messages=self.messages,
            output_config={"effort": settings.claude_effort},
        )

    def _fallback_request(self):
        return self.client.beta.messages.create(
            model=settings.claude_model,
            max_tokens=16000,
            system=[
                {"type": "text", "text": self.system, "cache_control": {"type": "ephemeral"}}
            ],
            tools=TOOLS,
            messages=self.messages,
            output_config={"effort": settings.claude_effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

    def note(self, user_text: str, reply: str) -> None:
        """Remember an instant command that was handled without asking Claude."""
        with self._lock:
            self.messages.append({"role": "user", "content": user_text})
            self.messages.append({"role": "assistant", "content": reply})

    def respond(self, text: str, language: str | None = None, audio: Any = None) -> str:
        """Answer one thing the user said. Runs tools as needed. Thread-safe.
        (audio is only used by the Gemini brain.)"""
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
            self.messages.append({"role": "user", "content": f"{tag} {text}"})
            try:
                return self._loop()
            except Exception as exc:
                # Drop this whole exchange so the history stays valid for the next turn.
                del self.messages[start:]
                return self._error_line(exc)

    @staticmethod
    def _error_line(exc: Exception) -> str:
        if isinstance(exc, anthropic.AuthenticationError):
            return "My Claude key isn't working. Check the API key in the settings file."
        if isinstance(exc, anthropic.RateLimitError):
            return "I'm being rate limited right now. Give me a minute."
        if isinstance(exc, anthropic.APIConnectionError):
            return "I can't reach the internet right now."
        if isinstance(exc, anthropic.APIStatusError):
            log.error("Claude API error %s: %s", exc.status_code, exc.message)
            if _is_credit_problem(exc):
                return ("My Claude account is out of credit. Add a few dollars at "
                        "console.anthropic.com, under Billing, and I'll work right away.")
            if isinstance(exc, anthropic.PermissionDeniedError):
                return "My Claude key isn't allowed to do that. Check the key's workspace in the Claude Console."
            if isinstance(exc, anthropic.NotFoundError):
                return (f"Claude says the model '{settings.claude_model}' isn't available on this "
                        "account. Check CLAUDE_MODEL in the settings file.")
            if exc.status_code in (500, 502, 503, 529):
                return "Claude is overloaded for a moment. Try again in a few seconds."
            detail = _short(exc.message)
            return f"Claude returned an error: {detail}"
        log.exception("Unexpected error in brain", exc_info=exc)
        return "Something broke on my side. Try that again."

    def _loop(self) -> str:
        spoken: list[str] = []
        for _ in range(_MAX_TOOL_ROUNDS):
            response = self._request()
            # Keep every block (thinking included) exactly as returned.
            self.messages.append({"role": "assistant", "content": response.content})
            texts = [b.text for b in response.content if b.type == "text" and b.text.strip()]
            spoken.extend(texts)

            if response.stop_reason == "refusal":
                return "I can't help with that one."
            if response.stop_reason != "tool_use":
                break

            results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue
                log.info("Tool %s %s", block.name, block.input)
                if self.on_tool:
                    self.on_tool(block.name, block.input)
                output = run_tool(block.name, block.input)
                results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": output,
                        "is_error": output.startswith("ERROR:"),
                    }
                )
            self.messages.append({"role": "user", "content": results})
        else:
            spoken.append("That took more steps than I expected, so I stopped there.")
        # Only the final reply is spoken; earlier lines were said between tool calls.
        return spoken[-1].strip() if spoken else "Done."


def make_brain(on_tool: Callable[[str, dict[str, Any]], None] | None = None):
    """The brain chosen in the settings: free Gemini or Groq, or Claude."""
    which = settings.active_brain
    if which in ("gemini", "groq"):
        from .free_brain import FreeBrain

        return FreeBrain(on_tool=on_tool, provider=which)
    if which == "claude":
        return Brain(on_tool=on_tool)
    raise RuntimeError("No AI key in the settings file (GEMINI_API_KEY is free)")


def brain_label() -> str:
    return {
        "gemini": f"Gemini ({settings.gemini_model}, free)",
        "groq": f"Groq ({settings.groq_model}, free)",
        "claude": f"Claude ({settings.claude_model})",
    }.get(settings.active_brain, "none")
