"""State export and import (stage-1.md §10; stage-2.md "Existing clients after an upgrade"; decisions D-22,
D-47).

The exported ``state`` object is this service's own format: users with their password hashes, bearer
tokens, dossiers as of their last completed build with every field's candidates, and completed
idempotent requests. ``format_version`` stays 1, as stage-1.md §10 requires; the state itself carries
``schema: 2``. Import takes that state and the stage-1 service's (no ``schema``, fields without
candidates). Import checks every part of the payload and builds a fresh :class:`State`, so an invalid
payload changes nothing.

Imported fields are always derived again from their candidates by the selection rule. A stage-1
field's candidates are its exported citations, the served text the stage-1 export records: one per
distinct citation URL (its first excerpt), with the field's value and the citation's provider, no kind
and no publication time, retrieved at the dossier's ``researched_at``.
"""

from __future__ import annotations

from typing import Any

from app.candidates import Candidate, decide_fields
from app.clock import parse_timestamp
from app.domains import normalise_domain
from app.http import ApiError, validation
from app.pages import KINDS, parse_published
from app.passwords import is_valid_hash
from app.state import Dossier, IdempotentRecord, State, User, email_key
from app.support import ALL_FIELDS, FIELDS

TRACK = "dossier"
FORMAT_VERSION = 1  # stage-1.md §10: the document's version never changes
STATE_SCHEMA = 2  # this service's state format; the stage-1 service's state has no schema key
STAGE1_SCHEMA = 1
IMPORTED_SCHEMAS = (STAGE1_SCHEMA, STATE_SCHEMA)
COMPLETED_STATES = ("ready", "failed")
INTEGER_FIELDS = ("founded_year", "funding_total")


def export_document(state: State) -> dict[str, Any]:
    """A snapshot of the state, taken without awaiting, so later writes cannot change it."""
    return {"track": TRACK, "format_version": FORMAT_VERSION, "state": _export_state(state)}


def _export_dossier(dossier: Dossier) -> dict[str, Any]:
    # A building dossier is exported as of its last completed build; never completed means failed.
    state = (dossier.completed_state or "failed") if dossier.building else dossier.state
    return {
        "id": dossier.id,
        "domain": dossier.domain,
        "state": state,
        "fields": dossier.fields,
        "researched_at": dossier.researched_at,
        "spent_units": dossier.spent_units,
    }


def _export_state(state: State) -> dict[str, Any]:
    return {
        "schema": STATE_SCHEMA,
        "users": [{"id": u.id, "email": u.email, "password_hash": u.password_hash, "display_name": u.display_name}
                  for u in state.users.values()],
        "tokens": dict(state.tokens),
        "dossiers": [_export_dossier(d) for d in state.dossiers.values()],
        "idempotency": [{"user_id": user_id, "method": method, "path": path, "key": key,
                         "body": record.body, "response": record.response}
                        for (user_id, method, path, key), record in state.idempotency.items()],
    }


# --- import -------------------------------------------------------------------------------------------


def _invalid(message: str) -> ApiError:
    return validation(f"invalid state: {message}")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise _invalid(message)


def _object(value: Any, what: str) -> dict[str, Any]:
    _require(isinstance(value, dict), f"{what} must be an object")
    return value


def _list(value: Any, what: str) -> list[Any]:
    _require(isinstance(value, list), f"{what} must be a list")
    return value


def _string(entry: dict[str, Any], name: str, what: str) -> str:
    value = entry.get(name)
    _require(isinstance(value, str), f"{what}.{name} must be a string")
    return value


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_value(name: str, value: Any) -> None:
    _require(_is_int(value) if name in INTEGER_FIELDS else isinstance(value, str), f"field {name} has a wrong value type")


def _v1_candidates(name: str, field: Any, retrieved_at: Any) -> list[Candidate]:
    """A stage-1 field's candidates: one per distinct citation URL, as the module docstring says."""
    field = _object(field, f"field {name}")
    status, value, citations = field.get("status"), field.get("value"), _list(field.get("citations"), "citations")
    if status == "unknown":
        _require(value is None and citations == [], f"unknown field {name} must have no value or citations")
        return []
    _require(status == "known" and citations, f"field {name} must be known with citations or unknown")
    _check_value(name, value)
    _require(retrieved_at is not None, "a dossier with known fields must have researched_at")
    found: dict[str, Candidate] = {}
    for citation in citations:
        citation = _object(citation, "citation")
        url, excerpt, provider = (_string(citation, key, "citation") for key in ("url", "excerpt", "provider"))
        if url not in found:
            found[url] = Candidate(name, value, url, excerpt, provider, None, None, retrieved_at)
    return list(found.values())


def _v2_candidates(name: str, field: Any) -> list[Candidate]:
    field = _object(field, f"field {name}")
    found = []
    for entry in _list(field.get("candidates"), f"field {name} candidates"):
        entry = _object(entry, "candidate")
        _check_value(name, entry.get("value"))
        kind = entry.get("kind")
        _require(kind is None or kind in KINDS, "candidate kind must be a page kind or null")
        published_at = entry.get("published_at")
        _require(published_at is None or (isinstance(published_at, str) and parse_published(published_at)
                                          is not None), "candidate published_at must be a timestamp or null")
        found.append(Candidate(name, entry["value"], _string(entry, "url", "candidate"),
                               _string(entry, "excerpt", "candidate"), _string(entry, "provider", "candidate"),
                               kind, published_at, _string(entry, "retrieved_at", "candidate")))
    return found


def _import_dossier(entry: Any, schema: int) -> Dossier:
    entry = _object(entry, "dossier")
    domain = _string(entry, "domain", "dossier")
    _require(normalise_domain(domain) == domain, "dossier domain must be normalised")
    state = entry.get("state")
    _require(state in COMPLETED_STATES, "dossier state must be ready or failed")
    fields = _object(entry.get("fields"), "dossier fields")
    _require(set(fields) in (set(FIELDS), set(ALL_FIELDS)), "dossier must have the six or seven fields")
    researched_at = entry.get("researched_at")
    _require(researched_at is None or (isinstance(researched_at, str) and parse_timestamp(researched_at) is not None),
             "researched_at must be a timestamp or null")
    spent = entry.get("spent_units")
    _require(_is_int(spent) and spent >= 0, "spent_units must be a non-negative integer")
    candidates: list[Candidate] = []
    for name in FIELDS:
        candidates.extend(_v1_candidates(name, fields[name], researched_at) if schema == STAGE1_SCHEMA
                          else _v2_candidates(name, fields[name]))
    return Dossier(id=_string(entry, "id", "dossier"), domain=domain, state=state, fields=decide_fields(candidates),
                   researched_at=researched_at, spent_units=spent, completed_state=state)


def _import_state(raw: Any) -> State:
    raw = _object(raw, "state")
    schema = raw.get("schema", STAGE1_SCHEMA)
    _require(_is_int(schema) and schema in IMPORTED_SCHEMAS, f"state schema must be one of {list(IMPORTED_SCHEMAS)}")
    state = State()
    for entry in _list(raw.get("users"), "users"):
        entry = _object(entry, "user")
        user = User(id=_string(entry, "id", "user"), email=_string(entry, "email", "user"),
                    password_hash=_string(entry, "password_hash", "user"),
                    display_name=_string(entry, "display_name", "user"))
        _require(is_valid_hash(user.password_hash), "user password_hash is not a hash this service wrote")
        _require(user.id not in state.users and email_key(user.email) not in state.users_by_email,
                 "users must have distinct ids and emails")
        state.add_user(user)
    for token, user_id in _object(raw.get("tokens"), "tokens").items():
        _require(isinstance(user_id, str) and user_id in state.users, "token must belong to a known user")
        state.tokens[token] = user_id
    for entry in _list(raw.get("dossiers"), "dossiers"):
        dossier = _import_dossier(entry, schema)
        _require(dossier.domain not in state.dossiers, "dossier domains must be distinct")
        state.dossiers[dossier.domain] = dossier
    for entry in _list(raw.get("idempotency"), "idempotency"):
        entry = _object(entry, "idempotent request")
        identity = tuple(_string(entry, name, "idempotent request") for name in ("user_id", "method", "path", "key"))
        body = _string(entry, "body", "idempotent request")
        response = _object(entry.get("response"), "idempotent response")
        state.idempotency[identity] = IdempotentRecord(body=body, response=response)  # type: ignore[index]
    return state


def carry_over_tokens(previous: State, imported: State) -> None:
    """Keep the tokens ``previous`` issued whose user exists after import, mapped to that user (D-48).

    A user is the same by id, else by email. An imported token wins a clash; other tokens are dropped.
    """
    for token, user_id in previous.tokens.items():
        if token in imported.tokens:
            continue
        user = previous.users.get(user_id)
        if user_id in imported.users:
            imported.tokens[token] = user_id
        elif user is not None and (same := imported.user_by_email(user.email)) is not None:
            imported.tokens[token] = same.id


def import_document(document: dict[str, Any]) -> State:
    """The state an import payload describes; 422 validation_failed for anything else."""
    for name in ("track", "format_version", "state"):
        if name not in document:
            raise validation(f"{name} is required")
    if document["track"] != TRACK:
        raise validation(f"track must be {TRACK!r}")
    version = document["format_version"]
    if not _is_int(version) or version != FORMAT_VERSION:
        raise validation(f"format_version must be {FORMAT_VERSION}")
    return _import_state(document["state"])
