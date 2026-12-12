"""A tiny bridge so tools can push things to the screen (charts, panels, theme)."""

from __future__ import annotations

from typing import Any, Callable

_emit: Callable[[dict[str, Any]], None] | None = None


def connect(emit: Callable[[dict[str, Any]], None]) -> None:
    global _emit
    _emit = emit


def emit(payload: dict[str, Any]) -> None:
    if _emit:
        _emit(payload)
