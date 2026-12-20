"""Connecting Gmail and Classroom: by voice, the setup helper, and readable errors."""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone

import pytest

from emporio import brain as brain_mod
from emporio import free_brain
from emporio import google_services as g
from emporio import google_setup as gs
from emporio import quick
from emporio.config import settings

CLIENT = {"installed": {"client_id": "x.apps.googleusercontent.com", "client_secret": "s",
                        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                        "token_uri": "https://oauth2.googleapis.com/token",
                        "redirect_uris": ["http://localhost"]}}


@pytest.fixture
def emporio_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(type(settings), "google_credentials_file",
                        property(lambda s: tmp_path / "credentials.json"))
    monkeypatch.setattr(type(settings), "google_token_file",
                        property(lambda s: tmp_path / "google_token.json"))
    return tmp_path


@pytest.mark.parametrize("said", [
    "Emporio, connect my Gmail.",
    "Hey Emporio connect my gmail please",
    "Emporio connect Google Classroom",
    "Emporio, link my email",
    "Emporio, sign in to Google",
    "Emporio, reconnect my Gmail",
    "Emporio, conecta mi correo",
    "Emporio, connect to my Gmail and Classroom",
])
def test_connect_by_voice_is_instant(said):
    found = quick.match(said)
    assert found is not None and found.tool == "connect_google"


@pytest.mark.parametrize("said", [
    "Emporio, check my email", "Emporio, any homework?", "Emporio, open Gmail",
    "Emporio, what did my teacher post in Classroom",
])
def test_other_google_asks_go_to_the_ai(said):
    found = quick.match(said)
    assert found is None or found.tool != "connect_google"


def test_voice_opens_setup_when_there_is_no_key_file(emporio_dir, monkeypatch):
    monkeypatch.setattr(g, "_open_setup_window", lambda: "I opened the Gmail and Classroom setup.")
    found = quick.match("Emporio, connect my Gmail")
    out = found.run()
    assert "setup" in out
    assert found.reply(False) == out
    assert "configuración" in found.reply(True)


def test_voice_signs_in_when_key_file_exists(emporio_dir, monkeypatch):
    (emporio_dir / "credentials.json").write_text(json.dumps(CLIENT))
    events = []
    monkeypatch.setattr("emporio.bus._emit", events.append)
    signed = []
    monkeypatch.setattr(g, "login", lambda school_account=False: signed.append(school_account))
    out = brain_mod.run_tool("connect_google", {"school": False})
    assert "sign-in" in out
    for _ in range(50):
        if events:
            break
        time.sleep(0.02)
    assert signed == [False] and events == [{"type": "google_connected", "school": False}]
    assert "navegador" in g.connect_reply_es(out)
    assert free_brain.action_went_fine(out)


def test_voice_sign_in_failure_is_reported(emporio_dir, monkeypatch):
    (emporio_dir / "credentials.json").write_text(json.dumps(CLIENT))
    events = []
    monkeypatch.setattr("emporio.bus._emit", events.append)

    def boom(school_account=False):
        raise RuntimeError("access_denied")

    monkeypatch.setattr(g, "login", boom)
    g.start_connect()
    for _ in range(50):
        if events:
            break
        time.sleep(0.02)
    assert events[0]["type"] == "google_connect_failed"
    assert "school" in events[0]["error"]


def test_not_connected_offers_to_connect(emporio_dir):
    result = brain_mod.run_tool("check_homework", {"days_ahead": 7})
    assert result.startswith("ERROR:") and "connect my Gmail" in result


@pytest.mark.parametrize("raw,expect", [
    ("<HttpError 403 Request had insufficient authentication scopes.>", "tick every box"),
    ("Gmail API has not been used in project 123 before or it is disabled.", "switched off"),
    ("('invalid_grant: Token has been expired or revoked.')", "expired"),
    ("plain thing", "plain thing"),
])
def test_friendly_errors(raw, expect):
    assert expect in g.friendly_error(Exception(raw))


def test_tool_errors_are_spoken_plainly(emporio_dir, monkeypatch):
    def broken(*a, **k):
        raise Exception("Request had insufficient authentication scopes.")

    monkeypatch.setattr(g, "class_posts", broken)
    out = brain_mod.run_tool("class_posts", {"days_back": 3, "course": ""})
    assert out.startswith("ERROR:") and "permission" in out


def test_old_token_with_fewer_permissions_still_loads(emporio_dir):
    token = {"token": "t", "refresh_token": "r", "client_id": "c", "client_secret": "s",
             "token_uri": "https://oauth2.googleapis.com/token",
             "scopes": g.GMAIL_SCOPES + g.CLASSROOM_SCOPES[:2],
             "expiry": (datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1)).isoformat()}
    (emporio_dir / "google_token.json").write_text(json.dumps(token))
    creds = g._load_credentials("gmail")
    assert creds.valid and g.ANNOUNCEMENTS_SCOPE not in creds.scopes


# ------------------------------------------------------------- setup helper


def test_finds_the_downloaded_key_file(tmp_path):
    old = tmp_path / "client_secret_old.json"
    old.write_text(json.dumps(CLIENT))
    os.utime(old, (time.time() - 3600, time.time() - 3600))
    (tmp_path / "client_secret_junk.json").write_text("not json")
    new = tmp_path / "client_secret_123-abc.apps.googleusercontent.com.json"
    new.write_text(json.dumps(CLIENT))
    assert gs.find_downloaded_client(folders=[tmp_path]) == new
    assert gs.find_downloaded_client(since=time.time() + 10, folders=[tmp_path]) is None


def test_dragged_path_is_cleaned(tmp_path):
    if os.name == "nt":
        pytest.skip("mac/linux drag format")
    assert gs._clean_dropped_path("'/Users/fede/My\\ Downloads/x.json' ") == \
        gs.Path("/Users/fede/My Downloads/x.json")


def test_setup_skips_to_sign_in_when_key_file_exists(emporio_dir, monkeypatch, capsys):
    (emporio_dir / "credentials.json").write_text(json.dumps(CLIENT))
    monkeypatch.setattr(g, "login", lambda school_account=False: None)
    monkeypatch.setattr(g, "unread_count", lambda: 4)
    monkeypatch.setattr(g, "homework", lambda d: {"courses": ["Math"], "due_soon": [1], "overdue": []})
    opened = []
    monkeypatch.setattr(gs.webbrowser, "open", opened.append)
    assert gs.run() == 0
    out = capsys.readouterr().out
    assert opened == [] and "4 unread" in out and "1 classes" in out


def test_setup_walks_through_and_installs_the_key(emporio_dir, tmp_path, monkeypatch):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    opened = []

    def open_page(url):
        opened.append(url)
        if url.endswith("/auth/clients/create"):
            (downloads / "client_secret_1.json").write_text(json.dumps(CLIENT))

    monkeypatch.setattr(gs.webbrowser, "open", open_page)
    monkeypatch.setattr(gs.Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr("builtins.input", lambda *a: "")
    monkeypatch.setattr(g, "login", lambda school_account=False: None)
    monkeypatch.setattr(g, "unread_count", lambda: 0)
    monkeypatch.setattr(g, "homework", lambda d: {"courses": [], "due_soon": [], "overdue": []})
    assert gs.run() == 0
    assert len(opened) == len(gs.STEPS)
    assert "gmail.googleapis.com,classroom.googleapis.com" in opened[1]
    assert json.loads((emporio_dir / "credentials.json").read_text()) == CLIENT


def test_school_account_needs_the_key_first(emporio_dir):
    assert gs.run(school_account=True) == 1


# ------------------------------------------------------------- class posts


class FakeAnnouncements:
    def __init__(self, now):
        self.now = now

    def courses(self):
        return self

    def list(self, **kw):
        self.kw = kw
        return self

    def announcements(self):
        return self

    def execute(self):
        if "studentId" in self.kw:
            return {"courses": [{"id": "1", "name": "Math"}, {"id": "2", "name": "History"}]}
        fresh = (self.now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        old = (self.now - timedelta(days=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"announcements": [
            {"text": f"Test on Friday ({self.kw['courseId']})", "updateTime": fresh},
            {"text": "Old news", "updateTime": old},
        ]}


def test_class_posts(monkeypatch):
    now = datetime.now(timezone.utc)
    monkeypatch.setattr(g, "_service", lambda *a: FakeAnnouncements(now))
    out = g.class_posts(3)
    assert sorted(p["course"] for p in out["posts"]) == ["History", "Math"]
    assert all("Old news" not in p["text"] for p in out["posts"])
    only_math = g.class_posts(3, "math")
    assert [p["course"] for p in only_math["posts"]] == ["Math"]
    assert json.dumps(only_math)  # safe to hand to the AI


def test_new_tools_are_known_to_the_ai():
    names = {t["name"] for t in brain_mod.TOOLS}
    assert {"class_posts", "connect_google"} <= names
    assert free_brain.heads_up("class_posts", {}, False)
    assert "connect_google" in free_brain.ACTION_TOOLS


@pytest.mark.parametrize("said", [
    "Emporio, connect my school account",
    "Emporio connect my school email",
    "Emporio, link my school Classroom",
    "Emporio, conecta mi cuenta del colegio",
    "Emporio, connect Classroom with my school account",
])
def test_school_account_by_voice(said, emporio_dir, monkeypatch):
    (emporio_dir / "credentials.json").write_text(json.dumps(CLIENT))
    monkeypatch.setattr("emporio.bus._emit", lambda e: None)
    signed = []
    monkeypatch.setattr(g, "login", lambda school_account=False: signed.append(school_account))
    found = quick.match(said)
    assert found is not None and found.args == {"school": True}
    out = found.run()
    assert "school account" in out and "cole" in found.reply(True)
    for _ in range(50):
        if signed:
            break
        time.sleep(0.02)
    assert signed == [True]


def test_plain_connect_is_not_school():
    assert quick.match("Emporio, connect my Gmail").args == {"school": False}


def test_school_before_setup_opens_setup(emporio_dir, monkeypatch):
    monkeypatch.setattr(g, "_open_setup_window", lambda: "I opened the Gmail and Classroom setup.")
    out = brain_mod.run_tool("connect_google", {"school": True})
    assert "school account at the end" in out


def test_setup_no_longer_asks_for_a_school_sign_in(emporio_dir, monkeypatch, capsys):
    (emporio_dir / "credentials.json").write_text(json.dumps(CLIENT))
    signed = []
    monkeypatch.setattr(g, "login", lambda school_account=False: signed.append(school_account))
    monkeypatch.setattr("builtins.input", lambda *a: "y")
    monkeypatch.setattr(g, "unread_count", lambda: 1)
    monkeypatch.setattr(g, "homework", lambda d: {"courses": ["Math"], "due_soon": [], "overdue": []})
    assert gs.run() == 0
    assert signed == [False]
    assert "Forward" in capsys.readouterr().out


def test_sign_in_accepts_renamed_permissions(emporio_dir, monkeypatch):
    """Google can grant classroom.student-submissions.me instead of coursework.me."""
    import google_auth_oauthlib.flow as flow_mod

    (emporio_dir / "credentials.json").write_text(json.dumps(CLIENT))
    monkeypatch.delenv("OAUTHLIB_RELAX_TOKEN_SCOPE", raising=False)
    seen = {}

    class FakeCreds:
        def to_json(self):
            return "{}"

    class FakeFlow:
        @classmethod
        def from_client_secrets_file(cls, path, scopes):
            return cls()

        def run_local_server(self, **kw):
            seen["relax"] = os.environ.get("OAUTHLIB_RELAX_TOKEN_SCOPE")
            return FakeCreds()

    monkeypatch.setattr(flow_mod, "InstalledAppFlow", FakeFlow)
    g.login()
    assert seen["relax"] == "1"
    assert (emporio_dir / "google_token.json").exists()
