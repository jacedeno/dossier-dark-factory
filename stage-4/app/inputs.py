"""Reading request inputs: typed body fields, bearer tokens and query parameters (stage-1.md §5, §6;
decision D-69)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import unquote_to_bytes

from starlette.requests import Request

from app.http import malformed, unauthenticated, validation
from app.pages import Published, parse_date, parse_published
from app.state import State

_DIGITS = re.compile(r"[0-9]+", re.ASCII)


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


# --- the query parameters of the reads over time (decision D-69) ----------------------------------------


def raw_query_value(request: Request, name: str) -> str | None:
    """The first value of query parameter ``name``, percent-decoded without reading ``+`` as a space.

    A parameter written without ``=`` has the empty value; a value that is not UTF-8 once decoded is
    returned as text that no parameter accepts.
    """
    raw: bytes = request.scope.get("query_string", b"")
    for part in raw.split(b"&"):
        key, _, value = part.partition(b"=")
        if _percent_decoded(key) != name:
            continue
        decoded = _percent_decoded(value)
        return "�" if decoded is None else decoded
    return None


def _percent_decoded(raw: bytes) -> str | None:
    try:
        return unquote_to_bytes(raw).decode("utf-8")
    except UnicodeDecodeError:
        return None


def as_of_query(request: Request) -> Published | None:
    """``as_of``: an RFC 3339 timestamp with an explicit offset (D-35's production); ``None`` when absent."""
    raw = raw_query_value(request, "as_of")
    if raw is None:
        return None
    moment = parse_published(raw)
    if moment is None:
        raise validation("as_of must be an RFC 3339 timestamp with an offset")
    return moment


def true_at_query(request: Request) -> str:
    """``true_at``, required: a real calendar date written ``YYYY-MM-DD``."""
    raw = raw_query_value(request, "true_at")
    if raw is None or parse_date(raw) is None:
        raise validation("true_at must be a date written YYYY-MM-DD")
    return raw


def digits_query(request: Request, name: str, default: int, low: int, high: int | None) -> int:
    """An integer query parameter written in ASCII digits within ``[low, high]``; 422 otherwise."""
    raw = raw_query_value(request, name)
    if raw is None:
        return default
    if not _DIGITS.fullmatch(raw):
        raise validation(f"{name} must be written as decimal digits")
    value = int(raw)
    if value < low or (high is not None and value > high):
        raise validation(f"{name} is out of range")
    return value
