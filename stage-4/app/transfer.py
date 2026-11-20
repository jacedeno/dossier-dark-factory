"""State export and import (stage-1.md §10; stage-2.md "Existing clients after an upgrade"; stage-3.md and
stage-4.md "Upgrades"; decisions D-22, D-47, D-48, D-57, D-60, D-72, D-95).

The exported ``state`` object is this service's own format, ``schema: 4``: users with their password
hashes, bearer tokens, completed idempotent requests, the change feed with its counter, batches with
their counter, and each dossier with its current fields, its build records (with every ready build's
page versions, each candidate with its origin) and its history. ``format_version`` stays 1, as
stage-1.md §10 requires. A dossier exported while it builds is exported as of its last completed build,
the running build as failed with the units it has reserved so far, as a stop would leave it.

Import takes that state, our stage-3 service's (``schema: 3``), our stage-2 service's (``schema: 2``) and
our stage-1 service's (no ``schema``). It checks every part of the payload and builds a fresh
:class:`State`, so an invalid payload changes nothing. A stage-3 or stage-4 state comes back as it was
exported: its builds, history and feed, and fields derived again from its last ready build. Candidates
whose export records no origin take the normalised host of their URL. Earlier stages have no investors
candidates, so after their import ``investors`` is unknown, in the state and in every build, with no
history. A stage-1 or stage-2 dossier records only its last ready state, so it
becomes one ready build at its ``researched_at`` (none when that is null) carrying all of its
``spent_units``, each candidate URL one page version, every candidate with no ``true_from`` and
``learned_at`` its ``retrieved_at``; each field with a value gets one ``initial`` history entry learned
at ``researched_at``; ``executives`` is unknown with no history. A stage-1 field's candidates are its
exported citations: one per distinct citation URL (its first excerpt), with the field's value and the
citation's provider, no kind and no publication time, retrieved at the dossier's ``researched_at``.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

from app import codec
from app.candidates import Candidate, decide_fields
from app.corroboration import add_corroborated_since
from app.domains import normalise_domain
from app.http import ApiError, validation
from app.lineage import url_host
from app.pages import KINDS, parse_date, parse_published
from app.passwords import is_valid_hash
from app.state import BuildRecord, Dossier, HistoryEntry, IdempotentRecord, State, User, email_key, empty_history
from app.support import ALL_FIELDS, EXECUTIVES, FIELDS, INVESTORS, TITLES
from app.timeline import CHANGE, CORRECTION, INITIAL, PageVersion, history_entry

TRACK = "dossier"
FORMAT_VERSION = 1  # stage-1.md §10: the document's version never changes
STATE_SCHEMA = 4  # this service's state format
STAGE1_SCHEMA, STAGE2_SCHEMA, STAGE3_SCHEMA = 1, 2, 3  # the stage-1 service's state has no schema key
IMPORTED_SCHEMAS = (STAGE1_SCHEMA, STAGE2_SCHEMA, STAGE3_SCHEMA, STATE_SCHEMA)
BATCH_ID = re.compile(r"b_([1-9][0-9]*)")
COMPLETED_STATES = ("ready", "failed")
INTEGER_FIELDS = ("founded_year", "funding_total")


# --- export -------------------------------------------------------------------------------------------


def export_document(state: State) -> dict[str, Any]:
    """A snapshot of the state, taken without awaiting, so later writes cannot change it."""
    return {"track": TRACK, "format_version": FORMAT_VERSION, "state": _export_state(state)}


def _export_build(record: BuildRecord) -> dict[str, Any]:
    exported = codec.build_json(record)
    if record.outcome is None:  # still running: exported as a stop would leave it
        exported["outcome"] = "failed"
    return exported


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
        "builds": [_export_build(b) for b in dossier.builds],
        "history": {name: [codec.history_json(h) for h in entries] for name, entries in dossier.history.items()},
    }


def _export_state(state: State) -> dict[str, Any]:
    return {
        "schema": STATE_SCHEMA,
        "users": [codec.user_json(u) for u in state.users.values()],
        "tokens": dict(state.tokens),
        "dossiers": [_export_dossier(d) for d in state.dossiers.values()],
        "idempotency": [{"user_id": user_id, "method": method, "path": path, "key": key,
                         "body": record.body, "response": record.response}
                        for (user_id, method, path, key), record in state.idempotency.items()],
        "changes": list(state.feed),
        "feed_seq": state.feed_seq,
        "batches": [codec.batch_json(b) for b in state.batches.values()],
        "batch_seq": state.batch_seq,
    }


# --- checks -------------------------------------------------------------------------------------------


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


def _count(entry: dict[str, Any], name: str, what: str, low: int = 0) -> int:
    value = entry.get(name)
    _require(_is_int(value) and value >= low, f"{what}.{name} must be an integer of at least {low}")
    return value


def _timestamp(value: Any, what: str, nullable: bool = False) -> str | None:
    if value is None and nullable:
        return None
    _require(isinstance(value, str) and parse_published(value) is not None, f"{what} must be an RFC 3339 timestamp")
    return value  # type: ignore[no-any-return]


def _date(value: Any, what: str) -> str | None:
    _require(value is None or (isinstance(value, str) and parse_date(value) is not None),
             f"{what} must be a YYYY-MM-DD date or null")
    return value


def _check_value(name: str, value: Any) -> None:
    _require(_is_int(value) if name in INTEGER_FIELDS else isinstance(value, str), f"field {name} has a wrong value type")


# --- stage-1 and stage-2 state ----------------------------------------------------------------------------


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
            found[url] = Candidate(name, value, url, excerpt, provider, None, None, retrieved_at, None, retrieved_at,
                                   origin=url_host(url))
    return list(found.values())


def _v2_candidates(name: str, field: Any) -> list[Candidate]:
    field = _object(field, f"field {name}")
    found = []
    for entry in _list(field.get("candidates"), f"field {name} candidates"):
        entry = _object(entry, "candidate")
        _check_value(name, entry.get("value"))
        kind = entry.get("kind")
        _require(kind is None or kind in KINDS, "candidate kind must be a page kind or null")
        published_at = _timestamp(entry.get("published_at"), "candidate published_at", nullable=True)
        retrieved_at = _string(entry, "retrieved_at", "candidate")
        url = _string(entry, "url", "candidate")
        found.append(Candidate(name, entry["value"], url, _string(entry, "excerpt", "candidate"),
                               _string(entry, "provider", "candidate"), kind, published_at, retrieved_at, None,
                               retrieved_at, origin=url_host(url)))
    return found


def _upgraded_dossier(entry: dict[str, Any], schema: int, domain: str, state: str) -> Dossier:
    """A stage-1 or stage-2 dossier as one ready build at its researched_at (D-72)."""
    fields = _object(entry.get("fields"), "dossier fields")
    _require(set(fields) == set(FIELDS), "dossier must have the six fields")
    researched_at = _timestamp(entry.get("researched_at"), "researched_at", nullable=True)
    spent = _count(entry, "spent_units", "dossier")
    candidates: list[Candidate] = []
    for name in FIELDS:
        candidates.extend(_v1_candidates(name, fields[name], researched_at) if schema == STAGE1_SCHEMA
                          else _v2_candidates(name, fields[name]))
    dossier = Dossier(id=_string(entry, "id", "dossier"), domain=domain, state=state, researched_at=researched_at,
                      spent_units=spent, completed_state=state)
    if researched_at is None:
        _require(not candidates, "a dossier with candidates must have researched_at")
        return dossier
    by_url: dict[str, list[Candidate]] = {}
    for candidate in candidates:
        by_url.setdefault(candidate.url, []).append(candidate)
    record = BuildRecord(number=1, time=researched_at, outcome="ready", units=spent,
                         versions=[PageVersion(url, None, tuple(found)) for url, found in by_url.items()])
    dossier.builds.append(record)
    dossier.fields = decide_fields(candidates)
    for name in ALL_FIELDS:
        field = dossier.fields[name]
        if field["value"] is not None:
            field["learned_at"] = researched_at
            dossier.history[name].append(HistoryEntry(record.number, history_entry(INITIAL, field, researched_at)))
    add_corroborated_since(dossier, record, dossier.fields)
    return dossier


# --- stage-3 and stage-4 state ----------------------------------------------------------------------------


def _fields(schema: int) -> tuple[str, ...]:
    """The fields a state of this schema has: a stage-3 state has no ``investors``."""
    return ALL_FIELDS if schema == STATE_SCHEMA else tuple(f for f in ALL_FIELDS if f != INVESTORS)


def _v3_candidate(raw: Any, domain_check: str, schema: int) -> Candidate:
    raw = _object(raw, f"candidate of {domain_check}")
    name = raw.get("field")
    _require(name in _fields(schema), "candidate field must be a dossier field")
    origin = raw.get("origin")
    _require(origin is None or (isinstance(origin, str) and normalise_domain(origin) == origin),
             "candidate origin must be a normalised domain or null")
    if name == INVESTORS:
        _require("title" not in raw, "only executives candidates have a title")
        _require(isinstance(raw.get("value"), str), "an investors candidate's value must be a name")
    elif name == EXECUTIVES:
        _require(raw.get("title") in TITLES, "an executives candidate must have a title")
        _require(isinstance(raw.get("value"), str), "an executives candidate's value must be a name")
    else:
        _require("title" not in raw, "only executives candidates have a title")
        _check_value(name, raw.get("value"))
    for key in ("url", "excerpt", "provider"):
        _string(raw, key, "candidate")
    _require(raw.get("kind") is None or raw.get("kind") in KINDS, "candidate kind must be a page kind or null")
    _timestamp(raw.get("published_at"), "candidate published_at", nullable=True)
    _timestamp(raw.get("retrieved_at"), "candidate retrieved_at")
    _timestamp(raw.get("learned_at"), "candidate learned_at")
    _date(raw.get("true_from"), "candidate true_from")
    candidate = codec.candidate_from_json(raw)
    return replace(candidate, origin=candidate.source)


def _v3_build(raw: Any, number: int, domain: str, schema: int) -> BuildRecord:
    raw = _object(raw, "build")
    _require(raw.get("number") == number, "builds must be numbered 1, 2, ... in order")
    _timestamp(raw.get("time"), "build time")
    _require(raw.get("outcome") in COMPLETED_STATES, "build outcome must be ready or failed")
    _count(raw, "units", "build")
    versions = _list(raw.get("versions"), "build versions")
    _require(raw["outcome"] == "ready" or not versions, "only a ready build has page versions")
    urls = set()
    versions_read: list[PageVersion] = []
    for version in versions:
        version = _object(version, "page version")
        url = _string(version, "url", "page version")
        _require(url not in urls, "a build has one version per URL")
        urls.add(url)
        _date(version.get("true_from"), "page version true_from")
        candidates = [_v3_candidate(c, domain, schema) for c in _list(version.get("candidates"),
                                                                       "page version candidates")]
        _require(all(c.url == url for c in candidates), "a version's candidates come from its URL")
        versions_read.append(PageVersion(url, version.get("true_from"), tuple(candidates)))
    return BuildRecord(number=number, time=raw["time"], outcome=raw["outcome"], units=raw["units"],
                       versions=versions_read)


def _v3_history(raw: Any, builds: list[BuildRecord], schema: int) -> dict[str, list[HistoryEntry]]:
    raw = _object(raw, "history")
    _require(set(raw) == set(_fields(schema)), "history must list the dossier's fields")
    ready = {b.number for b in builds if b.ready}
    history = empty_history()
    for name in ALL_FIELDS:
        last = 0
        for entry in _list(raw.get(name, []), f"history of {name}"):
            entry = _object(entry, "history entry")
            build = entry.get("build")
            _require(_is_int(build) and build in ready and build >= last, "history entries follow ready builds")
            last = build
            _require(entry.get("type") in (INITIAL, CHANGE, CORRECTION), "history entry type")
            _require(set(entry) == {"build", "type", "value", "true_from", "learned_at", "citations"},
                     "history entry keys")
            _date(entry.get("true_from"), "history entry true_from")
            _timestamp(entry.get("learned_at"), "history entry learned_at")
            _list(entry.get("citations"), "history entry citations")
            history[name].append(codec.history_from_json(entry))
    return history


def _v3_dossier(entry: dict[str, Any], domain: str, state: str, schema: int) -> Dossier:
    _object(entry.get("fields"), "dossier fields")
    builds = [_v3_build(raw, i + 1, domain, schema) for i, raw in enumerate(_list(entry.get("builds"), "builds"))]
    history = _v3_history(entry.get("history"), builds, schema)
    dossier = Dossier(id=_string(entry, "id", "dossier"), domain=domain, state=state,
                      researched_at=_timestamp(entry.get("researched_at"), "researched_at", nullable=True),
                      spent_units=_count(entry, "spent_units", "dossier"), completed_state=state, builds=builds,
                      history=history)
    ready = dossier.ready_builds()
    _require((dossier.researched_at is None) == (not ready), "researched_at must be the last ready build's time")
    if ready:
        _require(dossier.researched_at == ready[-1].time, "researched_at must be the last ready build's time")
        dossier.fields = decide_fields(ready[-1].candidates())
        for name in ALL_FIELDS:
            field = dossier.fields[name]
            if field["value"] is not None:
                _require(bool(history[name]), f"field {name} with a value must have a history")
                field["learned_at"] = history[name][-1].entry["learned_at"]
        add_corroborated_since(dossier, ready[-1], dossier.fields)
    return dossier


def _v3_feed(raw_feed: Any, raw_seq: Any, dossiers: dict[str, Dossier],
             schema: int) -> tuple[list[dict[str, Any]], int]:
    feed = []
    last = 0
    for entry in _list(raw_feed, "changes"):
        entry = _object(entry, "change")
        _require(set(entry) == {"seq", "domain", "field", "type", "from", "to", "true_from", "learned_at"},
                 "change keys")
        _require(_is_int(entry["seq"]) and entry["seq"] > last, "change seq must be positive and increasing")
        last = entry["seq"]
        _require(entry["domain"] in dossiers, "a change must belong to an imported dossier")
        _require(entry["field"] in _fields(schema) and entry["type"] in (CHANGE, CORRECTION), "change field and type")
        _date(entry["true_from"], "change true_from")
        _timestamp(entry["learned_at"], "change learned_at")
        feed.append(entry)
    _require(_is_int(raw_seq) and raw_seq >= last, "feed_seq must be an integer at least the last seq")
    return feed, raw_seq


# --- import -----------------------------------------------------------------------------------------------


def _import_dossier(entry: Any, schema: int) -> Dossier:
    entry = _object(entry, "dossier")
    domain = _string(entry, "domain", "dossier")
    _require(normalise_domain(domain) == domain, "dossier domain must be normalised")
    state = entry.get("state")
    _require(state in COMPLETED_STATES, "dossier state must be ready or failed")
    if schema in (STAGE3_SCHEMA, STATE_SCHEMA):
        return _v3_dossier(entry, domain, state, schema)
    return _upgraded_dossier(entry, schema, domain, state)


def _import_batches(raw: Any, raw_seq: Any, state: State) -> None:
    """A stage-4 state's batches (D-92): each owned by an imported user, over imported dossiers and builds."""
    highest = 0
    for entry in _list(raw, "batches"):
        entry = _object(entry, "batch")
        match = BATCH_ID.fullmatch(_string(entry, "id", "batch"))
        _require(match is not None and entry["id"] not in state.batches, "batch ids must be distinct b_<n>")
        assert match is not None
        highest = max(highest, int(match.group(1)))
        _require(_string(entry, "user_id", "batch") in state.users, "a batch must belong to an imported user")
        budget = _count(entry, "budget_units", "batch", low=1)
        _require(budget <= 100_000, "batch budget_units must be at most 100000")
        _count(entry, "spent_units", "batch")
        domains = _list(entry.get("domains"), "batch domains")
        _require(bool(domains) and all(isinstance(d, str) and d in state.dossiers for d in domains)
                 and len(set(domains)) == len(domains), "batch domains must be distinct imported dossiers")
        for pair in _list(entry.get("builds"), "batch builds"):
            _require(isinstance(pair, list) and len(pair) == 2 and pair[0] in domains and _is_int(pair[1])
                     and 1 <= pair[1] <= len(state.dossiers[pair[0]].builds), "batch builds must be imported builds")
        batch = codec.batch_from_json(entry)
        state.batches[batch.id] = batch
    _require(_is_int(raw_seq) and raw_seq >= highest, "batch_seq must be an integer at least the highest batch number")
    state.batch_seq = raw_seq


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
    if schema in (STAGE3_SCHEMA, STATE_SCHEMA):
        state.feed, state.feed_seq = _v3_feed(raw.get("changes"), raw.get("feed_seq"), state.dossiers, schema)
    if schema == STATE_SCHEMA:
        _import_batches(raw.get("batches"), raw.get("batch_seq"), state)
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


def carry_over_batch_counter(previous: State, imported: State) -> None:
    """Batch ids are never reused across an import (D-90)."""
    imported.batch_seq = max(previous.batch_seq, imported.batch_seq)


def carry_over_feed_counter(previous: State, imported: State) -> None:
    """The feed counter never decreases across an import (D-67)."""
    imported.feed_seq = max(previous.feed_seq, imported.feed_seq)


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
