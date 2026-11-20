"""Idempotency keys on the two write paths (stage-1.md §7, decisions D-5 and D-6).

A record is identified by (user, method, path, key) and holds the request's known body fields as
canonical JSON together with the original response. Only successful requests are recorded, so a key
whose request failed with 4xx stays free. Handlers resolve a key and record the outcome without
awaiting in between, which makes concurrent identical requests take effect once.
"""

from __future__ import annotations

import json
from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from app.http import ApiError, json_response, validation
from app.state import IdempotencyKey, IdempotentRecord, State

MAX_KEY_LENGTH = 255


def required_key(request: Request) -> str:
    key = request.headers.get("idempotency-key")
    if not key:
        raise ApiError(400, "missing_idempotency_key", "Idempotency-Key header is required")
    if len(key) > MAX_KEY_LENGTH:
        raise validation(f"Idempotency-Key must be 1 to {MAX_KEY_LENGTH} characters")
    return key


def canonical_body(known: dict[str, Any]) -> str:
    return json.dumps(known, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class Idempotency:
    """One request's view of its key: replay, conflict or first use."""

    def __init__(self, state: State, user_id: str, request: Request, key: str, body: str) -> None:
        self._state = state
        self.identity: IdempotencyKey = (user_id, request.method, request.url.path, key)
        self._body = body

    def replay(self) -> Response | None:
        """The original response for a replay, 409 for a different body, ``None`` for a first use."""
        record = self._state.idempotency.get(self.identity)
        if record is None:
            return None
        if record.body != self._body:
            raise ApiError(409, "idempotency_key_reuse", "Idempotency-Key already used with a different body")
        return json_response(record.response, 200)

    def remember(self, response: dict[str, Any]) -> None:
        self._state.idempotency[self.identity] = IdempotentRecord(body=self._body, response=response)
