"""HTTP conventions shared by every endpoint: JSON responses and the error envelope (stage-1.md §3.5, §5)."""

from __future__ import annotations

import json
from typing import Any

from starlette.requests import Request
from starlette.responses import Response

JSON_MEDIA_TYPE = "application/json; charset=utf-8"


def json_response(body: Any, status: int = 200) -> Response:
    """A JSON response encoded as UTF-8 with the charset stated in its content type."""
    content = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return Response(content=content, status_code=status, media_type=JSON_MEDIA_TYPE)


def empty_response() -> Response:
    """204 No Content."""
    return Response(status_code=204)


class ApiError(Exception):
    """An error answered with the §5 envelope."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message

    def response(self) -> Response:
        return json_response({"error": {"code": self.code, "message": self.message}}, self.status)


def malformed(message: str = "request body is not valid JSON") -> ApiError:
    return ApiError(400, "malformed_request", message)


def validation(message: str) -> ApiError:
    return ApiError(422, "validation_failed", message)


def not_found(message: str = "no such resource") -> ApiError:
    return ApiError(404, "not_found", message)


def unauthenticated(message: str = "missing or invalid bearer token") -> ApiError:
    return ApiError(401, "unauthenticated", message)


async def read_json_object(request: Request) -> dict[str, Any]:
    """The request body parsed as a JSON object; anything else is 400 malformed_request."""
    raw = await request.body()
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise malformed() from None
    if not isinstance(body, dict):
        raise malformed("request body must be a JSON object")
    return body
