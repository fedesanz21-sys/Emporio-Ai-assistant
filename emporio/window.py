"""Buttons of the frameless app window, called from the page via window.pywebview.api."""

from __future__ import annotations


class WindowApi:
    def __init__(self) -> None:
        self.window = None  # set after the window is created
        self._maximized = False

    def minimize(self) -> None:
        if self.window:
            self.window.minimize()

    def toggle_maximize(self) -> None:
        if not self.window:
            return
        if self._maximized:
            self.window.restore()
        else:
            self.window.maximize()
        self._maximized = not self._maximized

    def toggle_fullscreen(self) -> None:
        if self.window:
            self.window.toggle_fullscreen()

    def close(self) -> None:
        if self.window:
            self.window.destroy()
