"""Service state, held in memory and written through to a durable store (decisions D-2, D-65, D-67, D-71).

Every request runs on one event loop and mutates state only between awaits, so each request's effect is
atomic and the service is linearisable (stage-1.md §11, stage-3.md "Concurrency"). Each mutation a
response acknowledges is written to :attr:`State.store` in the same step, before any await, so it is
durable before the response is sent. Reset and import replace the whole :class:`State` object; a build
holds the state it started in, and once that state has been replaced its store is detached, so the build
writes nothing anywhere (decision D-21).
"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any

from app.candidates import Candidate, unknown_field
from app.support import ALL_FIELDS
from app.timeline import PageVersion

if TYPE_CHECKING:
    from app.store import Store


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


def email_key(email: str) -> str:
    """Emails compare case-insensitively after trimming (decision D-4)."""
    return email.strip().lower()


def unknown_fields() -> dict[str, dict[str, Any]]:
    return {name: unknown_field() for name in ALL_FIELDS}


def empty_history() -> dict[str, list[HistoryEntry]]:
    return {name: [] for name in ALL_FIELDS}


@dataclass
class User:
    id: str
    email: str
    password_hash: str
    display_name: str


@dataclass
class BuildRecord:
    """One build of a dossier (D-65): its number (order of start), time, outcome, units and, once ready, the
    page versions it gathered."""

    number: int
    time: str  # the build's researched_at
    outcome: str | None = None  # None while running, then "ready" or "failed"
    units: int = 0
    versions: list[PageVersion] = field(default_factory=list)
    # The fields its candidates select, computed on first use (app.corroboration); never stored.
    decided: dict[str, dict[str, Any]] | None = field(default=None, repr=False, compare=False)

    @property
    def ready(self) -> bool:
        return self.outcome == "ready"

    def candidates(self) -> list[Candidate]:
        return [c for version in self.versions for c in version.candidates]


@dataclass
class HistoryEntry:
    """A history entry as the API shows it, and the number of the build that added it."""

    build: int
    entry: dict[str, Any]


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
    builds: list[BuildRecord] = field(default_factory=list)
    history: dict[str, list[HistoryEntry]] = field(default_factory=empty_history)
    build_task: asyncio.Task[None] | None = None

    @property
    def building(self) -> bool:
        return self.state == "building"

    def ready_builds(self) -> list[BuildRecord]:
        return [b for b in self.builds if b.ready]


@dataclass
class Batch:
    """Companies researched under one shared budget (stage-4.md "Batches", D-90 to D-92)."""

    id: str  # b_<n>
    user_id: str
    budget_units: int
    domains: list[str]  # normalised, in request order
    spent_units: int = 0
    builds: list[tuple[str, int]] = field(default_factory=list)  # (domain, build number) of each build it started
    # Units set aside for each running build's domain search (D-91); never stored: a restart ends the builds.
    set_aside: dict[str, int] = field(default_factory=dict, repr=False, compare=False)

    def free_units(self) -> int:
        """What is left of the budget for calls that do not draw on a set-aside."""
        return self.budget_units - self.spent_units - sum(self.set_aside.values())


@dataclass
class IdempotentRecord:
    """A completed request on an idempotent write path: its body (as canonical JSON) and its response."""

    body: str
    response: dict[str, Any]


IdempotencyKey = tuple[str, str, str, str]  # (user id, method, path, key)


@dataclass
class State:
    users: dict[str, User] = field(default_factory=dict)
    users_by_email: dict[str, str] = field(default_factory=dict)
    tokens: dict[str, str] = field(default_factory=dict)
    dossiers: dict[str, Dossier] = field(default_factory=dict)
    idempotency: dict[IdempotencyKey, IdempotentRecord] = field(default_factory=dict)
    feed: list[dict[str, Any]] = field(default_factory=list)  # every change and correction, by seq
    feed_seq: int = 0  # the last seq given; the next entry gets feed_seq + 1 (D-67)
    batches: dict[str, Batch] = field(default_factory=dict)
    batch_seq: int = 0  # the last batch number given; the next batch is b_<batch_seq + 1> (D-90)
    store: Store | None = field(default=None, repr=False, compare=False)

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

    def save(self, **changes: Any) -> None:
        """Write the named changes durably, in one transaction (see :meth:`app.store.Store.save`).

        A state that has been replaced (or one never attached to a store, in unit tests) writes nothing.
        """
        if self.store is not None:
            self.store.save(self, **changes)

    def stop_builds(self) -> None:
        """Cancel every running build; called when this state is replaced."""
        for dossier in self.dossiers.values():
            if dossier.build_task is not None and not dossier.build_task.done():
                dossier.build_task.cancel()


class Service:
    """The current state, replaced wholesale by reset and import."""

    def __init__(self, state: State | None = None) -> None:
        self.state = state or State()

    def replace(self, state: State, clock: datetime | None) -> None:
        """Make ``state`` current and store it with the clock: stop the old state's builds and detach it."""
        store = self.state.store
        self.state.stop_builds()
        self.state.store = None
        state.store = store
        self.state = state
        if store is not None:
            store.replace_all(state, clock)
