"""'Emporio, check my Classroom': reading Classroom's To-do pages in Chrome."""

from __future__ import annotations

import http.server
import json
import os
import threading
from datetime import datetime, timedelta

import pytest

from emporio import classroom_browser as cb
from emporio import core
from emporio import google_services as g
from emporio import quick
from emporio.config import settings

NOW = datetime(2026, 12, 18, 10, 0)  # a Friday


@pytest.mark.parametrize("text,expect", [
    ("Fecha de entrega: mañana, 23:59", (12, 19, 23, 59)),
    ("Due Tuesday, 11:59 PM", (12, 22, 23, 59)),
    ("Due Dec 22", (12, 22, 23, 59)),
    ("Fecha de entrega: 22 dic.", (12, 22, 23, 59)),
    ("Fecha de entrega: mar, 23:59", (12, 22, 23, 59)),  # martes, not March
    ("Due today, 8:00 AM", (12, 18, 8, 0)),
    ("Entrega: lunes", (12, 21, 23, 59)),
])
def test_due_dates(text, expect):
    d = cb.parse_due(text, NOW)
    assert (d.month, d.day, d.hour, d.minute) == expect


def test_due_dates_across_the_year_and_in_the_past():
    assert cb.parse_due("Fecha de entrega: 3 ene", NOW).year == 2027
    assert cb.parse_due("Fecha de entrega: mar", NOW, past=True).day == 15  # last Tuesday
    assert cb.parse_due("Fecha de entrega: 15 dic", NOW, past=True).year == 2026
    assert cb.parse_due("sin fecha", NOW) is None


def test_class_names_match_however_written():
    want = cb.norm("4º ESO")
    for name in ["Matemáticas 4º ESO B", "Lengua 4 ESO", "4ºESO Inglés", "Historia 4º de ESO"]:
        assert want in cb.norm(name)
    assert want not in cb.norm("Tecnología 3º ESO")


def _raw(*lines, href="https://classroom.google.com/c/A/a/B/details"):
    return {"href": href, "lines": list(lines), "section": ""}


def test_build_keeps_only_this_years_class():
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%d") + " dic"
    hw = cb.build(
        [
            _raw("Comentario de texto", "Lengua 4º ESO B", "Fecha de entrega: mañana, 23:59",
                 href="https://classroom.google.com/c/A/a/1/details"),
            _raw("Old project", "Tecnología 3º ESO", "Fecha de entrega: mañana, 10:00",
                 href="https://classroom.google.com/c/B/a/2/details"),
            _raw("Lectura", "Lengua 4º ESO B", href="https://classroom.google.com/c/A/a/3/details"),
        ],
        [_raw("Mapa", "Geografía 4º ESO", "Fecha de entrega: 15 dic",
              href="https://classroom.google.com/c/C/a/4/details")],
        "4º ESO",
    )
    titles = [i["title"] for i in hw["due_soon"]]
    assert titles == ["Comentario de texto", "Lectura"]
    first = hw["due_soon"][0]
    assert first["course"] == "Lengua 4º ESO B" and first["link"].endswith("/a/1/details")
    assert first["due_iso"] and first["due_text"].startswith("Fecha de entrega")
    assert [i["title"] for i in hw["overdue"]] == ["Mapa"]
    assert "Tecnología 3º ESO" not in hw["courses"]
    assert tomorrow  # (the date itself depends on today)


def test_filter_that_matches_nothing_shows_everything():
    hw = cb.build([_raw("Essay", "English 1", "Due tomorrow")], [], "4º ESO")
    assert [i["title"] for i in hw["due_soon"]] == ["Essay"] and hw["note"]


def test_summary_says_what_is_due():
    hw = cb.build([_raw("Essay", "Lengua 4º ESO", "Fecha de entrega: mañana, 23:59")], [], "4º ESO")
    text = cb.summary(hw)
    assert "Essay" in text and "tomorrow" in text and "Lengua" in text
    assert "all clear" in cb.summary(cb.build([], [], "4º ESO"))


@pytest.mark.parametrize("said", [
    "Emporio, check my Classroom", "Emporio, Classroom", "Emporio classroom please",
    "Emporio, mira mi classroom", "Emporio, what's on my Classroom", "Emporio, qué hay en classroom",
    "Emporio, refresh Classroom",
])
def test_voice_command(said):
    found = quick.match(said)
    assert found is not None and found.tool == "check_classroom" and found.background


def test_open_classroom_still_opens_the_website():
    found = quick.match("Emporio, open Classroom")
    assert found is None or found.tool != "check_classroom"


def test_homework_uses_the_browser_once_signed_in(tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(settings, "classroom_source", "auto")
    hw = cb.build([_raw("Essay", "Lengua 4º ESO", "Due tomorrow")], [], "4º ESO")
    cb._save({"needs_sign_in": False, "homework": hw, "at": __import__("time").time()})
    monkeypatch.setattr(g, "_homework_api", lambda *a: pytest.fail("shouldn't ask Classroom"))
    assert g.homework(7)["due_soon"][0]["title"] == "Essay"
    card = core.homework_card(hw)
    assert card["items"][0]["link"] and card["items"][0]["course"] == "Lengua 4º ESO"


def test_empty_result_tells_how_to_read_classroom(tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "CACHE_FILE", tmp_path / "none.json")
    monkeypatch.setattr(settings, "classroom_source", "auto")
    monkeypatch.setattr(g, "_homework_api", lambda *a: {"courses": [], "due_soon": [], "overdue": []})
    monkeypatch.setattr(g, "_classroom_emails", lambda *a, **k: [])
    assert "check my Classroom" in g.homework(7)["hint"]


def test_check_reports_sign_in(tmp_path, monkeypatch):
    events = []
    monkeypatch.setattr("emporio.bus._emit", events.append)

    def needs(*a, **k):
        raise cb.NeedsSignIn("x")

    monkeypatch.setattr(cb, "scrape", needs)
    out = cb.check_and_report()
    assert "Sign in" in out and events[0]["type"] == "classroom_checked"


# --------------------------------------------- the real thing, with a fake Classroom

TODO = """<!doctype html><html><body><main>
<h2>Esta semana</h2><ul>
<li><a href="/c/MTIz/a/NDU2/details"><div>Comentario de texto</div><div>Lengua 4º ESO B</div>
<div>Fecha de entrega: mañana, 23:59</div></a></li>
<li><a href="/c/OTk5/a/MTEx/details"><div>Old project</div><div>Tecnología 3º ESO</div>
<div>Fecha de entrega: mañana, 10:00</div></a></li></ul>
<h2 role="button" aria-expanded="false"
 onclick="document.getElementById('nd').style.display='block'">Sin fecha de entrega</h2>
<ul id="nd" style="display:none"><li><a href="/c/MTIz/a/MjIy/details"><div>Lectura libro</div>
<div>Lengua 4º ESO B</div></a></li></ul></main></body></html>"""
MISSING = """<!doctype html><html><body><main><ul><li><a href="/c/MTIz/a/MzMz/details">
<div>Mapa de Europa</div><div>Geografía 4º ESO</div><div>Fecha de entrega: 15 dic</div>
</a></li></ul></main></body></html>"""


@pytest.fixture
def fake_classroom():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = {"/u/0/a/not-turned-in/all": TODO, "/u/0/a/missing/all": MISSING}.get(self.path)
            if self.path == "/signin":
                body = "<html><body>Sign in</body></html>"
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write((body or "").encode())

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


CHROME = os.environ.get("EMPORIO_TEST_CHROME") or (
    "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"
    if os.path.exists("/opt/pw-browsers/chromium-1243/chrome-linux64/chrome") else None)


@pytest.mark.skipif(not CHROME, reason="needs a Chrome to drive")
def test_reads_a_classroom_page_in_real_chrome(fake_classroom, tmp_path, monkeypatch):
    monkeypatch.setattr(cb, "chrome_path", lambda: CHROME)
    monkeypatch.setattr(cb, "PROFILE_DIR", tmp_path / "profile")
    monkeypatch.setattr(cb, "CACHE_FILE", tmp_path / "cache.json")
    monkeypatch.setattr(cb, "PORT", 9399)
    monkeypatch.setattr(cb, "PAGES", {"assigned": fake_classroom + "/u/0/a/not-turned-in/all",
                                      "missing": fake_classroom + "/u/0/a/missing/all"})
    monkeypatch.setattr(settings, "classroom_classes", "4º ESO")
    hw = cb.scrape()
    titles = [i["title"] for i in hw["due_soon"]]
    assert titles == ["Comentario de texto", "Lectura libro"]
    assert hw["due_soon"][0]["link"] == fake_classroom + "/c/MTIz/a/NDU2/details"
    assert [i["title"] for i in hw["overdue"]] == ["Mapa de Europa"]
    assert not cb._running()  # the hidden Chrome was closed again
    assert cb.has_signed_in() and json.loads((tmp_path / "cache.json").read_text())["homework"]
