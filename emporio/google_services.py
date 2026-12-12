"""Gmail and Google Classroom, read-only, through the official Google APIs."""

from __future__ import annotations

import base64
import html
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .config import SCRIPT_EXT, settings

log = logging.getLogger("emporio.google")

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
CLASSROOM_SCOPES = [
    "https://www.googleapis.com/auth/classroom.courses.readonly",
    "https://www.googleapis.com/auth/classroom.coursework.me.readonly",
]
SCOPES = GMAIL_SCOPES + CLASSROOM_SCOPES


def _token_file(kind: str):
    """Classroom can use its own sign-in, for when school is a different Google account."""
    school = settings.google_token_file.with_name("google_token_classroom.json")
    if kind == "classroom" and school.exists():
        return school, CLASSROOM_SCOPES
    return settings.google_token_file, SCOPES


class GoogleNotConnected(RuntimeError):
    pass


def _load_credentials(kind: str = "gmail"):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_file, scopes = _token_file(kind)
    if not token_file.exists():
        raise GoogleNotConnected(
            f"Google isn't connected yet. Run connect_google.{SCRIPT_EXT} once to sign in."
        )
    creds = Credentials.from_authorized_user_file(str(token_file), scopes)
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            token_file.write_text(creds.to_json(), encoding="utf-8")
        else:
            raise GoogleNotConnected(
                f"The Google sign-in expired. Run connect_google.{SCRIPT_EXT} again."
            )
    return creds


def login(school_account: bool = False) -> None:
    """Open the browser to sign in to Google and save the token. Run once.

    school_account=True signs in a second account used only for Classroom."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    secrets = settings.google_credentials_file
    if not secrets.exists():
        raise SystemExit(
            f"Missing {secrets.name}. Follow 'Connect Google' in the README to "
            "download it from Google Cloud Console and put it in the Emporio folder."
        )
    scopes = CLASSROOM_SCOPES if school_account else SCOPES
    flow = InstalledAppFlow.from_client_secrets_file(str(secrets), scopes)
    creds = flow.run_local_server(port=0, prompt="consent select_account")
    target = (
        settings.google_token_file.with_name("google_token_classroom.json")
        if school_account
        else settings.google_token_file
    )
    target.write_text(creds.to_json(), encoding="utf-8")
    if school_account:
        print("School account connected. Emporio will read Classroom from it.")
    else:
        print("Google connected. Emporio can now read your Gmail and Classroom.")


def is_connected() -> bool:
    try:
        _load_credentials()
        return True
    except Exception:
        return False


def _service(name: str, version: str):
    from googleapiclient.discovery import build

    kind = "classroom" if name == "classroom" else "gmail"
    return build(name, version, credentials=_load_credentials(kind), cache_discovery=False)


# ---------------------------------------------------------------- Gmail


def _header(headers: list[dict[str, str]], name: str) -> str:
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def _sender_name(raw: str) -> str:
    # "Ana Pérez <ana@x.com>" -> "Ana Pérez"
    m = re.match(r'\s*"?([^"<]+?)"?\s*<', raw)
    return m.group(1).strip() if m else raw.strip()


def _decode_part(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode(
        "utf-8", errors="replace"
    )


def _html_to_text(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()


def _body_text(payload: dict[str, Any]) -> str:
    """Prefer text/plain; fall back to text/html converted to text."""
    plain: list[str] = []
    htmls: list[str] = []

    def walk(part: dict[str, Any]) -> None:
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode_part(data))
        elif data and mime == "text/html":
            htmls.append(_decode_part(data))
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    if plain:
        return "\n".join(plain).strip()
    if htmls:
        return _html_to_text("\n".join(htmls))
    return ""


def list_emails(query: str = "is:unread in:inbox", max_results: int = 10) -> dict[str, Any]:
    svc = _service("gmail", "v1")
    max_results = max(1, min(int(max_results), 25))
    resp = (
        svc.users()
        .messages()
        .list(userId="me", q=query, maxResults=max_results)
        .execute()
    )
    ids = [m["id"] for m in resp.get("messages", [])]
    emails = []
    for mid in ids:
        msg = (
            svc.users()
            .messages()
            .get(
                userId="me",
                id=mid,
                format="metadata",
                metadataHeaders=["From", "Subject", "Date"],
            )
            .execute()
        )
        headers = msg.get("payload", {}).get("headers", [])
        emails.append(
            {
                "id": mid,
                "from": _sender_name(_header(headers, "From")),
                "subject": _header(headers, "Subject") or "(no subject)",
                "date": _header(headers, "Date"),
                "snippet": html.unescape(msg.get("snippet", "")),
                "unread": "UNREAD" in msg.get("labelIds", []),
            }
        )
    total = resp.get("resultSizeEstimate", len(emails))
    return {"query": query, "total_estimate": total, "emails": emails}


def read_email(message_id: str) -> dict[str, Any]:
    svc = _service("gmail", "v1")
    msg = svc.users().messages().get(userId="me", id=message_id, format="full").execute()
    payload = msg.get("payload", {})
    headers = payload.get("headers", [])
    body = _body_text(payload)
    if len(body) > 6000:
        body = body[:6000] + "\n[...message continues]"
    return {
        "from": _header(headers, "From"),
        "subject": _header(headers, "Subject"),
        "date": _header(headers, "Date"),
        "body": body,
    }


def unread_count() -> int:
    svc = _service("gmail", "v1")
    label = svc.users().labels().get(userId="me", id="INBOX").execute()
    return int(label.get("messagesUnread", 0))


# ------------------------------------------------------------ Classroom

_DONE_STATES = {"TURNED_IN", "RETURNED"}


def _due_datetime(work: dict[str, Any]) -> datetime | None:
    d = work.get("dueDate")
    if not d:
        return None
    t = work.get("dueTime", {}) or {}
    # Classroom stores due dates in UTC.
    return datetime(
        d["year"],
        d["month"],
        d["day"],
        t.get("hours", 23),
        t.get("minutes", 59),
        tzinfo=timezone.utc,
    )


def _list_all(request_fn, key: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    token = None
    while True:
        resp = request_fn(token).execute()
        items.extend(resp.get(key, []))
        token = resp.get("nextPageToken")
        if not token:
            return items


def _course_homework(course: dict[str, Any]) -> list[dict[str, Any]]:
    svc = _service("classroom", "v1")  # one client per thread: httplib2 isn't thread-safe
    cid = course["id"]
    works = _list_all(
        lambda tok: svc.courses()
        .courseWork()
        .list(courseId=cid, courseWorkStates=["PUBLISHED"], pageToken=tok, pageSize=100),
        "courseWork",
    )
    subs = _list_all(
        lambda tok: svc.courses()
        .courseWork()
        .studentSubmissions()
        .list(courseId=cid, courseWorkId="-", userId="me", pageToken=tok, pageSize=100),
        "studentSubmissions",
    )
    state_by_work = {s["courseWorkId"]: s for s in subs}
    out = []
    for w in works:
        sub = state_by_work.get(w["id"], {})
        state = sub.get("state", "NEW")
        out.append(
            {
                "id": f"{cid}:{w['id']}",
                "course": course.get("name", ""),
                "title": w.get("title", "(untitled)"),
                "description": (w.get("description") or "")[:400],
                "due": _due_datetime(w),
                "state": state,
                "late": bool(sub.get("late")),
                "done": state in _DONE_STATES,
                "link": w.get("alternateLink", ""),
            }
        )
    return out


def homework(days_ahead: int = 7, include_overdue: bool = True) -> dict[str, Any]:
    svc = _service("classroom", "v1")
    courses = _list_all(
        lambda tok: svc.courses().list(
            studentId="me", courseStates=["ACTIVE"], pageToken=tok, pageSize=100
        ),
        "courses",
    )
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_course_homework, courses))

    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=max(0, int(days_ahead)))
    pending, overdue, no_due = [], [], []
    for item in (i for group in results for i in group):
        if item["done"]:
            continue
        due = item["due"]
        if due is None:
            no_due.append(item)
        elif due < now:
            # Skip ancient leftovers older than 30 days: teachers often never close them.
            if include_overdue and due > now - timedelta(days=30):
                overdue.append(item)
        elif due <= horizon:
            pending.append(item)

    def fmt(item: dict[str, Any]) -> dict[str, Any]:
        due = item["due"]
        local = due.astimezone() if due else None
        return {
            "id": item["id"],
            "course": item["course"],
            "title": item["title"],
            "description": item["description"],
            "due_local": local.strftime("%A %d %B, %H:%M") if local else None,
            "due_iso": local.isoformat() if local else None,
            "status": item["state"],
            "link": item["link"],
        }

    pending.sort(key=lambda i: i["due"])
    overdue.sort(key=lambda i: i["due"])
    return {
        "today": date.today().isoformat(),
        "courses": [c.get("name", "") for c in courses],
        "due_soon": [fmt(i) for i in pending],
        "overdue": [fmt(i) for i in overdue],
        "no_due_date_count": len(no_due),
    }
