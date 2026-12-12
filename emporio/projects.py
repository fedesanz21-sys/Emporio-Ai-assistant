"""Fede's projects board: kept on this PC, managed by voice."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime
from typing import Any

from .config import settings

STATUSES = ("active", "paused", "done")

_SEED = [
    {
        "id": "emporio",
        "name": "Emporio",
        "description": "My personal AI assistant app for the PC.",
        "status": "active",
        "next_step": "Install v2 on the PC and try every feature by voice.",
        "deadline": "",
        "priority": "high",
        "link": "",
        "updated": date.today().isoformat(),
    }
]


def load() -> list[dict[str, Any]]:
    try:
        data = json.loads(settings.projects_file.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        save(_SEED)
        return [dict(p) for p in _SEED]
    except json.JSONDecodeError:
        return []


def save(items: list[dict[str, Any]]) -> None:
    settings.projects_file.write_text(
        json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def _find(items: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    q = name.strip().lower()
    exact = [p for p in items if p["name"].lower() == q]
    if exact:
        return exact[0]
    part = [p for p in items if q and (q in p["name"].lower() or p["name"].lower() in q)]
    return part[0] if len(part) == 1 else None


def manage(
    action: str,
    name: str,
    description: str = "",
    status: str = "",
    next_step: str = "",
    deadline: str = "",
    priority: str = "",
    link: str = "",
) -> str:
    items = load()
    action = action.lower()
    if action == "add":
        if _find(items, name):
            action = "update"
        else:
            items.append(
                {
                    "id": uuid.uuid4().hex[:8],
                    "name": name.strip(),
                    "description": description,
                    "status": status if status in STATUSES else "active",
                    "next_step": next_step,
                    "deadline": deadline,
                    "priority": priority or "normal",
                    "link": link,
                    "updated": date.today().isoformat(),
                }
            )
            save(items)
            return f"Added the project {name.strip()}."
    proj = _find(items, name)
    if not proj:
        names = ", ".join(p["name"] for p in items) or "none yet"
        return f"No project matches '{name}'. Current projects: {names}."
    if action == "remove":
        items.remove(proj)
        save(items)
        return f"Removed {proj['name']}."
    if action == "done":
        status = "done"
    for key, value in (
        ("description", description),
        ("status", status if status in STATUSES else ""),
        ("next_step", next_step),
        ("deadline", deadline),
        ("priority", priority),
        ("link", link),
    ):
        if value:
            proj[key] = value
    proj["updated"] = date.today().isoformat()
    save(items)
    return f"Updated {proj['name']}."


def _days_left(deadline: str) -> int | None:
    try:
        return (datetime.strptime(deadline, "%Y-%m-%d").date() - date.today()).days
    except ValueError:
        return None


def board() -> list[dict[str, Any]]:
    """Projects sorted the way you'd want to tackle them."""
    rank = {"high": 0, "normal": 1, "low": 2}
    out = []
    for p in load():
        days = _days_left(p.get("deadline", ""))
        out.append({**p, "days_left": days})
    out.sort(
        key=lambda p: (
            STATUSES.index(p.get("status", "active")) if p.get("status") in STATUSES else 0,
            p["days_left"] if p["days_left"] is not None else 9999,
            rank.get(p.get("priority", "normal"), 1),
        )
    )
    return out


def find_link(name: str) -> str | None:
    proj = _find(load(), name)
    return proj.get("link") if proj else None
