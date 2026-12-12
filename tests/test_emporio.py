"""Tests for the parts of Emporio that don't need a microphone, speakers or Windows."""

from __future__ import annotations

import base64
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from emporio import brain as brain_mod  # noqa: E402
from emporio import google_services as g  # noqa: E402
from emporio import pc_control as pc  # noqa: E402
from emporio.config import settings  # noqa: E402
from emporio.ears import find_wake  # noqa: E402
from emporio.voice import _clean_for_speech, envelope  # noqa: E402

WAKE = settings.wake_words


# ------------------------------------------------------------------ wake word


@pytest.mark.parametrize(
    "text",
    [
        "Hey Emporio, I'm back.",
        "Yo Emporio, I'm back. Turn on Spotify and let's get to work.",
        "Emporio, what new messages do I got?",
        "Yo, Imperio, do I have any homework today?",
        "Hey Emporium what's up",
        "Ey Empório, poné música",
        "hey em porio",
        "EMPORIO!!",
    ],
)
def test_wake_word_detected(text):
    assert find_wake(text, WAKE)


@pytest.mark.parametrize(
    "text",
    [
        "I'm going to the store",
        "The empire strikes back",
        "Thank you.",
        "Can you pass me the remote",
        "emporium" [:0],  # empty
        "temporary",
        "Import the file",
    ],
)
def test_wake_word_not_detected(text):
    assert not find_wake(text, WAKE)


# --------------------------------------------------------------------- Gmail


def _b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")


def test_body_prefers_plain_text():
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "text/plain", "body": {"data": _b64("Hola Fede, mañana hay prueba.")}},
            {"mimeType": "text/html", "body": {"data": _b64("<p>ignored</p>")}},
        ],
    }
    assert g._body_text(payload) == "Hola Fede, mañana hay prueba."


def test_body_html_fallback_strips_tags():
    html = "<html><style>.x{}</style><p>Hello&nbsp;there</p><br><b>Bold</b></html>"
    payload = {"mimeType": "text/html", "body": {"data": _b64(html)}}
    out = g._body_text(payload)
    assert "Hello" in out and "Bold" in out and "<" not in out and ".x" not in out


def test_sender_name():
    assert g._sender_name('"Ana Pérez" <ana@x.com>') == "Ana Pérez"
    assert g._sender_name("Teacher <t@school.edu>") == "Teacher"
    assert g._sender_name("plain@x.com") == "plain@x.com"


class _Exec:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


class FakeGmail:
    def __init__(self):
        self.msgs = {
            "a": {
                "snippet": "See you at 5 &amp; bring the ball",
                "labelIds": ["UNREAD", "INBOX"],
                "payload": {
                    "headers": [
                        {"name": "From", "value": "Juan <juan@x.com>"},
                        {"name": "Subject", "value": "Fútbol"},
                        {"name": "Date", "value": "Thu, 10 Dec 2026 18:00:00 +0000"},
                    ]
                },
            }
        }

    def users(self):
        return self

    def messages(self):
        return self

    def labels(self):
        return self

    def list(self, userId, q, maxResults):
        assert userId == "me" and maxResults <= 25
        return _Exec({"messages": [{"id": "a"}], "resultSizeEstimate": 1})

    def get(self, userId, id, **kw):
        if id == "INBOX":
            return _Exec({"messagesUnread": 7})
        return _Exec(self.msgs[id])


def test_list_emails(monkeypatch):
    monkeypatch.setattr(g, "_service", lambda *a: FakeGmail())
    out = g.list_emails("is:unread", 50)
    assert out["emails"][0]["from"] == "Juan"
    assert out["emails"][0]["subject"] == "Fútbol"
    assert out["emails"][0]["snippet"] == "See you at 5 & bring the ball"
    assert out["emails"][0]["unread"] is True
    assert g.unread_count() == 7


# ----------------------------------------------------------------- Classroom


class FakeClassroom:
    """Minimal stand-in for the Classroom API client."""

    def __init__(self, now: datetime):
        d = lambda days: now + timedelta(days=days)  # noqa: E731
        self.courses_data = [{"id": "c1", "name": "Math"}, {"id": "c2", "name": "History"}]

        def due(dt):
            return {
                "dueDate": {"year": dt.year, "month": dt.month, "day": dt.day},
                "dueTime": {"hours": dt.hour, "minutes": dt.minute},
            }

        self.work = {
            "c1": [
                {"id": "w1", "title": "Fractions sheet", **due(d(1))},
                {"id": "w2", "title": "Done already", **due(d(2))},
                {"id": "w3", "title": "Late quiz", **due(d(-2))},
                {"id": "w4", "title": "Ancient leftover", **due(d(-90))},
            ],
            "c2": [
                {"id": "w5", "title": "Essay", **due(d(5))},
                {"id": "w6", "title": "Far future", **due(d(30))},
                {"id": "w7", "title": "No due date"},
            ],
        }
        self.subs = {
            "c1": [
                {"courseWorkId": "w1", "state": "CREATED"},
                {"courseWorkId": "w2", "state": "TURNED_IN"},
                {"courseWorkId": "w3", "state": "CREATED", "late": True},
            ],
            "c2": [{"courseWorkId": "w5", "state": "RECLAIMED_BY_STUDENT"}],
        }
        self._cid = None
        self._mode = None

    def courses(self):
        self._mode = "courses"
        return self

    def courseWork(self):
        self._mode = "work"
        return self

    def studentSubmissions(self):
        self._mode = "subs"
        return self

    def list(self, **kw):
        if self._mode == "courses":
            assert kw["studentId"] == "me"
            return _Exec({"courses": self.courses_data})
        if self._mode == "work":
            return _Exec({"courseWork": self.work[kw["courseId"]]})
        assert kw["courseWorkId"] == "-" and kw["userId"] == "me"
        return _Exec({"studentSubmissions": self.subs[kw["courseId"]]})


def test_homework_filters_and_sorts(monkeypatch):
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    fake = FakeClassroom(now)
    monkeypatch.setattr(g, "_service", lambda *a: fake)
    out = g.homework(7)
    assert [i["title"] for i in out["due_soon"]] == ["Fractions sheet", "Essay"]
    assert [i["title"] for i in out["overdue"]] == ["Late quiz"]
    assert out["no_due_date_count"] == 1
    assert out["courses"] == ["Math", "History"]
    assert out["due_soon"][0]["course"] == "Math"
    json.dumps(out)  # must be serializable for the model


def test_homework_today_only(monkeypatch):
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(g, "_service", lambda *a: FakeClassroom(now))
    out = g.homework(0)
    assert out["due_soon"] == []


def test_not_connected_message(tmp_path, monkeypatch):
    monkeypatch.setattr(type(settings), "google_token_file", property(lambda s: tmp_path / "none.json"))
    assert g.is_connected() is False
    result = brain_mod.run_tool("check_email", {"query": "", "max_results": 5})
    assert result.startswith("ERROR:") and "connect_google" in result


# ------------------------------------------------------------------ PC tools


def test_best_match():
    apps = ["Spotify", "Discord", "Visual Studio Code", "Google Chrome", "Steam", "Spotify Widget Helper"]
    assert pc._best_match("spotify", apps) == "Spotify"
    assert pc._best_match("discord", apps) == "Discord"
    assert pc._best_match("chrome", apps) == "Google Chrome"
    assert pc._best_match("vs code", apps) is None or pc._best_match("vs code", apps) == "Visual Studio Code"
    assert pc._best_match("visual studio", apps) == "Visual Studio Code"
    assert pc._best_match("stem", apps) == "Steam"
    assert pc._best_match("photoshop", apps) is None


def test_open_website_builds_urls(monkeypatch):
    opened = []
    monkeypatch.setattr(pc.webbrowser, "open", opened.append)
    pc.open_website("youtube")
    pc.open_website("github.com")
    pc.open_website("best pizza near me")
    assert opened == [
        "https://www.youtube.com",
        "https://github.com",
        "https://www.google.com/search?q=best%20pizza%20near%20me",
    ]


def test_media_rejects_unknown():
    assert "Unknown" in pc.media("explode")


# --------------------------------------------------------------------- voice


def test_clean_for_speech():
    assert _clean_for_speech("**Hey** check https://x.com now") == "Hey check now"


def test_envelope_range():
    import numpy as np

    sig = np.sin(np.linspace(0, 200, 24000)).astype("float32") * np.linspace(0, 1, 24000)
    env = envelope(sig)
    assert len(env) == 30
    assert all(0.0 <= v <= 1.0 for v in env)
    assert env[-1] > env[0]


# --------------------------------------------------------------------- brain


def _block(**kw):
    return SimpleNamespace(**kw)


class FakeMessages:
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def create(self, **kw):
        self.calls.append(json.loads(json.dumps(kw, default=lambda o: o.__dict__)))
        return self.script.pop(0)


def _brain(monkeypatch, script, tmp_path):
    monkeypatch.setattr(type(settings), "memory_file", property(lambda s: tmp_path / "memory.json"))
    b = brain_mod.Brain()
    fake = FakeMessages(script)
    b.client = SimpleNamespace(beta=SimpleNamespace(messages=fake))
    return b, fake


def test_brain_tool_loop(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(pc, "spotify", lambda q="", kind="any": calls.append(q) or "Opened Spotify and started playback.")
    script = [
        SimpleNamespace(
            stop_reason="tool_use",
            content=[
                _block(type="text", text="On it."),
                _block(type="tool_use", id="t1", name="play_spotify", input={"query": ""}),
            ],
        ),
        SimpleNamespace(
            stop_reason="end_turn",
            content=[_block(type="text", text="Yo Fede, what's good? Music's on.")],
        ),
    ]
    b, fake = _brain(monkeypatch, script, tmp_path)
    reply = b.respond("Yo Emporio, I'm back. Turn on Spotify.")
    assert reply == "Yo Fede, what's good? Music's on."
    assert calls == [""]
    second = fake.calls[1]
    assert second["model"] == settings.claude_model
    assert second["fallbacks"] == "default"
    assert second["output_config"] == {"effort": settings.claude_effort}
    # user, assistant(tool_use), user(tool_result)
    msgs = second["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user"]
    assert msgs[2]["content"][0]["tool_use_id"] == "t1"
    assert msgs[2]["content"][0]["is_error"] is False
    for tool in second["tools"]:
        assert tool["strict"] is True
        assert set(tool["input_schema"].get("required", [])) == set(tool["input_schema"]["properties"])


def test_brain_rolls_back_on_api_error(monkeypatch, tmp_path):
    import anthropic
    import httpx

    class Boom(FakeMessages):
        def create(self, **kw):
            raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://x"))

    b, _ = _brain(monkeypatch, [], tmp_path)
    b.client = SimpleNamespace(beta=SimpleNamespace(messages=Boom([])))
    assert "internet" in b.respond("hello")
    assert b.messages == []


def test_remember_and_prompt(monkeypatch, tmp_path):
    monkeypatch.setattr(type(settings), "memory_file", property(lambda s: tmp_path / "memory.json"))
    assert brain_mod.run_tool("remember", {"fact": "Fede plays football on Tuesdays", "forget": False}) == "Saved."
    assert "football on Tuesdays" in brain_mod.system_prompt()
    brain_mod.run_tool("remember", {"fact": "football", "forget": True})
    assert "football" not in brain_mod.system_prompt()


def test_tool_errors_are_reported(monkeypatch):
    def boom(*a):
        raise ValueError("bad")

    monkeypatch.setattr(pc, "open_app", boom)
    assert brain_mod.run_tool("open_app", {"name": "x"}) == "ERROR: ValueError: bad"


# -------------------------------------------------------------------- server


def test_server_snapshot_and_text(monkeypatch):
    from fastapi.testclient import TestClient

    from emporio.core import Emporio
    from emporio.server import create_app

    emporio = Emporio()
    monkeypatch.setattr(emporio, "start", lambda: None)
    got = []
    monkeypatch.setattr(emporio, "submit", lambda text, kind="ask": got.append(text))
    client = TestClient(create_app(emporio))
    assert client.get("/").status_code == 200
    assert client.get("/ui/app.js").status_code == 200
    with client.websocket_connect("/ws") as ws:
        snap = ws.receive_json()
        assert snap["type"] == "snapshot" and snap["names"]["user"] == settings.user_name
        ws.send_text(json.dumps({"type": "text", "text": "what's due tomorrow?"}))
        ws.send_text("not json")
    assert got == ["what's due tomorrow?"]


def test_server_blocks_foreign_origin(monkeypatch):
    from fastapi.testclient import TestClient
    from starlette.websockets import WebSocketDisconnect

    from emporio.core import Emporio
    from emporio.server import create_app

    emporio = Emporio()
    monkeypatch.setattr(emporio, "start", lambda: None)
    client = TestClient(create_app(emporio))
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_school_account_token_used_for_classroom(tmp_path, monkeypatch):
    monkeypatch.setattr(type(settings), "google_token_file", property(lambda s: tmp_path / "google_token.json"))
    assert g._token_file("classroom")[0].name == "google_token.json"
    (tmp_path / "google_token_classroom.json").write_text("{}")
    path, scopes = g._token_file("classroom")
    assert path.name == "google_token_classroom.json" and scopes == g.CLASSROOM_SCOPES
    assert g._token_file("gmail")[0].name == "google_token.json"
