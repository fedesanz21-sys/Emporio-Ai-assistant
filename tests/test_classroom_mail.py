"""Homework and class posts read from Classroom's notification emails."""

from __future__ import annotations

from datetime import datetime, timedelta
from email.utils import format_datetime

import pytest

from emporio import classroom_mail as cm
from emporio import google_services as g
from emporio.config import settings


def _mail(subject, body="", days_ago=0.0, sender="Ana Pérez (Classroom)", mid=None):
    sent = datetime.now().astimezone() - timedelta(days=days_ago)
    return {"id": mid or subject, "from": sender, "subject": subject,
            "date": format_datetime(sent), "snippet": body[:100], "body": body}


def _day(offset):
    d = datetime.now() + timedelta(days=offset)
    return d.strftime("%b") + " " + str(d.day), d.date()


@pytest.mark.parametrize("subject,kind", [
    ('New assignment: "Essay on WW2"', "assignment"),
    ('Nueva tarea: "Comentario de texto"', "assignment"),
    ('New announcement: "No class on Friday"', "announcement"),
    ('Nuevo anuncio: "Examen el lunes"', "announcement"),
    ('New material: "Slides unit 3"', "material"),
    ('Due tomorrow: "Lab report"', "reminder"),
    ('Tarea pendiente: "Ejercicios 1-10"', "reminder"),
    ('Returned: "Essay on WW2"', "graded"),
    ('New private comment on "Lab report"', "comment"),
])
def test_kinds(subject, kind):
    assert cm.kind_of(subject) == kind


def test_title_from_quotes():
    assert cm.title_of('New assignment: "Essay on WW2"') == "Essay on WW2"
    assert cm.title_of("Nueva tarea: “Ejercicios”") == "Ejercicios"
    assert cm.title_of("New assignment: Map quiz") == "Map quiz"


def test_due_dates_english_and_spanish():
    sent = datetime(2026, 12, 18, 10, 0).astimezone()
    d = cm.due_of("Due Dec 22, 11:59 PM", sent)
    assert (d.month, d.day, d.hour, d.minute) == (12, 22, 23, 59)
    d = cm.due_of("Fecha de entrega: 22 dic, 9:00", sent)
    assert (d.month, d.day, d.hour) == (12, 22, 9)
    d = cm.due_of("Due: Monday, Jan 5", sent)  # next year
    assert (d.year, d.month, d.day) == (2027, 1, 5)
    d = cm.due_of("Entrega: 3 de febrero de 2027 a las 8:30", sent)
    assert (d.year, d.month, d.day, d.hour, d.minute) == (2027, 2, 3, 8, 30)
    assert cm.due_of("Due tomorrow", sent).date() == sent.date() + timedelta(days=1)
    assert cm.due_of("nothing here", sent) is None


def test_course_name():
    assert cm.course_of('New assignment in Math 2: "Essay"', "") == "Math 2"
    assert cm.course_of('New assignment: "Essay"', "Ana posted a new assignment in History B\nEssay") == "History B"
    assert cm.course_of('Nueva tarea: "X"', "Ana ha publicado una nueva tarea en Lengua\n") == "Lengua"


def test_homework_from_emails():
    soon, soon_day = _day(2)
    past, _ = _day(-3)
    far, _ = _day(20)
    out = cm.homework([
        _mail('New assignment: "Essay"', f"Ana posted a new assignment in History\nDue {soon}", 1),
        _mail('New assignment: "Old lab"', f"posted a new assignment in Physics\nDue {past}", 6),
        _mail('New assignment: "Project"', f"Due {far}", 1),
        _mail('New assignment: "Graded one"', f"Due {soon}", 2),
        _mail('Returned: "Graded one"', "", 0.5),
        _mail('New assignment: "Reading"', "Read chapter 4", 1),
        _mail('New announcement: "No class Friday"', "", 0.2),
    ], days_ahead=7)
    titles = [i["title"] for i in out["due_soon"]]
    assert titles[0] == "Essay" and out["due_soon"][0]["course"] == "History"
    assert datetime.fromisoformat(out["due_soon"][0]["due_iso"]).date() == soon_day
    assert "Reading" in titles and "Project" not in titles and "Graded one" not in titles
    assert [i["title"] for i in out["overdue"]] == ["Old lab"]
    assert "History" in out["courses"] and "emails" in out["source"]


def test_reminder_adds_a_due_date():
    soon, soon_day = _day(1)
    out = cm.homework([
        _mail('New assignment: "Map"', "Draw it", 2),
        _mail('Due tomorrow: "Map"', f"Due {soon}", 0.1),
    ])
    assert len(out["due_soon"]) == 1
    assert datetime.fromisoformat(out["due_soon"][0]["due_iso"]).date() == soon_day


def test_posts_from_emails():
    out = cm.posts([
        _mail('New announcement: "Exam moved"', "posted a new announcement in Math\nExam on Tuesday", 0.5),
        _mail('New announcement: "Old"', "", 10),
        _mail('New assignment: "Essay"', "", 0.5),
    ], days_back=3)
    assert len(out["posts"]) == 1 and out["posts"][0]["course"] == "Math"
    assert "Exam on Tuesday" in out["posts"][0]["text"]


# ------------------------------------------------- falling back from Classroom


def test_school_blocks_classroom_so_emails_are_used(monkeypatch):
    monkeypatch.setattr(settings, "classroom_source", "auto")

    def blocked(*a, **k):
        raise Exception("<HttpError 403 ... classroom ... access_not_configured>")

    soon, _ = _day(2)
    monkeypatch.setattr(g, "_homework_api", blocked)
    monkeypatch.setattr(g, "_classroom_emails",
                        lambda days, limit=30: [_mail('New assignment: "Essay"', f"Due {soon}", 1)])
    assert [i["title"] for i in g.homework(7)["due_soon"]] == ["Essay"]


def test_no_classes_on_personal_account_so_emails_are_used(monkeypatch):
    monkeypatch.setattr(settings, "classroom_source", "auto")
    monkeypatch.setattr(g, "_class_posts_api", lambda d, c: {"days_back": d, "posts": []})
    monkeypatch.setattr(g, "_classroom_emails",
                        lambda days, limit=30: [_mail('New announcement: "Trip"', "Bring 5 euros", 0.3)])
    assert g.class_posts(3)["posts"][0]["text"].startswith("Trip")


def test_real_classes_win(monkeypatch):
    monkeypatch.setattr(settings, "classroom_source", "auto")
    api = {"courses": ["Math"], "due_soon": [], "overdue": []}
    monkeypatch.setattr(g, "_homework_api", lambda d, o: api)
    monkeypatch.setattr(g, "_classroom_emails", lambda *a, **k: pytest.fail("shouldn't read mail"))
    assert g.homework(7) is api


def test_email_only_setting(monkeypatch):
    monkeypatch.setattr(settings, "classroom_source", "email")
    monkeypatch.setattr(g, "_homework_api", lambda d, o: pytest.fail("shouldn't call Classroom"))
    monkeypatch.setattr(g, "_classroom_emails", lambda *a, **k: [])
    assert g.homework(7)["due_soon"] == []
