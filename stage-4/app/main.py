"""The ASGI application: API and screen routes, and the handlers that keep every error inside the §5 envelope."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from app import api_auth, api_batches, api_control, api_dossiers, web
from app.builds import Researcher
from app.clock import Clock
from app.http import ApiError
from app.research import WebResearcher
from app.state import Service
from app.store import Store

DATA_DIR = "data"  # relative to the working directory: /srv/data in the container (Dockerfile)

log = logging.getLogger("dossier")


async def on_api_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ApiError)
    return exc.response()


async def on_http_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, HTTPException)
    if exc.status_code == 405:
        return ApiError(405, "method_not_allowed", "method not allowed on this path").response()
    if exc.status_code == 404:
        return ApiError(404, "not_found", "no such route").response()
    return ApiError(exc.status_code, "malformed_request", str(exc.detail)).response()


async def on_unexpected_error(request: Request, exc: Exception) -> Response:
    log.exception("unexpected error on %s %s", request.method, request.url.path)
    return ApiError(500, "internal_error", "unexpected server error").response()


def build_app(researcher: Researcher | None = None) -> Starlette:
    routes = [
        Route("/health", api_control.health, methods=["GET"]),
        Route("/_test/reset", api_control.reset, methods=["POST"]),
        Route("/_test/clock", api_control.set_clock, methods=["POST"]),
        Route("/_test/export", api_control.export_state, methods=["GET"]),
        Route("/_test/import", api_control.import_state, methods=["POST"]),
        Route("/auth/signup", api_auth.signup, methods=["POST"]),
        Route("/auth/login", api_auth.login, methods=["POST"]),
        Route("/dossiers", api_dossiers.create_dossier, methods=["POST"]),
        Route("/dossiers", api_dossiers.list_dossiers, methods=["GET"]),
        Route("/dossiers/{domain}", api_dossiers.get_dossier, methods=["GET"]),
        Route("/dossiers/{domain}/refresh", api_dossiers.refresh_dossier, methods=["POST"]),
        Route("/dossiers/{domain}/values", api_dossiers.get_values, methods=["GET"]),
        Route("/dossiers/{domain}/history", api_dossiers.get_history, methods=["GET"]),
        Route("/changes", api_dossiers.list_changes, methods=["GET"]),
        Route("/batches", api_batches.create_batch, methods=["POST"]),
        Route("/batches/{batch_id}", api_batches.get_batch, methods=["GET"]),
        Route("/", web.screen, methods=["GET"]),
        Route("/signup", web.screen, methods=["GET"]),
        Route("/login", web.screen, methods=["GET"]),
        Route("/contested", web.screen, methods=["GET"]),
        Route("/dossiers/{domain}/evidence", web.screen, methods=["GET"]),
        Route("/assets/{name}", web.asset, methods=["GET"]),
    ]
    app = Starlette(
        routes=routes,
        exception_handlers={
            ApiError: on_api_error,
            HTTPException: on_http_error,
            Exception: on_unexpected_error,
        },
        lifespan=_lifespan,
    )
    app.state.researcher = researcher or WebResearcher()
    return app


@asynccontextmanager
async def _lifespan(app: Starlette) -> AsyncIterator[None]:
    """Load the stored state before serving (so /health answers only once it is loaded); close it after."""
    store = Store(os.environ.get("DOSSIER_DATA_DIR") or DATA_DIR)
    state, clock = store.load()
    state.store = store
    app.state.service = Service(state)
    app.state.clock = Clock(clock)
    log.info("state loaded: %d users, %d dossiers, %d feed entries", len(state.users), len(state.dossiers),
             len(state.feed))
    try:
        yield
    finally:
        app.state.service.state.stop_builds()
        store.close()


app = build_app()
