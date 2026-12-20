"""Writing and sending email by voice: always shown and confirmed first."""

from __future__ import annotations

import base64
import json
import time
from email import message_from_bytes, policy

import pytest

from emporio import brain as brain_mod
from emporio import core
from emporio import google_services as g
from emporio.config import settings


class FakeGmail:
    def __init__(self):
        self.sent = []
        self._next = None

    def users(self):
        return self

    def messages(self):
        return self

    def list(self, **kw):
        self._next = ("list", kw)
        return self

    def get(self, **kw):
        self._next = ("get", kw)
        return self

    def send(self, **kw):
        self._next = ("send", kw)
        return self

    def execute(self):
        kind, kw = self._next
        if kind == "list":
            return {"messages": [{"id": "m1"}, {"id": "m2"}]}
        if kind == "send":
            self.sent.append(kw["body"])
            return {"id": "new"}
        if kw["id"] == "orig":
            return {"threadId": "t9", "payload": {"headers": [
                {"name": "From", "value": "Profe Luis <luis@school.es>"},
                {"name": "Subject", "value": "Trabajo de historia"},
                {"name": "Message-ID", "value": "<abc@mail>"}]}}
        heads = {"m1": "Ana Pérez <ana@gmail.com>, Pablo <pablo@x.es>",
                 "m2": '"Ana Pérez" <ana@gmail.com>'}
        return {"payload": {"headers": [{"name": "From", "value": heads[kw["id"]]}]}}


@pytest.fixture
def gmail(tmp_path, monkeypatch):
    fake = FakeGmail()
    token = tmp_path / "google_token.json"
    token.write_text(json.dumps({"scopes": g.GMAIL_SCOPES + g.CLASSROOM_SCOPES}))
    monkeypatch.setattr(type(settings), "google_token_file", property(lambda s: token))
    monkeypatch.setattr(g, "_load_credentials", lambda kind="gmail": object())
    monkeypatch.setattr(g, "_service", lambda *a: fake)
    monkeypatch.setattr(g, "_draft", None)
    monkeypatch.setattr("emporio.bus._emit", lambda e: None)
    return fake


def _decoded(sent):
    return message_from_bytes(base64.urlsafe_b64decode(sent["raw"]), policy=policy.default)


def test_finds_a_person_by_name(gmail):
    assert g.find_address("Ana") == [("Ana Pérez", "ana@gmail.com")]
    assert g.find_address("ana@gmail.com") == [("ana@gmail.com", "ana@gmail.com")]


def test_needs_your_yes_before_sending(gmail):
    out = json.loads(brain_mod.run_tool("draft_email", {
        "to": "Ana", "subject": "Mañana", "body": "Hola Ana, ¿quedamos a las 5?\n\nFede",
        "reply_to_id": ""}))
    assert out["ok"] and out["draft"]["to"] == "ana@gmail.com"
    # The AI tries to send right away, in the same turn: refused.
    refused = json.loads(brain_mod.run_tool("send_email", {}))
    assert not refused["ok"] and gmail.sent == []
    time.sleep(0.01)
    g.note_user_turn()  # you said "send it"
    done = json.loads(brain_mod.run_tool("send_email", {}))
    assert done["ok"] and len(gmail.sent) == 1
    msg = _decoded(gmail.sent[0])
    assert str(msg["To"]) == "Ana Pérez <ana@gmail.com>" and msg["Subject"] == "Mañana"
    assert "quedamos" in msg.get_content()
    # It can't be sent twice.
    assert not json.loads(brain_mod.run_tool("send_email", {}))["ok"]


def test_reply_goes_in_the_same_conversation(gmail):
    out = g.draft_email("", "", "Gracias, lo entrego el lunes.", reply_to_id="orig")
    assert out["draft"]["to"] == "luis@school.es"
    assert out["draft"]["subject"] == "Re: Trabajo de historia"
    time.sleep(0.01)
    g.note_user_turn()
    g.send_email()
    sent = gmail.sent[0]
    assert sent["threadId"] == "t9" and _decoded(sent)["In-Reply-To"] == "<abc@mail>"


def test_cancel(gmail):
    g.draft_email("ana@gmail.com", "x", "y")
    assert "Nothing was sent" in brain_mod.run_tool("cancel_email", {})
    g.note_user_turn()
    assert not g.send_email()["ok"] and gmail.sent == []


def test_unknown_person_asks_for_the_address(gmail, monkeypatch):
    monkeypatch.setattr(g, "find_address", lambda who: [])
    out = g.draft_email("Zoe", "hi", "hello")
    assert not out["ok"] and "address" in out["error"]


def test_old_sign_in_without_send_permission(gmail, tmp_path):
    settings.google_token_file.write_text(json.dumps({"scopes": ["https://www.googleapis.com/auth/gmail.readonly"]}))
    out = g.draft_email("ana@gmail.com", "x", "y")
    assert not out["ok"] and "connect my Gmail" in out["error"]


def test_tools_are_known_and_say_never_send_without_yes():
    names = {t["name"] for t in brain_mod.TOOLS}
    assert {"draft_email", "send_email", "cancel_email"} <= names
    send = next(t for t in brain_mod.TOOLS if t["name"] == "send_email")
    assert "ONLY" in send["description"]


def test_classroom_card_points_to_check_my_classroom():
    card = core.homework_card({"due_soon": [], "overdue": [], "hint": "say check my Classroom"})
    assert card["hint"] and card["items"] == []
