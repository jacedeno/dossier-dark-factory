"""Reading request inputs: typed body fields, bearer tokens and integer query parameters (stage-1.md §5, §6)."""

from __future__ import annotations

import re
from typing import Any

from starlette.requests import Request

from app.http import malformed, unauthenticated, validation
from app.state import State

_DIGITS = re.compile(r"[0-9]+")


def string_fields(body: dict[str, Any], required: tuple[str, ...], optional: tuple[str, ...] = ()) -> dict[str, str]:
    """The named fields, which must be JSON strings.

    A present field of another JSON type is 400 malformed_request (checked for every field first);
    a missing required field is then 422 validation_failed (decision D-7).
    """
    for name in (*required, *optional):
        if name in body and not isinstance(body[name], str):
            raise malformed(f"{name} must be a string")
    for name in required:
        if name not in body:
            raise validation(f"{name} is required")
    return {name: body[name] for name in (*required, *optional) if name in body}


def is_valid_email(email: str) -> bool:
    """Exactly one ``@`` with a non-empty local part and domain, and no whitespace (decision D-4)."""
    local, at, domain = email.partition("@")
    return bool(at) and bool(local) and bool(domain) and "@" not in domain and not any(c.isspace() for c in email)


def authenticated_user(request: Request, state: State) -> str:
    """The user id the request's bearer token belongs to; 401 otherwise."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.strip().partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise unauthenticated()
    user_id = state.tokens.get(token)
    if user_id is None or user_id not in state.users:
        raise unauthenticated()
    return user_id


def int_query(request: Request, name: str, default: int, low: int, high: int | None) -> int:
    """An integer query parameter written as plain decimal digits within ``[low, high]``; 422 otherwise."""
    raw = request.query_params.get(name)
    if raw is None:
        return default
    if not _DIGITS.fullmatch(raw):
        raise validation(f"{name} must be written as decimal digits")
    value = int(raw)
    if value < low or (high is not None and value > high):
        raise validation(f"{name} is out of range")
    return value
