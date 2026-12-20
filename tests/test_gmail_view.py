"""The simple Gmail card and the big Gmail view."""

from __future__ import annotations

from datetime import date

import pytest

from emporio import google_services as g


class FakeGmail:
    """Inbox with two important emails (one unread) and one other."""

    MAILS = {
        "a": ("Ana Pérez <ana@gmail.com>", "Plan del sábado", ["INBOX", "UNREAD", "IMPORTANT"]),
        "b": ("Profe Luis <luis@school.es>", "Notas", ["INBOX", "IMPORTANT"]),
        "c": ("Tienda <promo@shop.com>", "Rebajas", ["INBOX", "UNREAD"]),
    }

    def __init__(self):
        self.queries = []
        self._next = None

    def users(self):
        return self

    def messages(self):
        return self

    def list(self, **kw):
        self.queries.append(kw["q"])
        self._next = ("list", kw)
        return self

    def get(self, **kw):
        self._next = ("get", kw)
        return self

    def execute(self):
        kind, kw = self._next
        if kind == "list":
            q = kw["q"]
            if "-is:important" in q:
                ids = ["c"]
            elif "is:unread" in q:
                ids = ["a"]
            else:
                ids = ["a", "b"]
            return {"messages": [{"id": i} for i in ids]}
        frm, subj, labels = self.MAILS[kw["id"]]
        return {"labelIds": labels, "snippet": "Hola &amp; adiós",
                "payload": {"headers": [{"name": "From", "value": frm},
                                        {"name": "Subject", "value": subj},
                                        {"name": "Date", "value": "Mon, 1 Jan 2024 10:00:00 +0000"}]}}


@pytest.fixture
def gmail(monkeypatch):
    fake = FakeGmail()
    monkeypatch.setattr(g, "_service", lambda *a: fake)
    return fake


def test_card_counts_unread_important_today(gmail):
    out = g.unread_important_today()
    assert out == {"count": 1, "senders": ["Ana Pérez"]}
    q = gmail.queries[-1]
    assert "is:unread" in q and "is:important" in q
    assert f"after:{date.today():%Y/%m/%d}" in q


def test_view_splits_important_and_the_rest(gmail):
    out = g.gmail_overview()
    assert [e["id"] for e in out["important"]] == ["a", "b"]
    assert [e["id"] for e in out["other"]] == ["c"]
    assert out["unread_important"] == 1
    first = out["important"][0]
    assert first["important"] and first["unread"] and first["snippet"] == "Hola & adiós"
    assert first["when"] == "1 Jan"


def test_when_is_short():
    assert g._when("not a date") == ""


def test_asking_about_email_opens_the_view():
    from types import SimpleNamespace

    from emporio.core import Emporio as Core

    opened = []
    fake = SimpleNamespace(broadcast=lambda e: None, _refresh_now=SimpleNamespace(set=lambda: None),
                           open_gmail=lambda quiet_if_open=False: opened.append(quiet_if_open))
    Core._on_tool(fake, "check_email", {})
    Core._on_tool(fake, "get_weather", {})
    assert opened == [True]


def test_view_does_not_reload_when_already_open(monkeypatch):
    from types import SimpleNamespace

    from emporio.core import Emporio as Core

    started = []
    monkeypatch.setattr("threading.Thread.start", lambda self: started.append(1))
    Core.open_gmail(SimpleNamespace(panel={"panel": "gmail"}), quiet_if_open=True)
    assert started == []
    Core.open_gmail(SimpleNamespace(panel={"panel": "gmail"}))
    assert started == [1]
