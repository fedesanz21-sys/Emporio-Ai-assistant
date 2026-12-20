"""Gmail and Google Classroom, read-only, through the official Google APIs."""

from __future__ import annotations

import base64
import html
import logging
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any

from .config import SCRIPT_EXT, settings

log = logging.getLogger("emporio.google")

GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]
SEND_SCOPE = GMAIL_SCOPES[1]
CLASSROOM_SCOPES = [
    "https://www.googleapis.com/auth/classroom.courses.readonly",
    "https://www.googleapis.com/auth/classroom.coursework.me.readonly",
    "https://www.googleapis.com/auth/classroom.announcements.readonly",
]
ANNOUNCEMENTS_SCOPE = CLASSROOM_SCOPES[-1]
SCOPES = GMAIL_SCOPES + CLASSROOM_SCOPES


def _token_file(kind: str):
    """Classroom can use its own sign-in, for when school is a different Google account."""
    school = settings.google_token_file.with_name("google_token_classroom.json")
    if kind == "classroom" and school.exists():
        return school, CLASSROOM_SCOPES
    return settings.google_token_file, SCOPES


class GoogleNotConnected(RuntimeError):
    pass


def friendly_error(exc: Exception) -> str:
    """Something Emporio can say out loud instead of a Python error."""
    if isinstance(exc, GoogleNotConnected):
        return str(exc)
    text = str(exc)
    low = text.lower()
    status = getattr(getattr(exc, "resp", None), "status", None)
    if ("insufficient" in low and "scope" in low) or "insufficientpermissions" in low:
        return ("Google didn't give me permission for that yet. Say 'connect my Gmail' and "
                "tick every box when you sign in.")
    if "has not been used in project" in low or "is disabled" in low:
        return ("The Gmail or Classroom service is switched off in your Google project. "
                f"Run connect_google.{SCRIPT_EXT} again, or enable it in Google Cloud.")
    if "invalid_grant" in low or "token has been expired or revoked" in low:
        return f"The Google sign-in expired. Say 'connect my Gmail' or run connect_google.{SCRIPT_EXT}."
    if "access_not_configured" in low or "access_denied" in low or "admin_policy_enforced" in low or (
        status == 403 and "classroom" in low
    ):
        return ("Google said no. If it's Classroom, your school blocks outside apps from it. "
                "Forward your school Gmail to your personal Gmail and I'll read Classroom "
                "from its emails instead.")
    if "access blocked" in low or "not completed the google verification" in low:
        return ("Google blocked the sign-in. In Google Cloud, Google Auth Platform, Audience: "
                "click Publish app, or add your email under Test users.")
    return text


def _load_credentials(kind: str = "gmail"):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    token_file, scopes = _token_file(kind)
    if not token_file.exists():
        raise GoogleNotConnected(
            "Gmail and Classroom aren't connected yet. Say 'connect my Gmail' "
            f"or run connect_google.{SCRIPT_EXT} once to set it up."
        )
    # Use the permissions this sign-in really has, so a token from an older version
    # (with fewer permissions) keeps working instead of failing to refresh.
    creds = Credentials.from_authorized_user_file(str(token_file))
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            token_file.write_text(creds.to_json(), encoding="utf-8")
        else:
            raise GoogleNotConnected(
                "The Google sign-in expired. Say 'connect my Gmail' "
                f"or run connect_google.{SCRIPT_EXT} again."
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
    # Google sometimes grants a newer name for a permission than the one asked for
    # (classroom.coursework.me -> classroom.student-submissions.me). Accept that
    # instead of failing the sign-in with "Scope has changed".
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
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


def has_client_file() -> bool:
    return settings.google_credentials_file.exists()


_connecting = threading.Lock()


def start_connect(school: bool = False) -> str:
    """Voice: "connect my Gmail". Sign in right away if the key file is there,
    otherwise open the step-by-step setup window.

    school=True signs in the school account that Classroom is on, when it's a
    different Google account than Gmail."""
    if not has_client_file():
        opened = _open_setup_window()
        if school and opened.startswith("I opened"):
            opened += " Do that with your Gmail first; it asks about your school account at the end."
        return opened
    if not _connecting.acquire(blocking=False):
        return "The Google sign-in page is already open in your browser."

    def run() -> None:
        from . import bus

        try:
            login(school_account=school)
            bus.emit({"type": "google_connected", "school": school})
        except BaseException as exc:  # SystemExit from login, or a closed browser tab
            log.warning("Google sign-in failed: %s", exc)
            bus.emit({"type": "google_connect_failed", "error": friendly_error(Exception(str(exc)))})
        finally:
            _connecting.release()

    threading.Thread(target=run, daemon=True, name="google-login").start()
    who = "your school account" if school else "your Gmail account"
    return (f"I opened Google's sign-in in your browser. Pick {who}, click "
            "Advanced then Go to Emporio if it warns you, and tick every box.")


def _open_setup_window() -> str:
    import subprocess

    from .config import IS_MAC, ROOT

    try:
        if IS_MAC:
            subprocess.Popen(["open", "-a", "Terminal", str(ROOT / "connect_google.command")])
        elif sys.platform == "win32":
            import os

            os.startfile(str(ROOT / "windows" / "connect_google.bat"))  # type: ignore[attr-defined]
        else:
            return f"Run connect_google.{SCRIPT_EXT} in the Emporio folder to set up Gmail and Classroom."
    except Exception as exc:
        log.warning("Couldn't open the Google setup: %s", exc)
        return f"I couldn't open it myself. Double-click connect_google.{SCRIPT_EXT} in the Emporio folder."
    return ("I opened the Gmail and Classroom setup. Follow the steps in that window; it opens "
            "each Google page for you and takes about five minutes, only once.")


def connect_reply_es(reply_en: str) -> str:
    low = reply_en.lower()
    if "already open" in low:
        return "Ya tienes abierto el inicio de sesión de Google en el navegador."
    if "setup" in low and "opened" in low:
        return ("Te abrí la configuración de Gmail y Classroom. Sigue los pasos de esa ventana; "
                "son unos cinco minutos, solo una vez.")
    if "sign-in" in low and "opened" in low:
        cuenta = "tu cuenta del cole" if "school" in low else "tu cuenta de Gmail"
        return (f"Te abrí Google en el navegador. Elige {cuenta}, dale a Avanzado y luego a "
                "Ir a Emporio si avisa, y marca todas las casillas.")
    return reply_en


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
    for mid, msg in zip(ids, _metadata(svc, ids)):
        if not msg:
            continue
        headers = msg.get("payload", {}).get("headers", [])
        labels = msg.get("labelIds", [])
        emails.append(
            {
                "id": mid,
                "from": _sender_name(_header(headers, "From")),
                "subject": _header(headers, "Subject") or "(no subject)",
                "date": _header(headers, "Date"),
                "when": _when(_header(headers, "Date")),
                "snippet": html.unescape(msg.get("snippet", "")),
                "unread": "UNREAD" in labels,
                "important": "IMPORTANT" in labels,
            }
        )
    total = resp.get("resultSizeEstimate", len(emails))
    return {"query": query, "total_estimate": total, "emails": emails}


def _metadata(svc: Any, ids: list[str]) -> list[dict[str, Any] | None]:
    """Headers of many emails: in one batched request when possible (much faster)."""
    def req(mid: str):
        return svc.users().messages().get(
            userId="me", id=mid, format="metadata", metadataHeaders=["From", "Subject", "Date"]
        )

    if not ids:
        return []
    if not hasattr(svc, "new_batch_http_request"):
        return [req(mid).execute() for mid in ids]
    results: dict[str, Any] = {}

    def done(request_id: str, response: Any, exception: Exception | None) -> None:
        results[request_id] = None if exception else response

    batch = svc.new_batch_http_request(callback=done)
    for mid in ids:
        batch.add(req(mid), request_id=mid)
    batch.execute()
    return [results.get(mid) for mid in ids]


def _when(raw_date: str) -> str:
    """'14:05' today, 'Yesterday', 'Mon', or '18 Dec'."""
    from email.utils import parsedate_to_datetime

    try:
        d = parsedate_to_datetime(raw_date).astimezone()
    except Exception:
        return ""
    today = date.today()
    if d.date() == today:
        return d.strftime("%H:%M")
    if d.date() == today - timedelta(days=1):
        return "Yesterday"
    if (today - d.date()).days < 7:
        return d.strftime("%a")
    return f"{d.day} {d.strftime('%b')}"


def unread_important_today() -> dict[str, Any]:
    """For the Gmail card: unread important emails that arrived today."""
    svc = _service("gmail", "v1")
    q = f"in:inbox is:unread is:important after:{date.today():%Y/%m/%d}"
    resp = svc.users().messages().list(userId="me", q=q, maxResults=100).execute()
    ids = [m["id"] for m in resp.get("messages", [])]
    senders: list[str] = []
    for msg in _metadata(svc, ids[:3]):
        if msg:
            name = _sender_name(_header(msg.get("payload", {}).get("headers", []), "From"))
            if name and name not in senders:
                senders.append(name)
    return {"count": len(ids), "senders": senders}


def gmail_overview(limit: int = 25) -> dict[str, Any]:
    """The big Gmail view: important and other emails from the inbox."""
    important = list_emails("in:inbox is:important", limit)["emails"]
    other = list_emails("in:inbox -is:important", limit)["emails"]
    return {"important": important, "other": other,
            "unread_important": sum(1 for e in important if e["unread"]),
            "updated": datetime.now().strftime("%H:%M")}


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


def latest_emails(max_results: int = 8) -> list[dict[str, Any]]:
    """The newest emails in the inbox, read or not (for the Gmail card)."""
    return list_emails("in:inbox", max_results)["emails"]


# ---------------------------------------------------------- sending mail
#
# Two steps, on purpose: draft_email shows and reads back the email; send_email only
# sends it after the user has spoken again (said "send it"). The AI can't do both
# in one go without the user hearing the draft first.

_draft: dict[str, Any] | None = None
_last_user_turn = 0.0


def note_user_turn() -> None:
    """Called each time the user says something to Emporio."""
    global _last_user_turn
    _last_user_turn = time.time()


_EMAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


def find_address(who: str) -> list[tuple[str, str]]:
    """'Ana' -> [('Ana Pérez', 'ana@x.com')], from people in your email."""
    who = who.strip()
    if _EMAIL.fullmatch(who):
        return [(who, who)]
    svc = _service("gmail", "v1")
    resp = (
        svc.users().messages()
        .list(userId="me", q=f'from:"{who}" OR to:"{who}"', maxResults=15)
        .execute()
    )
    found: dict[str, str] = {}
    words = [w for w in re.split(r"\s+", who.lower()) if w]
    for m in resp.get("messages", []):
        msg = svc.users().messages().get(
            userId="me", id=m["id"], format="metadata", metadataHeaders=["From", "To", "Cc"]
        ).execute()
        for h in msg.get("payload", {}).get("headers", []):
            for part in re.split(r",(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)", h.get("value", "")):
                addr = _EMAIL.search(part)
                if not addr:
                    continue
                name = _sender_name(part) if "<" in part else ""
                hay = (name + " " + addr.group(0)).lower()
                if all(w in hay for w in words):
                    found.setdefault(addr.group(0).lower(), name or addr.group(0))
    return [(name, addr) for addr, name in found.items()]


def can_send() -> bool:
    """Signed in with permission to send (sign-ins from before this need redoing)."""
    import json as _json

    try:
        data = _json.loads(settings.google_token_file.read_text(encoding="utf-8"))
    except Exception:
        return False
    scopes = data.get("scopes") or []
    if isinstance(scopes, str):
        scopes = scopes.split()
    return SEND_SCOPE in scopes


def draft_email(to: str, subject: str, body: str, reply_to_id: str = "") -> dict[str, Any]:
    """Prepare an email and show it. Nothing is sent here."""
    global _draft
    _load_credentials()  # not connected at all -> GoogleNotConnected
    if not can_send():
        return {"ok": False, "error": "I can read your Gmail but don't have permission to send yet. "
                                      "Say 'connect my Gmail' once more and tick every box, "
                                      "including 'Send email on your behalf'."}
    thread_id, in_reply_to = "", ""
    if reply_to_id:
        svc = _service("gmail", "v1")
        orig = svc.users().messages().get(
            userId="me", id=reply_to_id, format="metadata",
            metadataHeaders=["From", "Subject", "Message-ID", "Reply-To"],
        ).execute()
        headers = orig.get("payload", {}).get("headers", [])
        to = to or _header(headers, "Reply-To") or _header(headers, "From")
        old_subject = _header(headers, "Subject")
        subject = subject or (old_subject if old_subject.lower().startswith("re:") else f"Re: {old_subject}")
        thread_id, in_reply_to = orig.get("threadId", ""), _header(headers, "Message-ID")
    addr_match = _EMAIL.search(to or "")
    if addr_match and ("<" in to or _EMAIL.fullmatch(to.strip())):
        name, address = _sender_name(to) if "<" in to else to.strip(), addr_match.group(0)
    else:
        options = find_address(to)
        if not options:
            return {"ok": False, "error": f"I couldn't find an email address for {to} in your mail. "
                                          "Ask the user for the address."}
        if len(options) > 1:
            return {"ok": False, "error": "More than one person matches. Ask which one.",
                    "matches": [f"{n} <{a}>" for n, a in options[:5]]}
        name, address = options[0]
    _draft = {"to_name": name, "to": address, "subject": subject.strip(), "body": body.strip(),
              "thread_id": thread_id, "in_reply_to": in_reply_to, "at": time.time(),
              "status": "draft"}
    return {"ok": True, "draft": {k: _draft[k] for k in ("to_name", "to", "subject", "body")},
            "next": "Read it back briefly and ask if you should send it. Only call send_email "
                    "after the user says yes."}


def send_email() -> dict[str, Any]:
    """Send the email draft_email prepared, once the user has said to."""
    global _draft
    import email.message

    d = _draft
    if not d or d.get("status") != "draft":
        return {"ok": False, "error": "There's no email waiting to be sent. Make one with draft_email first."}
    if _last_user_turn <= d["at"]:
        return {"ok": False, "error": "The user hasn't confirmed yet. Read the draft back and wait "
                                      "for them to say send it."}
    msg = email.message.EmailMessage()
    from email.headerregistry import Address

    name = d["to_name"] if d["to_name"] != d["to"] else ""
    msg["To"] = Address(display_name=name, addr_spec=d["to"])
    msg["Subject"] = d["subject"]
    if d["in_reply_to"]:
        msg["In-Reply-To"] = d["in_reply_to"]
        msg["References"] = d["in_reply_to"]
    msg.set_content(d["body"])
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    payload: dict[str, Any] = {"raw": raw}
    if d["thread_id"]:
        payload["threadId"] = d["thread_id"]
    _service("gmail", "v1").users().messages().send(userId="me", body=payload).execute()
    d["status"] = "sent"
    return {"ok": True, "sent_to": f'{d["to_name"]} <{d["to"]}>', "subject": d["subject"]}


def cancel_email() -> str:
    global _draft
    if _draft and _draft.get("status") == "draft":
        _draft["status"] = "cancelled"
        return "Cancelled. Nothing was sent."
    return "There was no email waiting."


def current_draft() -> dict[str, Any] | None:
    return dict(_draft) if _draft else None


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


def _classroom_emails(days: int, limit: int = 30) -> list[dict[str, Any]]:
    """Classroom's notification emails in Gmail, with their text."""
    from . import classroom_mail

    svc = _service("gmail", "v1")
    resp = (
        svc.users()
        .messages()
        .list(userId="me", q=classroom_mail.QUERY.format(days=days), maxResults=limit)
        .execute()
    )
    out = []
    for m in resp.get("messages", []):
        msg = svc.users().messages().get(userId="me", id=m["id"], format="full").execute()
        payload = msg.get("payload", {})
        headers = payload.get("headers", [])
        out.append({
            "id": m["id"],
            "from": _sender_name(_header(headers, "From")),
            "subject": _header(headers, "Subject"),
            "date": _header(headers, "Date"),
            "snippet": html.unescape(msg.get("snippet", "")),
            "body": _body_text(payload)[:3000],
        })
    return out


def _homework_from_mail(days_ahead: int) -> dict[str, Any]:
    from . import classroom_mail

    return classroom_mail.homework(_classroom_emails(45), days_ahead)


def _use_mail_instead(api_call, mail_call):
    """Classroom itself first; its emails when the school blocks it or there are no classes."""
    source = settings.classroom_source
    if source == "email":
        return mail_call()
    if source == "classroom":
        return api_call()
    try:
        result = api_call()
    except GoogleNotConnected:
        raise
    except Exception as exc:
        log.info("Classroom itself didn't answer (%s); reading its emails instead.", exc)
        try:
            return mail_call()
        except Exception:
            raise exc from None
    if result.get("courses") or result.get("posts"):
        return result
    try:
        mail = mail_call()
    except Exception:
        return result
    return mail if (mail.get("courses") or mail.get("posts") or mail.get("due_soon")) else result


def homework(days_ahead: int = 7, include_overdue: bool = True) -> dict[str, Any]:
    from . import classroom_browser

    source = settings.classroom_source
    # Signed in to Classroom in Emporio's Chrome ("check my Classroom"): read it there.
    if source == "browser" or (source == "auto" and classroom_browser.has_signed_in()):
        return classroom_browser.homework(days_ahead)
    result = _use_mail_instead(
        lambda: _homework_api(days_ahead, include_overdue),
        lambda: _homework_from_mail(days_ahead),
    )
    if not result.get("courses") and not result.get("due_soon"):
        result["hint"] = ("Classroom isn't readable here yet. Tell the user to say "
                          "'Emporio, check my Classroom' to read it through Chrome.")
    return result


def _homework_api(days_ahead: int = 7, include_overdue: bool = True) -> dict[str, Any]:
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


def _course_posts(course: dict[str, Any], since: datetime) -> list[dict[str, Any]]:
    svc = _service("classroom", "v1")
    resp = (
        svc.courses()
        .announcements()
        .list(courseId=course["id"], announcementStates=["PUBLISHED"],
              orderBy="updateTime desc", pageSize=5)
        .execute()
    )
    out = []
    for a in resp.get("announcements", []):
        stamp = a.get("updateTime") or a.get("creationTime") or ""
        try:
            when = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if when < since:
            continue
        out.append({
            "course": course.get("name", ""),
            "text": (a.get("text") or "")[:600],
            "when": when,
            "link": a.get("alternateLink", ""),
        })
    return out


def class_posts(days_back: int = 3, course: str = "") -> dict[str, Any]:
    """What teachers posted in the class stream lately (announcements)."""
    from . import classroom_mail

    days = max(1, int(days_back or 3))
    return _use_mail_instead(
        lambda: _class_posts_api(days, course),
        lambda: classroom_mail.posts(_classroom_emails(days + 1), days, course),
    )


def _class_posts_api(days_back: int = 3, course: str = "") -> dict[str, Any]:
    svc = _service("classroom", "v1")
    courses = _list_all(
        lambda tok: svc.courses().list(
            studentId="me", courseStates=["ACTIVE"], pageToken=tok, pageSize=100
        ),
        "courses",
    )
    if course:
        wanted = course.lower()
        picked = [c for c in courses if wanted in c.get("name", "").lower()]
        courses = picked or courses
    since = datetime.now(timezone.utc) - timedelta(days=max(1, int(days_back or 3)))
    with ThreadPoolExecutor(max_workers=6) as pool:
        groups = list(pool.map(lambda c: _course_posts(c, since), courses))
    posts = sorted((p for g in groups for p in g), key=lambda p: p["when"], reverse=True)
    return {
        "days_back": int(days_back or 3),
        "posts": [
            {**p, "when": p["when"].astimezone().strftime("%A %d %B, %H:%M")} for p in posts[:12]
        ],
    }
