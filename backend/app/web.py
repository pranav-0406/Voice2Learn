"""Serves the built pages from the same address as the API.

One address means no cross-origin setup, and one certificate covers the page, the microphone
permission and the API. During development Vite serves the pages instead.
"""

from pathlib import Path

from fastapi import FastAPI
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# The browser itself refuses any request to another address, whatever the page asks for.
PAGE_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'self'"
    ),
    "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class WebPages(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            is_page = "." not in path.rsplit("/", 1)[-1] and not path.replace("\\", "/").startswith("api/")
            if error.status_code != 404 or not is_page:
                raise
            # "/quiz" is a page inside the app, so a reload there needs the app.
            response = await super().get_response("index.html", scope)
        response.headers.update(PAGE_HEADERS)
        # File names in "assets" change with their content. The rest is checked on every visit.
        named_by_content = path.replace("\\", "/").startswith("assets/") and response.status_code == 200
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if named_by_content else "no-cache"
        return response


class PrivateReplies:
    """Replies hold a learner's name and progress, so no browser or proxy may keep a copy."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def private(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        is_api = scope["type"] == "http" and scope["path"].startswith("/api/")
        await self._app(scope, receive, private if is_api else send)


def add_web_pages(app: FastAPI, folder: Path | None) -> None:
    """Call this last. It answers every address that no API route has taken."""
    if folder is not None and (folder / "index.html").is_file():
        app.mount("/", WebPages(directory=folder, html=True), name="web")
