"""The browser screens (stage-2.md "Screens", stage-3.md "Executives", stage-4.md "Investors"; decisions D-49 to D-55,
D-74, D-96).

One client-side application, plain HTML, CSS and JavaScript with no build step, served from
``app/static``. Every screen route answers the same HTML document; the script reads the path and
renders the screen from the public API. ``/dossiers/{domain}`` is shared with the API: it answers the
document only when the request's ``Accept`` header lists ``text/html``.
"""

from __future__ import annotations

from pathlib import Path

from starlette.requests import Request
from starlette.responses import FileResponse, Response

from app.http import not_found

STATIC = Path(__file__).parent / "static"
ASSETS = {"app.js": "text/javascript; charset=utf-8", "app.css": "text/css; charset=utf-8"}
NO_STORE = {"Cache-Control": "no-store"}


def wants_html(request: Request) -> bool:
    return "text/html" in request.headers.get("accept", "").lower()


def page() -> Response:
    return FileResponse(STATIC / "index.html", media_type="text/html; charset=utf-8", headers=NO_STORE)


async def screen(request: Request) -> Response:
    return page()


async def asset(request: Request) -> Response:
    name = request.path_params["name"]
    if name not in ASSETS:
        raise not_found("no such asset")
    return FileResponse(STATIC / name, media_type=ASSETS[name], headers=NO_STORE)
