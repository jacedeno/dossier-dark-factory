"""The durable store: the state written through to SQLite on the container's own filesystem (stage-3.md
"Restarts"; decision D-71).

Requests and builds read the in-memory :class:`~app.state.State`; every mutation a response acknowledges
is also written here, in one transaction per mutation, committed before the response is sent (WAL
journal, ``synchronous=FULL``, so a committed transaction survives an abrupt stop and a restart sees all
of a mutation or none of it). Writes touch only the rows that changed, so they stay fast as the state
grows. On start the whole state is read back before the service answers; a build the stop interrupted is
completed as failed, keeping the units it had reserved (D-94), which also stay in its batch's spend.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from app import codec
from app.state import Batch, BuildRecord, Dossier, HistoryEntry, IdempotencyKey, IdempotentRecord, State, User

log = logging.getLogger("dossier.store")

FILE_NAME = "dossier.sqlite3"
_UNSET: Any = object()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, user_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS idempotency (user_id TEXT, method TEXT, path TEXT, key TEXT, body TEXT NOT NULL,
                                        response TEXT NOT NULL, PRIMARY KEY (user_id, method, path, key));
CREATE TABLE IF NOT EXISTS dossiers (domain TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS builds (domain TEXT, number INTEGER, data TEXT NOT NULL, PRIMARY KEY (domain, number));
CREATE TABLE IF NOT EXISTS history (domain TEXT, field TEXT, position INTEGER, data TEXT NOT NULL,
                                    PRIMARY KEY (domain, field, position));
CREATE TABLE IF NOT EXISTS feed (seq INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS batches (id TEXT PRIMARY KEY, data TEXT NOT NULL);
"""
_TABLES = ("meta", "users", "tokens", "idempotency", "dossiers", "builds", "history", "feed", "batches")


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class Store:
    """One SQLite database file in ``directory``."""

    def __init__(self, directory: str | Path) -> None:
        path = Path(directory)
        path.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path / FILE_NAME, isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript(_SCHEMA)

    def close(self) -> None:
        self._db.close()

    # --- writes -------------------------------------------------------------------------------------------

    def save(self, state: State, *, users: Iterable[User] = (), tokens: Iterable[str] = (),
             idempotency: Iterable[IdempotencyKey] = (), dossiers: Iterable[Dossier] = (),
             builds: Iterable[tuple[Dossier, BuildRecord]] = (),
             history: Iterable[tuple[Dossier, str, int, HistoryEntry]] = (),
             feed: Iterable[dict[str, Any]] = (), batches: Iterable[Batch] = (),
             clock: datetime | None = _UNSET) -> None:
        """Write the named parts of ``state`` (and the clock, when given) in one transaction."""
        with self._transaction() as db:
            self._write(db, state, users, tokens, idempotency, dossiers, builds, history, feed, batches)
            if clock is not _UNSET:
                self._write_clock(db, clock)

    def replace_all(self, state: State, clock: datetime | None) -> None:
        """Make the stored state exactly ``state`` and the clock ``clock`` (reset and import), in one transaction."""
        with self._transaction() as db:
            for table in _TABLES:
                db.execute(f"DELETE FROM {table}")  # noqa: S608 -- fixed table names
            dossiers = list(state.dossiers.values())
            self._write(db, state, state.users.values(), state.tokens, state.idempotency, dossiers,
                        [(d, b) for d in dossiers for b in d.builds],
                        [(d, name, i, h) for d in dossiers for name, entries in d.history.items()
                         for i, h in enumerate(entries)], state.feed, state.batches.values())
            self._write_clock(db, clock)

    def _transaction(self) -> _Transaction:
        return _Transaction(self._db)

    def _write(self, db: sqlite3.Connection, state: State, users: Iterable[User], tokens: Iterable[str],
               idempotency: Iterable[IdempotencyKey], dossiers: Iterable[Dossier],
               builds: Iterable[tuple[Dossier, BuildRecord]], history: Iterable[tuple[Dossier, str, int, HistoryEntry]],
               feed: Iterable[dict[str, Any]], batches: Iterable[Batch]) -> None:
        db.executemany("INSERT INTO users (id, data) VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET data = excluded.data",
                       [(u.id, _dump(codec.user_json(u))) for u in users])
        db.executemany("INSERT OR REPLACE INTO tokens (token, user_id) VALUES (?, ?)",
                       [(t, state.tokens[t]) for t in tokens])
        db.executemany("INSERT OR REPLACE INTO idempotency VALUES (?, ?, ?, ?, ?, ?)",
                       [(*k, state.idempotency[k].body, _dump(state.idempotency[k].response)) for k in idempotency])
        db.executemany("INSERT INTO dossiers (domain, data) VALUES (?, ?) "
                       "ON CONFLICT (domain) DO UPDATE SET data = excluded.data",
                       [(d.domain, _dump(codec.dossier_json(d))) for d in dossiers])
        db.executemany("INSERT OR REPLACE INTO builds (domain, number, data) VALUES (?, ?, ?)",
                       [(d.domain, b.number, _dump(codec.build_json(b))) for d, b in builds])
        db.executemany("INSERT OR REPLACE INTO history (domain, field, position, data) VALUES (?, ?, ?, ?)",
                       [(d.domain, name, i, _dump(codec.history_json(h))) for d, name, i, h in history])
        rows = [(entry["seq"], _dump(entry)) for entry in feed]
        db.executemany("INSERT OR REPLACE INTO feed (seq, data) VALUES (?, ?)", rows)
        db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('feed_seq', ?)", (str(state.feed_seq),))
        db.executemany("INSERT INTO batches (id, data) VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET data = excluded.data",
                       [(b.id, _dump(codec.batch_json(b))) for b in batches])
        db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('batch_seq', ?)", (str(state.batch_seq),))

    def _write_clock(self, db: sqlite3.Connection, clock: datetime | None) -> None:
        if clock is None:
            db.execute("DELETE FROM meta WHERE key = 'clock'")
        else:
            db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('clock', ?)", (clock.isoformat(),))

    # --- reading back -------------------------------------------------------------------------------------

    def load(self) -> tuple[State, datetime | None]:
        """The stored state and clock; a build found running is completed as failed (and that is stored)."""
        db = self._db
        state = State()
        meta = dict(db.execute("SELECT key, value FROM meta"))
        state.feed_seq = int(meta.get("feed_seq", "0"))
        clock = datetime.fromisoformat(meta["clock"]) if "clock" in meta else None
        for (data,) in db.execute("SELECT data FROM users ORDER BY rowid"):
            state.add_user(codec.user_from_json(json.loads(data)))
        for token, user_id in db.execute("SELECT token, user_id FROM tokens ORDER BY rowid"):
            state.tokens[token] = user_id
        for user_id, method, path, key, body, response in db.execute("SELECT * FROM idempotency ORDER BY rowid"):
            state.idempotency[(user_id, method, path, key)] = IdempotentRecord(body=body, response=json.loads(response))
        for (data,) in db.execute("SELECT data FROM dossiers ORDER BY rowid"):
            dossier = codec.dossier_from_json(json.loads(data))
            state.dossiers[dossier.domain] = dossier
        for domain, data in db.execute("SELECT domain, data FROM builds ORDER BY domain, number"):
            state.dossiers[domain].builds.append(codec.build_from_json(json.loads(data)))
        for domain, field, data in db.execute("SELECT domain, field, data FROM history ORDER BY domain, field, position"):
            state.dossiers[domain].history[field].append(codec.history_from_json(json.loads(data)))
        state.feed = [json.loads(data) for (data,) in db.execute("SELECT data FROM feed ORDER BY seq")]
        state.batch_seq = int(meta.get("batch_seq", "0"))
        for (data,) in db.execute("SELECT data FROM batches ORDER BY rowid"):
            batch = codec.batch_from_json(json.loads(data))
            state.batches[batch.id] = batch
        self._close_interrupted(state)
        return state, clock

    def _close_interrupted(self, state: State) -> None:
        """Builds the stop interrupted end failed: previous fields kept, nothing added, units kept (D-71)."""
        closed = []
        for dossier in state.dossiers.values():
            for record in dossier.builds:
                if record.outcome is None:
                    record.outcome = "failed"
                    dossier.state = dossier.completed_state = "failed"
                    closed.append((dossier, record))
        if closed:
            log.info("closed %d interrupted build(s) as failed", len(closed))
            self.save(state, dossiers=[d for d, _ in closed], builds=closed)


class _Transaction:
    """``BEGIN IMMEDIATE`` ... ``COMMIT``, or ``ROLLBACK`` when the block raises."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def __enter__(self) -> sqlite3.Connection:
        self._db.execute("BEGIN IMMEDIATE")
        return self._db

    def __exit__(self, kind: object, error: object, trace: object) -> None:
        self._db.execute("ROLLBACK" if kind is not None else "COMMIT")
