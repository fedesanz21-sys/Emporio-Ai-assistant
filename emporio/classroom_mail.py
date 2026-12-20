"""Classroom from email: read homework and class posts from Classroom's notification
emails in Gmail.

For when the school blocks outside apps from Classroom (a school admin setting).
Classroom still emails every new assignment, post and reminder to the school
Gmail; forward those to the personal Gmail that Emporio reads, and this turns
them back into "what's due and when". Auto-forwarding keeps the original sender
(no-reply@classroom.google.com), so the same search finds them.

It can't see what's already turned in, only what Classroom announced.
"""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

QUERY = "from:classroom.google.com newer_than:{days}d"

_MONTHS = {
    "jan": 1, "january": 1, "ene": 1, "enero": 1,
    "feb": 2, "february": 2, "febrero": 2,
    "mar": 3, "march": 3, "marzo": 3,
    "apr": 4, "april": 4, "abr": 4, "abril": 4,
    "may": 5, "mayo": 5,
    "jun": 6, "june": 6, "junio": 6,
    "jul": 7, "july": 7, "julio": 7,
    "aug": 8, "august": 8, "ago": 8, "agosto": 8,
    "sep": 9, "sept": 9, "september": 9, "septiembre": 9, "set": 9, "setiembre": 9,
    "oct": 10, "october": 10, "octubre": 10,
    "nov": 11, "november": 11, "noviembre": 11,
    "dec": 12, "december": 12, "dic": 12, "diciembre": 12,
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))

# What a notification is about, from words in its subject (English and Spanish).
_KINDS = [
    ("graded", r"returned|graded|grade|devuelt|calificad|calificaci|nota"),
    ("comment", r"comment|comentario|replied|respondi"),
    ("reminder", r"\bdue\b|missing|reminder|recordatorio|pendiente|vence|falta|entrega|atrasad"),
    ("assignment", r"assignment|question|quiz|homework|tarea|pregunta|cuestionario|deberes|trabajo"),
    ("material", r"material"),
    ("announcement", r"announcement|posted|anuncio|public|aviso|post"),
    ("invite", r"invit"),
]
_WORK = {"assignment", "reminder"}


def kind_of(subject: str) -> str:
    # Judge by the words before the title: 'Nueva tarea: "Comentario de texto"'.
    low = re.split(r"[:\"“«]", subject, maxsplit=1)[0].lower() or subject.lower()
    for kind, pattern in _KINDS:
        if re.search(pattern, low):
            return kind
    return "other"


def title_of(subject: str) -> str:
    m = re.search(r"[\"“«'‘](.+?)[\"”»'’]", subject)
    if m:
        return m.group(1).strip()
    if ":" in subject:
        return subject.split(":", 1)[1].strip()
    return subject.strip()


def _teacher(sender: str) -> str:
    # 'Ana Pérez (Classroom)' -> 'Ana Pérez'
    name = re.sub(r"\s*\((?:google )?classroom\)\s*$", "", sender, flags=re.I).strip()
    return "" if "no-reply" in name.lower() or "classroom" == name.lower() else name


def course_of(subject: str, body: str) -> str:
    """The class name, when the email says it."""
    for pattern in (
        r"\bin\s+([^:\"“\n]{2,60}?)\s*:",  # 'New assignment in Math 2: "..."'
        r"\ben\s+([^:\"“\n]{2,60}?)\s*:",  # 'Nueva tarea en Lengua: "..."'
    ):
        m = re.search(pattern, subject)
        if m:
            return m.group(1).strip()
    for pattern in (
        r"(?im)^\s*(?:class|clase)\s*:\s*(.+)$",
        r"(?i)posted (?:a |an )?(?:new )?\w+ in ([^\n.]{2,60})",
        r"(?i)(?:public[oó]|ha publicado) (?:una |un )?(?:nueva |nuevo )?\w+(?: nueva| nuevo)? en ([^\n.]{2,60})",
    ):
        m = re.search(pattern, body)
        if m:
            return m.group(1).strip()[:60]
    return ""


def due_of(text: str, sent: datetime) -> datetime | None:
    """'Due Dec 20, 11:59 PM' / 'Fecha de entrega: 20 dic, 23:59' / 'Due tomorrow'."""
    low = html.unescape(text).lower()
    m = re.search(
        r"(?:due|entrega|vence|fecha l[ií]mite|fecha de entrega|para el)\s*:?\s*(?:el\s+)?"
        r"(?:(?:mon|tue|wed|thu|fri|sat|sun|lun|mar|mi[eé]|jue|vie|s[aá]b|dom)[a-zéá]*\.?,?\s*)?"
        rf"(?:(?P<m1>{_MONTH})\.?\s+(?P<d1>\d{{1,2}})|(?P<d2>\d{{1,2}})\s+(?:de\s+)?(?P<m2>{_MONTH})\.?)"
        r"(?:,?\s*(?:de\s+)?(?P<y>20\d\d))?"
        r"(?:,?\s*(?:at|a las)?\s*(?P<h>\d{1,2})(?::(?P<mi>\d\d))?\s*(?P<ap>[ap]\.?\s?m\.?)?)?",
        low,
    )
    when_day: date | None = None
    hour, minute = 23, 59
    if m:
        month = _MONTHS[m.group("m1") or m.group("m2")]
        day = int(m.group("d1") or m.group("d2"))
        year = int(m.group("y")) if m.group("y") else sent.year
        try:
            when_day = date(year, month, day)
        except ValueError:
            return None
        if not m.group("y") and when_day < sent.date() - timedelta(days=60):
            when_day = date(year + 1, month, day)  # 'Jan 5' in a December email
        if m.group("h"):
            hour, minute = int(m.group("h")), int(m.group("mi") or 0)
            ap = (m.group("ap") or "").replace(".", "").replace(" ", "")
            if ap == "pm" and hour < 12:
                hour += 12
            elif ap == "am" and hour == 12:
                hour = 0
            if hour > 23 or minute > 59:
                hour, minute = 23, 59
    else:
        rel = re.search(r"(?:due|entrega|vence)\s*:?\s*(today|tomorrow|hoy|ma[nñ]ana)", low)
        if not rel:
            return None
        local_sent = sent.astimezone()
        when_day = local_sent.date() + timedelta(days=0 if rel.group(1) in {"today", "hoy"} else 1)
    return datetime(when_day.year, when_day.month, when_day.day, hour, minute).astimezone()


def parse(message: dict[str, Any]) -> dict[str, Any]:
    """One notification email -> what it says."""
    subject = message.get("subject", "")
    body = message.get("body", "") or message.get("snippet", "")
    try:
        sent = parsedate_to_datetime(message.get("date", ""))
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=timezone.utc)
    except Exception:
        sent = datetime.now(timezone.utc)
    kind = kind_of(subject)
    return {
        "id": message.get("id", ""),
        "kind": kind,
        "title": title_of(subject),
        "course": course_of(subject, body) or _teacher(message.get("from", "")),
        "teacher": _teacher(message.get("from", "")),
        "sent": sent,
        "due": due_of(f"{subject}\n{body}", sent) if kind in _WORK else None,
        "text": re.sub(r"\s+", " ", body).strip()[:500],
    }


def _fmt(item: dict[str, Any], overdue: bool = False) -> dict[str, Any]:
    due = item["due"]
    return {
        "id": f"mail:{item['title'].lower()}",
        "course": item["course"],
        "title": item["title"],
        "description": item["text"][:300],
        "due_local": due.strftime("%A %d %B, %H:%M") if due else None,
        "due_iso": due.isoformat() if due else None,
        "status": "from email",
        "link": "",
    }


def homework(messages: list[dict[str, Any]], days_ahead: int = 7) -> dict[str, Any]:
    """Same shape as google_services.homework(), built from notification emails."""
    items = [parse(m) for m in messages]
    # Newest email about each piece of work wins (a reminder can add the due date).
    work: dict[str, dict[str, Any]] = {}
    for it in sorted(items, key=lambda i: i["sent"]):
        if it["kind"] not in _WORK or not it["title"]:
            continue
        key = it["title"].lower()
        old = work.get(key)
        if old and not it["due"]:
            it["due"] = old["due"]
        if old and not it["course"]:
            it["course"] = old["course"]
        work[key] = it
    graded = {i["title"].lower() for i in items if i["kind"] == "graded"}

    now = datetime.now().astimezone()
    horizon = now + timedelta(days=max(0, int(days_ahead)))
    due_soon, overdue, undated = [], [], []
    for key, it in work.items():
        if key in graded:
            continue  # returned by the teacher, so it was handed in
        due = it["due"]
        if due is None:
            if it["sent"] > now - timedelta(days=14):
                undated.append(it)
        elif due < now:
            if due > now - timedelta(days=30):
                overdue.append(it)
        elif due <= horizon:
            due_soon.append(it)
    due_soon.sort(key=lambda i: i["due"])
    overdue.sort(key=lambda i: i["due"])
    undated.sort(key=lambda i: i["sent"], reverse=True)
    return {
        "today": date.today().isoformat(),
        "source": "Classroom notification emails in Gmail (can't see what's already turned in)",
        "courses": sorted({i["course"] for i in items if i["course"]}),
        "due_soon": [_fmt(i) for i in due_soon] + [_fmt(i) for i in undated[:5]],
        "overdue": [_fmt(i, True) for i in overdue],
        "no_due_date_count": len(undated),
    }


def posts(messages: list[dict[str, Any]], days_back: int = 3, course: str = "") -> dict[str, Any]:
    """Announcements and materials, like google_services.class_posts()."""
    since = datetime.now(timezone.utc) - timedelta(days=max(1, int(days_back or 3)))
    found = [
        p for p in (parse(m) for m in messages)
        if p["kind"] in {"announcement", "material", "other"} and p["sent"] >= since
    ]
    if course:
        wanted = course.lower()
        picked = [p for p in found if wanted in (p["course"] + " " + p["text"]).lower()]
        found = picked or found
    found.sort(key=lambda p: p["sent"], reverse=True)
    return {
        "days_back": int(days_back or 3),
        "source": "Classroom notification emails in Gmail",
        "posts": [
            {
                "course": p["course"],
                "text": f"{p['title']}: {p['text']}" if p["text"] else p["title"],
                "when": p["sent"].astimezone().strftime("%A %d %B, %H:%M"),
                "link": "",
            }
            for p in found[:12]
        ],
    }
