"""Buttons of the frameless app window, called from the page via window.pywebview.api,
and "Emporio, come back", which brings the window to the front in full screen."""

from __future__ import annotations

import logging
import sys

log = logging.getLogger("emporio.window")

_current: "WindowApi | None" = None  # the open window, for "come back"


class WindowApi:
    def __init__(self) -> None:
        global _current
        self.window = None  # set after the window is created
        self._maximized = False
        self._fullscreen = False
        _current = self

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
            self._fullscreen = not self.is_fullscreen() if sys.platform == "darwin" else not self._fullscreen

    def close(self) -> None:
        if self.window:
            self.window.destroy()

    # ------------------------------------------------------------ come back

    def is_fullscreen(self) -> bool:
        """Asks macOS itself (the window may have left full screen some other way)."""
        if sys.platform == "darwin" and self.window is not None:
            try:
                from webview.platforms.cocoa import BrowserView

                view = BrowserView.instances.get(self.window.uid)
                if view is not None:
                    return bool(view.window.styleMask() & (1 << 14))  # NSWindowStyleMaskFullScreen
            except Exception:
                log.debug("Couldn't ask macOS about full screen", exc_info=True)
        return self._fullscreen

    def bring_back(self) -> str:
        w = self.window
        if w is None:
            return "No window."
        try:
            w.restore()  # out of the Dock if it was minimized
        except Exception:
            log.debug("restore failed", exc_info=True)
        w.show()  # in front, even over other apps
        if not self.is_fullscreen():
            w.toggle_fullscreen()
            self._fullscreen = True
        return "Emporio is in front, full screen."


def bring_back() -> str:
    """'Emporio, come back': his window in front, full screen. In the browser version,
    his page opens again instead."""
    if _current is not None and _current.window is not None:
        return _current.bring_back()
    import webbrowser

    from .config import settings

    webbrowser.open(f"http://127.0.0.1:{settings.port}/")
    return "Opened Emporio in the browser."
