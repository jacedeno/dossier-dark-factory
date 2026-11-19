"""The ASGI application: routes, and the handlers that keep every error inside the §5 envelope."""

from __future__ import annotations

import logging

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from app.http import ApiError, json_response

log = logging.getLogger("dossier")


async def health(request: Request) -> Response:
    return json_response({"status": "ok"})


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


def build_app() -> Starlette:
    routes = [
        Route("/health", health, methods=["GET"]),
    ]
    return Starlette(
        routes=routes,
        exception_handlers={
            ApiError: on_api_error,
            HTTPException: on_http_error,
            Exception: on_unexpected_error,
        },
    )


app = build_app()
