"""In-memory service state (decision D-2).

Every request runs on one event loop and mutates state only between awaits, so each request's
effect is atomic and the service is linearisable (stage-1.md §11). Reset and import replace the whole
:class:`State` object; a build holds the state it started in and writes nothing once that state
has been replaced (decision D-21).
"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field
from typing import Any

from app.support import FIELDS


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def email_key(email: str) -> str:
    """Emails compare case-insensitively after trimming (decision D-4)."""
    return email.strip().lower()


def unknown_fields() -> dict[str, dict[str, Any]]:
    return {name: {"value": None, "status": "unknown", "citations": [], "candidates": []} for name in FIELDS}


@dataclass
class User:
    id: str
    email: str
    password_hash: str
    display_name: str


@dataclass
class Dossier:
    id: str
    domain: str
    state: str  # building | ready | failed
    fields: dict[str, dict[str, Any]] = field(default_factory=unknown_fields)
    researched_at: str | None = None
    spent_units: int = 0
    # The outcome of the latest completed build, or None before any build completed.
    completed_state: str | None = None
    build_task: asyncio.Task[None] | None = None

    @property
    def building(self) -> bool:
        return self.state == "building"


@dataclass
class IdempotentRecord:
    """A completed request on an idempotent write path: its body (as canonical JSON) and its response."""

    body: str
    response: dict[str, Any]


@dataclass
class State:
    users: dict[str, User] = field(default_factory=dict)
    users_by_email: dict[str, str] = field(default_factory=dict)
    tokens: dict[str, str] = field(default_factory=dict)
    dossiers: dict[str, Dossier] = field(default_factory=dict)
    # (user id, method, path, key) -> record
    idempotency: dict[tuple[str, str, str, str], IdempotentRecord] = field(default_factory=dict)

    def add_user(self, user: User) -> None:
        self.users[user.id] = user
        self.users_by_email[email_key(user.email)] = user.id

    def user_by_email(self, email: str) -> User | None:
        user_id = self.users_by_email.get(email_key(email))
        return self.users.get(user_id) if user_id is not None else None

    def issue_token(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self.tokens[token] = user_id
        return token

    def stop_builds(self) -> None:
        """Cancel every running build; called when this state is replaced."""
        for dossier in self.dossiers.values():
            if dossier.build_task is not None and not dossier.build_task.done():
                dossier.build_task.cancel()


class Service:
    """The current state, replaced wholesale by reset and import."""

    def __init__(self) -> None:
        self.state = State()

    def replace(self, state: State) -> None:
        self.state.stop_builds()
        self.state = state
