"""Classroom through a browser: "Emporio, check my Classroom".

For schools that block outside apps from Classroom. Emporio keeps his own Chrome
profile (in the data folder) where you sign in to your school account once.
After that he opens Classroom's To-do pages in that Chrome without a window
(headless), reads the assignments of your classes (only the ones whose name
matches CLASSROOM_CLASSES, "4º ESO" by default), closes it again, and fills the
Classroom card: class, task, what it's about, when it's due, and a link.

It talks to Chrome over its DevTools connection on this computer only. It only
reads the pages, exactly as you'd see them; it never clicks "Turn in" or changes
anything.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests

from .config import DATA_DIR, IS_MAC, settings

log = logging.getLogger("emporio.classroom_browser")

PORT = 9334
PROFILE_DIR = DATA_DIR / "classroom-chrome"
CACHE_FILE = DATA_DIR / "classroom_browser.json"
BASE = "https://classroom.google.com/u/0/"
PAGES = {"assigned": BASE + "a/not-turned-in/all", "missing": BASE + "a/missing/all"}
SIGN_IN_URL = BASE + "h"
STALE_AFTER = timedelta(minutes=45)

_lock = threading.Lock()
_headless_proc: subprocess.Popen | None = None


class NeedsSignIn(RuntimeError):
    pass


class NoChrome(RuntimeError):
    pass


# ---------------------------------------------------------------- Chrome


def chrome_path() -> str | None:
    if IS_MAC:
        names = ["Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"]
        roots = [Path("/Applications"), Path.home() / "Applications"]
        for name in names:
            for root in roots:
                exe = root / f"{name}.app" / "Contents" / "MacOS" / name
                if exe.exists():
                    return str(exe)
        return None
    if sys.platform == "win32":
        bases = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        rels = [r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                r"BraveSoftware\Brave-Browser\Application\brave.exe"]
        for base in bases:
            for rel in rels:
                exe = Path(base) / rel
                if base and exe.exists():
                    return str(exe)
        return None
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _debug_url() -> str:
    return f"http://127.0.0.1:{PORT}"


def _running() -> bool:
    try:
        return requests.get(_debug_url() + "/json/version", timeout=0.7).ok
    except requests.RequestException:
        return False


def _launch(headless: bool, url: str = "about:blank") -> subprocess.Popen:
    exe = chrome_path()
    if not exe:
        raise NoChrome("Google Chrome isn't installed. Get it from google.com/chrome and try again.")
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    args = [exe, f"--user-data-dir={PROFILE_DIR}", f"--remote-debugging-port={PORT}",
            "--remote-allow-origins=http://127.0.0.1", "--no-first-run",
            "--no-default-browser-check", "--disable-features=Translate"]
    if sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0:
        args.append("--no-sandbox")  # Chrome refuses to run as root otherwise
    if headless:
        args += ["--headless=new", "--window-size=1280,2000", "--mute-audio"]
    else:
        args += ["--window-size=1100,850"]
    args.append(url)
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        if _running():
            return proc
        if proc.poll() is not None:
            break
        time.sleep(0.25)
    raise RuntimeError("Chrome didn't start. Close any Emporio Chrome window and try again.")


def _stop_headless() -> None:
    global _headless_proc
    proc, _headless_proc = _headless_proc, None
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def open_visible(url: str = SIGN_IN_URL) -> None:
    """Show Emporio's Chrome (to sign in, or to open a task)."""
    _stop_headless()
    if _running():
        try:
            requests.put(_debug_url() + "/json/new?" + url, timeout=3)
            return
        except requests.RequestException:
            pass
    _launch(headless=False, url=url)


# ------------------------------------------------------------ DevTools


class _Page:
    """The few DevTools calls needed to load a page and read it."""

    def __init__(self, ws_url: str):
        from websockets.sync.client import connect

        # __enter__ = the context-manager form newer websockets versions expect.
        self.ws = connect(ws_url, max_size=None, open_timeout=5,
                          origin="http://127.0.0.1").__enter__()
        self.n = 0

    def call(self, method: str, timeout: float = 15, **params: Any) -> dict[str, Any]:
        self.n += 1
        my_id = self.n
        self.ws.send(json.dumps({"id": my_id, "method": method, "params": params}))
        end = time.time() + timeout
        while time.time() < end:
            msg = json.loads(self.ws.recv(timeout=max(0.1, end - time.time())))
            if msg.get("id") == my_id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})
        raise TimeoutError(method)

    def eval(self, expression: str) -> Any:
        res = self.call("Runtime.evaluate", expression=expression, returnByValue=True,
                        awaitPromise=True)
        return res.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def _open_tab() -> tuple[_Page, str]:
    resp = requests.put(_debug_url() + "/json/new?about:blank", timeout=5)
    target = resp.json()
    return _Page(target["webSocketDebuggerUrl"]), target["id"]


def _close_tab(target_id: str) -> None:
    try:
        requests.get(f"{_debug_url()}/json/close/{target_id}", timeout=3)
    except requests.RequestException:
        pass


# Reads the To-do list as it shows on screen: every link to a piece of classwork,
# with its visible lines of text and the section heading above it.
_READ_JS = r"""
(async () => {
  const sleep = (ms) => new Promise(r => setTimeout(r, ms));
  // Open collapsed sections ("Later", "No due date"...) and load everything.
  for (let round = 0; round < 3; round++) {
    for (const b of document.querySelectorAll('[aria-expanded="false"]')) {
      if (b.closest('header, nav, [role="navigation"], [role="banner"]')) continue;
      const t = (b.innerText || '').trim();
      if (t.length > 0 && t.length < 60) { try { b.click(); } catch (e) {} }
    }
    window.scrollTo(0, document.body.scrollHeight);
    for (const el of document.querySelectorAll('main, [role="main"]')) el.scrollTop = el.scrollHeight;
    await sleep(600);
  }
  const heading = (node) => {
    for (let n = node, hops = 0; n && hops < 8; n = n.parentElement, hops++) {
      for (let p = n.previousElementSibling, k = 0; p && k < 40; p = p.previousElementSibling, k++) {
        if (/^H[1-6]$/.test(p.tagName) || p.getAttribute('role') === 'heading') return p.innerText.trim();
        const h = p.querySelector && p.querySelector('h1,h2,h3,h4,[role="heading"]');
        if (h) return h.innerText.trim();
      }
    }
    return '';
  };
  const seen = new Set(), items = [];
  for (const a of document.querySelectorAll('a[href]')) {
    const href = a.href;
    if (!/\/c\/[^/?#]+\/(a|sa|mc|q|m)\/[^/?#]+/.test(href) || seen.has(href)) continue;
    seen.add(href);
    let text = (a.innerText || '').trim();
    const box = a.closest('li') || a.parentElement;
    if (box && (box.innerText || '').trim().length > text.length && (box.innerText || '').length < 600)
      text = box.innerText.trim();
    items.push({ href, lines: text.split('\n').map(s => s.trim()).filter(Boolean), section: heading(box || a) });
  }
  return { url: location.href, title: document.title, items,
           text: (document.body.innerText || '').slice(0, 6000) };
})()
"""


def _read(page: _Page, url: str) -> dict[str, Any]:
    page.call("Page.navigate", url=url)
    end = time.time() + 25
    last: dict[str, Any] = {}
    while time.time() < end:
        time.sleep(0.8)
        try:
            href = page.eval("location.href") or ""
        except Exception:
            continue
        if "accounts.google.com" in href or "/signin" in href or "ServiceLogin" in href:
            raise NeedsSignIn("Sign in to Classroom first.")
        # Signed out, Classroom sends you to its info page on another site.
        if href.startswith("http") and urlparse(href).netloc != urlparse(url).netloc and \
                page.eval("document.readyState") == "complete":
            raise NeedsSignIn("Sign in to Classroom first.")
        ready = page.eval("document.readyState === 'complete' && "
                          "document.querySelectorAll('a[href*=\"/c/\"]').length")
        if ready:
            time.sleep(1.2)  # let the list finish drawing
            last = page.eval(_READ_JS) or {}
            return last
        empty = page.eval("document.readyState === 'complete' && "
                          "/(no (work|assignments)|nada|no hay|all caught up|al d[ií]a|"
                          "sin tareas)/i.test(document.body.innerText || '')")
        if empty and time.time() > end - 20:
            return {"url": url, "items": []}
    return last or {"url": url, "items": []}


# ------------------------------------------------------------- reading


def norm(text: str) -> str:
    """'4º de ESO B' -> '4esob': to match class names however they're written."""
    text = re.sub(r"[º°ª]", "", text.lower())  # before NFKD, which turns º into o
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"\bde\b", "", text)
    return re.sub(r"[^a-z0-9]", "", text)


from .classroom_mail import _MONTHS  # noqa: E402  (month names and abbreviations, en + es)

_WEEKDAYS = {
    "mon": 0, "lun": 0, "tue": 1, "mar": 1, "wed": 2, "mie": 2, "mié": 2, "thu": 3, "jue": 3,
    "fri": 4, "vie": 4, "sat": 5, "sab": 5, "sáb": 5, "sun": 6, "dom": 6,
}
_DUE_WORDS = re.compile(r"^(?:due|fecha de entrega|fecha l[ií]mite|entrega|vence|vencimiento)\b", re.I)
_TIME = re.compile(r"(\d{1,2})[:.](\d\d)\s*([ap]\.?\s?m\.?)?", re.I)
_GENERIC = {"assignment", "tarea", "question", "pregunta", "material", "quiz", "cuestionario",
            "quiz assignment", "tarea con cuestionario", "assigned", "asignada", "missing",
            "pendiente", "con retraso", "late", "done late"}


def parse_due(text: str, now: datetime | None = None, past: bool = False) -> datetime | None:
    """'Fecha de entrega: mañana, 23:59', 'Due Tuesday, 11:59 PM', 'Due Dec 22'."""
    now = now or datetime.now()
    low = unicodedata.normalize("NFC", text.lower())
    low = _DUE_WORDS.sub("", low).strip(" :")
    day: date | None = None
    if re.search(r"\b(today|hoy)\b", low):
        day = now.date()
    elif re.search(r"\b(tomorrow|ma[nñ]ana)\b", low):
        day = now.date() + timedelta(days=1)
    elif re.search(r"\b(yesterday|ayer)\b", low):
        day = now.date() - timedelta(days=1)
    else:
        month = day_n = year = None
        m = re.search(r"\b(\d{1,2})\s*(?:de\s+)?([a-z]{3,})\b\.?(?:,?\s+(?:de\s+)?(20\d\d))?", low)
        if m and m.group(2) in _MONTHS:
            day_n, month, year = int(m.group(1)), _MONTHS[m.group(2)], m.group(3)
        else:
            # 'Dec 22' (but not 'mar 23:59', which is Tuesday at 23:59)
            m = re.search(r"\b([a-z]{3,})\b\.?\s+(\d{1,2})(?![:.\d])(?:,?\s+(20\d\d))?", low)
            if m and m.group(1) in _MONTHS:
                day_n, month, year = int(m.group(2)), _MONTHS[m.group(1)], m.group(3)
        if month:
            y = int(year) if year else now.year
            try:
                day = date(y, month, day_n)
            except ValueError:
                return None
            if not year and not past and day < now.date() - timedelta(days=60):
                day = date(y + 1, month, day_n)
            if not year and past and day > now.date() + timedelta(days=30):
                day = date(y - 1, month, day_n)
        else:
            w = re.search(r"\b(mon|tue|wed|thu|fri|sat|sun|lun|mar|mi[eé]|jue|vie|s[aá]b|dom)[a-zéá]*\b", low)
            if w:
                key = w.group(1)
                target = _WEEKDAYS.get(key, _WEEKDAYS.get(key.replace("é", "e").replace("á", "a")))
                if target is not None:
                    delta = (target - now.weekday()) % 7
                    if past:
                        delta = -((now.weekday() - target) % 7)
                    day = now.date() + timedelta(days=delta)
    if day is None:
        return None
    hour, minute = 23, 59
    t = _TIME.search(low)
    if t:
        hour, minute = int(t.group(1)), int(t.group(2))
        ap = (t.group(3) or "").replace(".", "").replace(" ", "")
        if ap == "pm" and hour < 12:
            hour += 12
        elif ap == "am" and hour == 12:
            hour = 0
        if hour > 23 or minute > 59:
            hour, minute = 23, 59
    return datetime(day.year, day.month, day.day, hour, minute)


def _looks_like_due(line: str) -> bool:
    low = line.lower()
    return bool(_DUE_WORDS.search(low) or _TIME.search(low) or re.fullmatch(
        r"(today|tomorrow|yesterday|hoy|ma[nñ]ana|ayer)\b.*", low))


def parse_item(raw: dict[str, Any], class_filter: str, overdue: bool) -> dict[str, Any] | None:
    lines = [l for l in raw.get("lines", []) if l]
    if not lines:
        return None
    wanted = norm(class_filter)
    due_line = next((l for l in lines if _looks_like_due(l)), "")
    course = next((l for l in lines if wanted and wanted in norm(l)), "")
    rest = [l for l in lines if l not in (due_line, course) and l.lower() not in _GENERIC]
    if not course and len(rest) >= 2:
        course = rest[1]
    title = rest[0] if rest else lines[0]
    due = parse_due(due_line, past=overdue) if due_line else None
    return {
        "id": "web:" + re.sub(r"[?#].*$", "", raw.get("href", "")).rstrip("/"),
        "course": course,
        "title": title,
        "description": " · ".join(l for l in rest[1:] if l != course)[:300],
        "due": due,
        "due_text": due_line,
        "section": raw.get("section", ""),
        "link": raw.get("href", ""),
        "all_text": " ".join(lines),
    }


def build(assigned: list[dict[str, Any]], missing: list[dict[str, Any]],
          class_filter: str, days_ahead: int = 7) -> dict[str, Any]:
    items = [i for i in (parse_item(r, class_filter, False) for r in assigned) if i]
    late = [i for i in (parse_item(r, class_filter, True) for r in missing) if i]
    wanted = norm(class_filter)
    note = ""
    if wanted:
        keep = lambda i: wanted in norm(i["course"] + " " + i["all_text"])  # noqa: E731
        f_items, f_late = [i for i in items if keep(i)], [i for i in late if keep(i)]
        if (items or late) and not (f_items or f_late):
            note = f"No class name matched '{class_filter}', so this shows every class."
        else:
            items, late = f_items, f_late
    late_ids = {i["id"] for i in late}
    items = [i for i in items if i["id"] not in late_ids]

    def fmt(i: dict[str, Any]) -> dict[str, Any]:
        due = i["due"].astimezone() if i["due"] else None
        return {
            "id": i["id"], "course": i["course"], "title": i["title"],
            "description": i["description"],
            "due_local": due.strftime("%A %d %B, %H:%M") if due else (i["due_text"] or None),
            "due_iso": due.isoformat() if due else None,
            "due_text": i["due_text"], "status": "assigned", "link": i["link"],
        }

    now = datetime.now()
    horizon = now + timedelta(days=max(0, int(days_ahead)))
    soon = sorted((i for i in items if i["due"] and i["due"] <= horizon),
                  key=lambda i: i["due"])
    later = sorted((i for i in items if i["due"] and i["due"] > horizon), key=lambda i: i["due"])
    undated = [i for i in items if not i["due"]]
    late.sort(key=lambda i: i["due"] or now)
    return {
        "today": date.today().isoformat(),
        "source": "browser",
        "updated": datetime.now().strftime("%H:%M"),
        "class_filter": class_filter,
        "note": note,
        "courses": sorted({i["course"] for i in items + late if i["course"]}),
        "due_soon": [fmt(i) for i in soon + undated],
        "later": [fmt(i) for i in later],
        "overdue": [fmt(i) for i in late],
        "no_due_date_count": len(undated),
    }


# ---------------------------------------------------------------- public


def scrape(days_ahead: int = 7) -> dict[str, Any]:
    """Read Classroom now. Raises NeedsSignIn (and shows Chrome) if not signed in."""
    global _headless_proc
    with _lock:
        started_here = False
        if not _running():
            _headless_proc = _launch(headless=True)
            started_here = True
        page, target = _open_tab()
        try:
            page.call("Page.enable")
            first = _read(page, PAGES["assigned"])
            second = _read(page, PAGES["missing"])
            assigned, missing = first.get("items", []), second.get("items", [])
            _save_last_read(first, second)
        except NeedsSignIn:
            page.close()
            _close_tab(target)
            if started_here:
                _stop_headless()
            open_visible(SIGN_IN_URL)
            _save({"needs_sign_in": True})
            raise
        finally:
            page.close()
        _close_tab(target)
        if started_here:
            _stop_headless()
    result = build(assigned, missing, settings.classroom_classes, days_ahead)
    _save({"needs_sign_in": False, "homework": result, "at": time.time()})
    return result


LAST_READ_FILE = DATA_DIR / "classroom_last_read.txt"


def _save_last_read(*pages: dict[str, Any]) -> None:
    """What the pages looked like, to fix the reading if Classroom changes its layout."""
    try:
        parts = []
        for p in pages:
            parts.append(f"=== {p.get('url', '')} ({len(p.get('items', []))} tasks found)\n")
            parts.append(json.dumps(p.get("items", []), ensure_ascii=False, indent=1))
            parts.append("\n--- page text ---\n" + str(p.get("text", "")) + "\n\n")
        LAST_READ_FILE.write_text("".join(parts), encoding="utf-8")
    except Exception:
        log.exception("Couldn't save the last Classroom read")


def _save(data: dict[str, Any]) -> None:
    try:
        old = load() or {}
        old.update(data)
        CACHE_FILE.write_text(json.dumps(old, ensure_ascii=False, default=str), encoding="utf-8")
    except Exception:
        log.exception("Couldn't save the Classroom list")


def load() -> dict[str, Any] | None:
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def cached(max_age: timedelta | None = None) -> dict[str, Any] | None:
    data = load() or {}
    hw = data.get("homework")
    if not hw:
        return None
    if max_age is not None and time.time() - float(data.get("at", 0)) > max_age.total_seconds():
        return None
    return hw


def has_signed_in() -> bool:
    data = load() or {}
    return bool(data.get("homework")) and not data.get("needs_sign_in")


def homework(days_ahead: int = 7, fresh: bool = False) -> dict[str, Any]:
    """The Classroom list: read again if asked (or old), otherwise the saved one."""
    if not fresh:
        hw = cached(STALE_AFTER)
        if hw:
            return hw
    if not chrome_path():
        raise NoChrome("Google Chrome isn't installed. Get it from google.com/chrome and try again.")
    try:
        return scrape(days_ahead)
    except NeedsSignIn:
        raise
    except Exception:
        hw = cached()
        if hw:
            log.exception("Reading Classroom failed; using the last list")
            return hw
        raise


def summary(hw: dict[str, Any]) -> str:
    """What he says after "check my Classroom"."""
    name = settings.user_name
    due, late = hw.get("due_soon", []), hw.get("overdue", [])
    if not due and not late:
        if hw.get("later"):
            return f"Nothing due this week, {name}. Next up: {hw['later'][0]['title']}."
        return f"You're all clear on Classroom, {name}. Nothing to do."

    def say(i: dict[str, Any]) -> str:
        when = ""
        if i.get("due_iso"):
            d = datetime.fromisoformat(i["due_iso"])
            days = (d.date() - date.today()).days
            when = ("today" if days == 0 else "tomorrow" if days == 1 else
                    f"on {d.strftime('%A')}" if 1 < days < 7 else d.strftime("%d %B"))
            when = f", due {when}"
        course = f" for {i['course']}" if i.get("course") else ""
        return f"{i['title']}{course}{when}"

    parts = []
    if late:
        parts.append(f"{len(late)} overdue: " + "; ".join(say(i) for i in late[:2]))
    if due:
        parts.append(f"{len(due)} to do: " + "; ".join(say(i) for i in due[:3]))
    return f"{name}, Classroom says " + ". ".join(parts) + ". It's all on the Classroom card."


def check_and_report() -> str:
    """'Check my Classroom': read it now, then say what's due and fill the card.
    Runs in the background while he says "Checking Classroom"."""
    from . import bus

    try:
        hw = scrape()
    except NeedsSignIn:
        text = (f"I opened Classroom in a Chrome window, {settings.user_name}. Sign in there "
                "with your school account once, then say: check my Classroom.")
        bus.emit({"type": "classroom_checked", "text": text})
        return text
    except NoChrome as exc:
        bus.emit({"type": "classroom_checked", "text": str(exc)})
        return str(exc)
    except Exception as exc:
        log.exception("Reading Classroom failed")
        text = "I couldn't read Classroom right now. Try again in a minute."
        bus.emit({"type": "classroom_checked", "text": text, "homework": cached()})
        return f"ERROR: {exc}"
    text = summary(hw)
    if hw.get("note"):
        text += " " + hw["note"]
    bus.emit({"type": "classroom_checked", "text": text, "homework": hw})
    return text
