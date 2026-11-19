"""State export and import (stage-1.md §10, decision D-22).

The exported ``state`` object is this service's own format: users with their password hashes, bearer
tokens, dossiers as of their last completed build, and completed idempotent requests. Import checks
every part of it and builds a fresh :class:`State`, so an invalid payload changes nothing.
"""

from __future__ import annotations

from typing import Any

from app.clock import parse_timestamp
from app.domains import normalise_domain
from app.http import ApiError, validation
from app.passwords import is_valid_hash
from app.state import Dossier, IdempotentRecord, State, User, email_key, unknown_fields
from app.support import FIELDS

TRACK = "dossier"
FORMAT_VERSION = 1
COMPLETED_STATES = ("ready", "failed")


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


def _check_field(name: str, field: Any) -> dict[str, Any]:
    field = _object(field, f"field {name}")
    status, value, citations = field.get("status"), field.get("value"), _list(field.get("citations"), "citations")
    if status == "unknown":
        _require(value is None and citations == [], f"unknown field {name} must have no value or citations")
    else:
        _require(status == "known" and citations, f"field {name} must be known with citations or unknown")
        expected_int = name in ("founded_year", "funding_total")
        _require(_is_int(value) if expected_int else isinstance(value, str), f"field {name} has a wrong value type")
        for citation in citations:
            citation = _object(citation, "citation")
            for key in ("url", "excerpt", "provider"):
                _string(citation, key, "citation")
    return {"value": value, "status": status, "citations": citations}


def _import_dossier(entry: Any) -> Dossier:
    entry = _object(entry, "dossier")
    domain = _string(entry, "domain", "dossier")
    _require(normalise_domain(domain) == domain, "dossier domain must be normalised")
    state = entry.get("state")
    _require(state in COMPLETED_STATES, "dossier state must be ready or failed")
    fields = _object(entry.get("fields"), "dossier fields")
    _require(set(fields) == set(FIELDS), "dossier must have the six fields")
    researched_at = entry.get("researched_at")
    _require(researched_at is None or (isinstance(researched_at, str) and parse_timestamp(researched_at) is not None),
             "researched_at must be a timestamp or null")
    spent = entry.get("spent_units")
    _require(_is_int(spent) and spent >= 0, "spent_units must be a non-negative integer")
    checked = unknown_fields()
    for name in FIELDS:
        checked[name] = _check_field(name, fields[name])
    return Dossier(id=_string(entry, "id", "dossier"), domain=domain, state=state, fields=checked,
                   researched_at=researched_at, spent_units=spent, completed_state=state)


def _import_state(raw: Any) -> State:
    raw = _object(raw, "state")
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
        dossier = _import_dossier(entry)
        _require(dossier.domain not in state.dossiers, "dossier domains must be distinct")
        state.dossiers[dossier.domain] = dossier
    for entry in _list(raw.get("idempotency"), "idempotency"):
        entry = _object(entry, "idempotent request")
        identity = tuple(_string(entry, name, "idempotent request") for name in ("user_id", "method", "path", "key"))
        body = _string(entry, "body", "idempotent request")
        response = _object(entry.get("response"), "idempotent response")
        state.idempotency[identity] = IdempotentRecord(body=body, response=response)  # type: ignore[index]
    return state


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
