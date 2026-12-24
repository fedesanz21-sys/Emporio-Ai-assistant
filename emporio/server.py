"""Local web server for the UI (only reachable from this PC)."""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .config import UI_DIR
from .core import Emporio

log = logging.getLogger("emporio.server")


class _FreshStatic(StaticFiles):
    """Make the window re-check the design files, so an update shows up right away."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_app(emporio: Emporio) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        emporio.loop = asyncio.get_running_loop()
        emporio.start()
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/")
    async def index():
        return FileResponse(UI_DIR / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/music/art")
    async def music_art(v: str = ""):
        # Only ever the cover of the song playing now or next: not a way to fetch any address.
        found = await asyncio.to_thread(emporio.music_art, v)
        if not found:
            return Response(status_code=404)
        data, kind = found
        return Response(content=data, media_type=kind, headers={"Cache-Control": "max-age=3600"})

    app.mount("/ui", _FreshStatic(directory=UI_DIR), name="ui")

    @app.websocket("/ws")
    async def ws(socket: WebSocket):
        # Only the app's own page may connect (blocks other websites on this PC).
        origin = socket.headers.get("origin", "")
        if origin and not origin.startswith(("http://127.0.0.1", "http://localhost")):
            await socket.close(code=1008)
            return
        await socket.accept()
        emporio.clients.add(socket)
        await socket.send_text(json.dumps(emporio.snapshot(), default=str))
        try:
            while True:
                raw = await socket.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(msg, dict):
                    emporio.handle_ui(msg)
        except WebSocketDisconnect:
            pass
        finally:
            emporio.clients.discard(socket)

    return app
