"""Tests for Emporio v2 features."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ANTHROPIC_API_KEY", "test-key")

from emporio import brain as brain_mod  # noqa: E402
from emporio import bus  # noqa: E402
from emporio import investments as inv  # noqa: E402
from emporio import pc_control as pc  # noqa: E402
from emporio import projects as proj  # noqa: E402
from emporio import weather  # noqa: E402
from emporio.config import Settings, settings  # noqa: E402
from emporio.voice import is_spanish  # noqa: E402


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    for name in ("investments_file", "projects_file", "ui_state_file", "seen_file", "memory_file"):
        monkeypatch.setattr(Settings, name, property(lambda s, n=name: tmp_path / f"{n}.json"))
    inv._cache.clear()
    yield tmp_path


class Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


# --------------------------------------------------------------- weather


def test_weather_parses_open_meteo(monkeypatch):
    seen = {}

    def fake_get(url, params, timeout):
        seen.update(params)
        return Resp(
            {
                "current": {
                    "temperature_2m": 9.4, "apparent_temperature": 7.2, "relative_humidity_2m": 70,
                    "weather_code": 61, "is_day": 0, "wind_speed_10m": 8.6, "precipitation": 0.2,
                },
                "daily": {
                    "time": ["2026-12-11", "2026-12-12"], "weather_code": [61, 0],
                    "temperature_2m_max": [12.6, 14.1], "temperature_2m_min": [3.4, 2.0],
                    "precipitation_probability_max": [70, 5],
                    "sunrise": ["2026-12-11T08:28", "2026-12-12T08:29"],
                    "sunset": ["2026-12-11T17:49", "2026-12-12T17:49"],
                },
            }
        )

    monkeypatch.setattr(weather.requests, "get", fake_get)
    w = weather.forecast(2)
    assert seen["latitude"] == settings.latitude and seen["forecast_days"] == 2
    assert w["now"]["temp"] == 9 and w["now"]["summary"] == "Light rain" and w["now"]["icon"] == "rain"
    assert w["days"][0]["max"] == 13 and w["days"][0]["rain_chance"] == 70
    assert w["days"][1]["sunset"] == "17:49"
    assert weather.describe(999)[2] == "cloud"


# ----------------------------------------------------------- investments


def _yahoo_chart(symbol, price):
    now = int(time.time())
    return {
        "chart": {
            "result": [
                {
                    "meta": {"currency": "EUR", "regularMarketPrice": price, "shortName": symbol},
                    "timestamp": [now - 3 * 86400, now - 2 * 86400, now - 86400, now],
                    "indicators": {"quote": [{"close": [100.0, None, 105.0, 109.0]}]},
                }
            ]
        }
    }


def fake_requests(monkeypatch, fail_yahoo=False):
    calls = []

    def get(url, params=None, headers=None, timeout=None):
        calls.append(url)
        if "finance/search" in url:
            q = params["q"].lower()
            if q == "bitcoin":
                return Resp({"quotes": [{"symbol": "BTC-USD", "shortname": "Bitcoin USD", "quoteType": "CRYPTOCURRENCY"}]})
            if q == "tesla":
                return Resp({"quotes": [{"symbol": "TSLA", "shortname": "Tesla, Inc.", "quoteType": "EQUITY"}]})
            return Resp({"quotes": []})
        if "finance/chart" in url:
            if fail_yahoo:
                return Resp({}, 500)
            return Resp(_yahoo_chart(url.rsplit("/", 1)[1], 110.0))
        if "coingecko.com/api/v3/search" in url:
            return Resp({"coins": [{"id": "bitcoin", "name": "Bitcoin", "symbol": "btc"}]})
        if "market_chart" in url:
            return Resp({"prices": [[1, 50000.0], [2, 55000.0]]})
        raise AssertionError(url)

    monkeypatch.setattr(inv.requests, "get", get)
    return calls


def test_add_resolves_and_saves(monkeypatch):
    fake_requests(monkeypatch)
    assert "Bitcoin (BTC-EUR)" in inv.add("bitcoin", held=True, quantity=0.5, avg_price=80)
    assert "watchlist" in inv.add("tesla", held=False)
    items = inv.load()
    assert [i["symbol"] for i in items] == ["BTC-EUR", "TSLA"]
    assert items[0]["quantity"] == 0.5 and items[0]["held"] is True
    # adding again updates instead of duplicating
    inv.add("BTC-EUR", held=True, quantity=1.0)
    assert len(inv.load()) == 2 and inv.load()[0]["quantity"] == 1.0
    assert "Removed" in inv.remove("tesla")
    assert "isn't in" in inv.remove("tesla")


def test_show_saved_with_values(monkeypatch):
    fake_requests(monkeypatch)
    inv.add("bitcoin", held=True, quantity=2, avg_price=100)
    inv.add("tesla", held=False)
    data = inv.show([], "1mo")
    btc = data["items"][0]
    assert btc["symbol"] == "BTC-EUR" and btc["price"] == 110.0
    assert btc["points"][-1][1] == 110.0 and len(btc["points"]) == 3  # None close skipped
    assert btc["change_pct"] == 10.0 and btc["value"] == 220.0 and btc["gain_pct"] == 10.0
    text = inv.spoken_summary(data)
    assert "points" not in text and "+10.00%" in text and "held" in text
    json.dumps(data)


def test_show_unsaved_and_crypto_fallback(monkeypatch):
    calls = fake_requests(monkeypatch, fail_yahoo=True)
    data = inv.show(["bitcoin"], "5d")
    item = data["items"][0]
    assert item["source"] == "CoinGecko" and item["price"] == 55000.0 and item["unsaved"]
    assert any("market_chart" in c for c in calls)
    # stocks don't fall back: they report an error instead of crashing
    data = inv.show(["tesla"], "1mo")
    assert "error" in data["items"][0]


def test_show_empty():
    data = inv.show([], "1mo")
    assert data["empty"] and "No investments" in inv.spoken_summary(data)


# -------------------------------------------------------------- projects


def test_projects_seed_and_manage():
    board = proj.board()
    assert board[0]["name"] == "Emporio"
    assert "Added" in proj.manage("add", "History essay", next_step="Find 3 sources", deadline="2000-01-01", priority="high")
    assert "Updated" in proj.manage("update", "history", next_step="Write intro")
    board = proj.board()
    essay = next(p for p in board if p["name"] == "History essay")
    assert essay["next_step"] == "Write intro" and essay["days_left"] < 0
    assert board[0]["name"] == "History essay"  # overdue sorts first
    proj.manage("done", "History essay")
    assert proj.board()[-1]["status"] == "done"
    assert "No project matches" in proj.manage("update", "nonexistent")
    assert "Removed" in proj.manage("remove", "History essay")


def test_project_tools_emit_panel(monkeypatch):
    sent = []
    bus.connect(sent.append)
    out = brain_mod.run_tool("show_projects", {})
    assert sent[-1]["panel"] == "projects" and "Emporio" in out
    brain_mod.run_tool("manage_project", {
        "action": "add", "name": "Gym plan", "description": "", "status": "", "next_step": "",
        "deadline": "", "priority": "", "link": "https://claude.ai/project/abc",
    })
    assert sent[-1]["type"] == "projects_changed"
    opened = []
    monkeypatch.setattr(pc.webbrowser, "open", opened.append)
    brain_mod.run_tool("open_project", {"name": "gym"})
    assert opened == ["https://claude.ai/project/abc"]
    assert "no saved link" in brain_mod.run_tool("open_project", {"name": "Emporio"})


# ---------------------------------------------------------- core / theme


def _core():
    from emporio.core import Emporio

    e = Emporio()
    e.sent = []
    e.broadcast = e.sent.append
    return e


def test_theme_via_voice_persists():
    e = _core()
    assert e.theme == "music"  # the default
    brain_mod.run_tool("set_theme", {"theme": "space"})
    assert e.theme == "space" and e.sent[-1] == {"type": "theme", "theme": "space"}
    assert _core().theme == "space"  # survives a restart
    e.set_theme("bogus")
    assert e.theme == "space"


def test_panel_tracking_and_projects_refresh():
    e = _core()
    bus.emit({"type": "panel", "panel": "projects", "data": {"items": []}})
    assert e.panel["panel"] == "projects"
    bus.emit({"type": "projects_changed", "data": {"items": [{"name": "X"}]}})
    assert e.sent[-1]["data"]["items"][0]["name"] == "X"
    bus.emit({"type": "panel", "panel": None})
    assert e.panel is None
    assert e.snapshot()["panel"] is None


def test_alerts_seed_then_announce(monkeypatch):
    e = _core()
    said = []
    monkeypatch.setattr(e, "submit", lambda text, kind="ask", language=None: said.append((kind, text)))
    monkeypatch.setattr(type(settings), "is_quiet_time", lambda self, h: False)
    hw = [{"id": "c1:w1", "course": "Math", "title": "Fractions", "due_local": "Friday 12 December, 08:00"}]
    assert e._new_alerts("homework", hw, e._homework_alert) == []  # first run only remembers
    assert e._new_alerts("homework", hw, e._homework_alert) == []  # nothing new
    hw2 = hw + [{"id": "c2:w9", "course": "History", "title": "Essay", "due_local": None}]
    lines = e._new_alerts("homework", hw2, e._homework_alert)
    assert lines == [f"Heads up, {settings.user_name}: new homework in History: Essay."]
    e._alert(lines[0], asked=False)
    assert said == []  # on screen only: he stays quiet until you call him
    monkeypatch.setattr(settings, "speak_alerts", True)
    e._alert(lines[0], asked=False)
    assert said == [("say", lines[0])]
    mail = [{"id": "m1", "from": "Ana", "subject": "Hi"}, {"id": "m2", "from": "Juan", "subject": "Yo"}]
    e._new_alerts("mail", [], e._mail_alert)
    assert "2 new emails, from Ana, Juan" in e._new_alerts("mail", mail, e._mail_alert)[0]


def test_alert_quiet_hours_shows_but_stays_silent(monkeypatch):
    e = _core()
    said = []
    monkeypatch.setattr(e, "submit", lambda *a, **k: said.append(a))
    monkeypatch.setattr(type(settings), "is_quiet_time", lambda self, h: True)
    e._alert("Heads up")
    assert said == [] and e.history[-1]["text"] == "Heads up"
    assert e.sent[0] == {"type": "notice", "text": "Heads up"}


@pytest.mark.parametrize(
    "spec,hour,quiet",
    [("23-8", 23, True), ("23-8", 2, True), ("23-8", 8, False), ("23-8", 15, False),
     ("13-15", 14, True), ("13-15", 15, False), ("bad", 3, False), ("0-0", 3, False)],
)
def test_quiet_hours(spec, hour, quiet, monkeypatch):
    s = Settings()
    s.quiet_hours = spec
    assert s.is_quiet_time(hour) is quiet


def test_startup_greetings_by_time(monkeypatch):
    from emporio import core

    assert core.day_part(7) == "morning" and core.day_part(13) == "afternoon"
    assert core.day_part(21) == "evening" and core.day_part(1) == "night" and core.day_part(23) == "night"
    e = _core()
    e.health = {"claude": True}
    for _ in range(10):
        line = e._startup_line()
        assert settings.user_name in line and "{u}" not in line


# --------------------------------------------------------------- PC tools


def test_pc_status_reports_numbers():
    s = pc.system_status()
    assert 0 <= s["cpu_percent"] <= 100 and s["memory_total_gb"] > 0
    assert len(s["top_memory_apps"]) <= 5
    json.dumps(s)


def test_close_app_never_touches_protected(monkeypatch):
    monkeypatch.setattr(pc, "IS_WINDOWS", True)
    monkeypatch.setattr(pc, "_windows_processes", lambda: [
        {"Id": 1, "ProcessName": "explorer", "MainWindowTitle": "File Explorer"},
        {"Id": 2, "ProcessName": "Spotify", "MainWindowTitle": "Spotify Premium"},
        {"Id": 3, "ProcessName": "chrome", "MainWindowTitle": "YouTube - Google Chrome"},
    ])
    ran = []

    def fake_run(cmd, **kw):
        ran.append(cmd)
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(pc.subprocess, "run", fake_run)
    monkeypatch.setattr(pc.time, "sleep", lambda s: None)
    assert "No open app" in pc.close_app("file explorer")
    assert ran == []
    assert pc.close_app("spotify") == "Closed Spotify."
    assert ran[0] == ["taskkill", "/IM", "Spotify.exe"]
    ran.clear()
    assert pc.close_app("youtube") == "Closed chrome."  # matched by window title
    assert pc.close_app("google chrome") == "Closed chrome."


def test_close_app_forces_only_tray_apps(monkeypatch):
    monkeypatch.setattr(pc, "IS_WINDOWS", True)
    monkeypatch.setattr(pc, "_windows_processes", lambda: [
        {"Id": 2, "ProcessName": "Spotify", "MainWindowTitle": ""},
        {"Id": 4, "ProcessName": "WINWORD", "MainWindowTitle": "Essay.docx - Word"},
    ])
    ran = []
    monkeypatch.setattr(pc.subprocess, "run", lambda cmd, **kw: ran.append(cmd) or SimpleNamespace(stdout="spotify.exe winword.exe"))
    monkeypatch.setattr(pc.time, "sleep", lambda s: None)
    assert pc.close_app("spotify") == "Closed Spotify."
    assert ["taskkill", "/IM", "Spotify.exe", "/F"] in ran
    ran.clear()
    assert "may be asking to save" in pc.close_app("word")
    assert all("/F" not in c for c in ran)


# ---------------------------------------------------------------- voice


@pytest.mark.parametrize(
    "text,spanish",
    [
        ("¿Qué tal, Fede? Tienes tarea de mates para mañana.", True),
        ("Buenas noches, Fede. Ya está sonando la música.", True),
        ("Yo Fede, what's good? Music's on and you have homework tomorrow.", False),
        ("Good evening, Fede. Emporio is online.", False),
    ],
)
def test_reply_language_detection(text, spanish):
    assert is_spanish(text) is spanish


# ---------------------------------------------------------------- brain


def test_all_tools_are_valid_strict_schemas():
    names = [t["name"] for t in brain_mod.TOOLS]
    assert len(names) == len(set(names))
    for t in brain_mod.TOOLS:
        schema = t["input_schema"]
        assert t["strict"] is True and schema["additionalProperties"] is False
        assert set(schema.get("required", [])) == set(schema["properties"])
    for needed in ("close_app", "pc_status", "get_weather", "show_investments", "manage_project", "set_theme"):
        assert needed in names


def test_language_tag_in_message(monkeypatch):
    b = brain_mod.Brain()
    captured = []

    class M:
        def create(self, **kw):
            captured.append(kw["messages"][0]["content"])
            return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="Hola Fede")])

    b.client = SimpleNamespace(beta=SimpleNamespace(messages=M()))
    assert b.respond("hola emporio", "es") == "Hola Fede"
    assert "spoken in Spanish]" in captured[0]
    b.respond("typed thing")
    assert "typed]" in b.messages[2]["content"]


def test_show_investments_tool_emits_chart(monkeypatch):
    fake_requests(monkeypatch)
    sent = []
    bus.connect(sent.append)
    out = brain_mod.run_tool("show_investments", {"assets": ["tesla"], "range": "1mo"})
    assert sent[-1]["panel"] == "investments" and sent[-1]["data"]["items"][0]["points"]
    assert "Showing charts" in out and "[[" not in out
