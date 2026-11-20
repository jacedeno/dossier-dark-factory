"""Unauthenticated control endpoints: health, reset, clock, export and import (stage-1.md §3.2 to §3.4, §10)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from app.clock import Clock, parse_timestamp
from app.http import empty_response, json_response, malformed, read_json_object, validation
from app.passwords import hash_passwords
from app.state import Service, State, User, email_key
from app.transfer import (carry_over_batch_counter, carry_over_feed_counter, carry_over_tokens, export_document,
                          import_document)


async def health(request: Request) -> Response:
    return json_response({"status": "ok"})


def _timestamp_field(body: dict[str, Any]) -> datetime:
    if "now" not in body:
        raise validation("now is required")
    if not isinstance(body["now"], str):
        raise malformed("now must be a string")
    moment = parse_timestamp(body["now"])
    if moment is None:
        raise validation("now must be an RFC 3339 timestamp with an offset")
    return moment


def _fixture_users(body: dict[str, Any]) -> list[dict[str, str]]:
    raw = body.get("users", [])
    if not isinstance(raw, list):
        raise malformed("users must be a list")
    users: list[dict[str, str]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise malformed("each user must be an object")
        for name in ("id", "email", "password", "display_name"):
            if name in entry and not isinstance(entry[name], str):
                raise malformed(f"user {name} must be a string")
        for name in ("id", "email", "password"):
            if name not in entry:
                raise validation(f"user {name} is required")
        users.append({"id": entry["id"], "email": entry["email"], "password": entry["password"],
                      "display_name": entry.get("display_name", "")})
    if len({email_key(u["email"]) for u in users}) != len(users):
        raise validation("two users share an email")
    if len({u["id"] for u in users}) != len(users):
        raise validation("two users share an id")
    return users


async def reset(request: Request) -> Response:
    body = await read_json_object(request)
    now = _timestamp_field(body)
    users = _fixture_users(body)
    hashes = await hash_passwords([u["password"] for u in users])
    state = State()
    for user, password_hash in zip(users, hashes):
        state.add_user(User(id=user["id"], email=user["email"], password_hash=password_hash,
                            display_name=user["display_name"]))
    service: Service = request.app.state.service
    clock: Clock = request.app.state.clock
    clock.set(now)
    service.replace(state, now)
    return empty_response()


async def export_state(request: Request) -> Response:
    service: Service = request.app.state.service
    return json_response(export_document(service.state))


async def import_state(request: Request) -> Response:
    body = await read_json_object(request)
    state = import_document(body)
    service: Service = request.app.state.service
    clock: Clock = request.app.state.clock
    carry_over_tokens(service.state, state)  # browsers signed in before the upgrade stay signed in
    carry_over_feed_counter(service.state, state)
    carry_over_batch_counter(service.state, state)
    service.replace(state, clock.fixed)
    return empty_response()


async def set_clock(request: Request) -> Response:
    body = await read_json_object(request)
    now = _timestamp_field(body)
    clock: Clock = request.app.state.clock
    if not clock.can_move_to(now):
        raise validation("now is earlier than the current clock time")
    clock.set(now)
    service: Service = request.app.state.service
    service.state.save(clock=now)  # the clock reads the same after a restart (stage-3.md "Restarts")
    return empty_response()
