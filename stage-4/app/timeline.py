"""Change over time: page versions, what held on a date, and how a build's new values enter the history
(stage-3.md "Two times per value", "Changes and corrections", "GET /dossiers/{domain}/values"; stage-4.md
"Investors"; decisions D-62, D-64, D-66, D-85).

A pure module: no I/O, no state. The entry points are

- :func:`with_learned_at` -- a ready build's page versions with each candidate's ``learned_at``;
- :func:`holding_candidates` -- the candidates of every page version that holds on a date;
- :func:`value_fields` -- each field's value on a date, chosen from those candidates;
- :func:`advance` -- the fields a ready build leaves and the history entries it adds;
- :func:`history_entry` and :func:`feed_entry` -- the JSON of those entries.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Iterable

from app.candidates import Candidate, decide_fields
from app.support import ALL_FIELDS, EXECUTIVES, INVESTORS, TITLES

INITIAL, CHANGE, CORRECTION = "initial", "change", "correction"


@dataclass(frozen=True)
class PageVersion:
    """What one ready build gathered from one URL: its ``true_from`` and its candidates (possibly none)."""

    url: str
    true_from: str | None
    candidates: tuple[Candidate, ...]


# --- learned_at (D-62) -------------------------------------------------------------------------------


def with_learned_at(versions: Iterable[PageVersion], earlier: Iterable[Candidate],
                    build_time: str) -> list[PageVersion]:
    """The versions with each candidate's ``learned_at``: that of the first earlier candidate with the same key
    (``earlier`` in build order, every candidate of the dossier's earlier ready builds), else ``build_time``."""
    first: dict[tuple[Any, ...], str] = {}
    for candidate in earlier:
        first.setdefault(candidate.key(), candidate.learned_at or candidate.retrieved_at)
    return [replace(v, candidates=tuple(replace(c, learned_at=first.get(c.key(), build_time)) for c in v.candidates))
            for v in versions]


# --- page versions (D-66) ------------------------------------------------------------------------------


def holding_candidates(builds: Iterable[Iterable[PageVersion]], true_at: str) -> list[Candidate]:
    """The candidates of every version that holds on ``true_at`` (``YYYY-MM-DD``).

    ``builds`` gives each ready build's versions, builds in build order. Per URL: a later version with
    ``true_from`` t replaces every earlier version whose ``true_from`` is on or after t, and the latest
    earlier version it does not replace stops holding on t; a later version with no ``true_from`` replaces
    every earlier version and itself holds on no date. A version holds on d when ``true_from <= d < end``.
    """
    live: dict[str, list[list[Any]]] = {}  # url -> [[version, end or None], ...] in build order
    for versions in builds:
        for version in versions:
            earlier = live.setdefault(version.url, [])
            if version.true_from is None:
                earlier.clear()  # it replaces them all, and holds on no date itself
                continue
            earlier[:] = [entry for entry in earlier if entry[0].true_from < version.true_from]
            if earlier:
                end = earlier[-1][1]
                earlier[-1][1] = version.true_from if end is None else min(end, version.true_from)
            earlier.append([version, None])
    return [candidate
            for entries in live.values()
            for version, end in entries
            if version.true_from <= true_at and (end is None or true_at < end)
            for candidate in version.candidates]


VALUE_KEYS = ("value", "true_from", "citations", "origins", "corroborated", "corroborated_since")


def value_fields(candidates: list[Candidate]) -> dict[str, dict[str, Any]]:
    """Each field's value, ``true_from``, citations, ``origins`` and ``corroborated`` chosen from ``candidates``
    by the selection rule (``corroborated_since`` left null: it depends on the builds, D-87)."""
    return {name: {key: field[key] for key in VALUE_KEYS} for name, field in decide_fields(candidates).items()}


# --- history typing (D-64) -------------------------------------------------------------------------------


def entry_type(old: dict[str, Any], new: dict[str, Any]) -> str | None:
    """``change``, ``correction`` or ``None`` (same value: no entry) for one of the six fields."""
    if old["value"] == new["value"]:
        return None
    if (old["value"] is not None and new["value"] is not None and old["true_from"] is not None
            and new["true_from"] is not None and new["true_from"] <= old["true_from"]):
        return CORRECTION
    return CHANGE


def members(field: dict[str, Any]) -> dict[str, tuple[str, str | None]]:
    """``executives`` members by title: (name, ``true_from`` of the title's selected candidate)."""
    return {c["title"]: (c["value"], c["true_from"]) for c in field["candidates"] if c["selected"]}


def executives_entry_type(old: dict[str, Any], new: dict[str, Any]) -> str | None:
    """``change``, ``correction`` or ``None`` for ``executives``, typed by title (stage-3.md "Executives")."""
    before, after = members(old), members(new)
    differing = [t for t in TITLES if (t in before) != (t in after) or (t in before and before[t][0] != after[t][0])]
    if not differing:
        return None

    def counts_as_correction(title: str) -> bool:
        if title not in before or title not in after:
            return False
        earlier, later = before[title][1], after[title][1]
        return earlier is not None and later is not None and later <= earlier

    return CORRECTION if all(counts_as_correction(t) for t in differing) else CHANGE


def member_true_from(field: dict[str, Any], name: str) -> str | None:
    """An ``investors`` name's ``true_from``: the earliest non-null among the field's candidates with that name."""
    dates = [c["true_from"] for c in field["candidates"] if c["value"] == name and c["true_from"] is not None]
    return min(dates) if dates else None


def investors_entry_type(old: dict[str, Any], new: dict[str, Any]) -> str | None:
    """``change``, ``correction`` or ``None`` for ``investors``, typed by name (stage-4.md "Investors", D-85).

    A name in the new value and not the earlier one counts as a correction when its ``true_from`` and the
    earlier value's are both set and its own is on or before the earlier value's; a name only in the earlier
    value never does. The entry is a correction when every name in exactly one of the values counts.
    """
    before, after = set(old["value"] or ()), set(new["value"] or ())
    if before == after:
        return None

    def counts_as_correction(name: str) -> bool:
        if name not in after or old["true_from"] is None:
            return False
        own = member_true_from(new, name)
        return own is not None and own <= old["true_from"]

    return CORRECTION if all(counts_as_correction(n) for n in before ^ after) else CHANGE


def advance(previous: dict[str, dict[str, Any]], first_ready: bool, decided: dict[str, dict[str, Any]],
            build_time: str) -> tuple[dict[str, dict[str, Any]], list[tuple[str, str]]]:
    """The fields a ready build leaves and the (field, type) of each history entry it adds, in field order.

    ``previous`` are the dossier's fields before the build completes, ``decided`` the build's own (with
    ``learned_at`` unset), ``first_ready`` whether no build of the dossier completed ready before. A field's
    ``learned_at`` is the time of the build that added its latest entry; a field with no value has none.
    """
    fields: dict[str, dict[str, Any]] = {}
    entries: list[tuple[str, str]] = []
    for name in ALL_FIELDS:
        old, new = previous[name], decided[name]
        if first_ready:
            kind = INITIAL if new["value"] is not None else None
        elif name == EXECUTIVES:
            kind = executives_entry_type(old, new)
        elif name == INVESTORS:
            kind = investors_entry_type(old, new)
        else:
            kind = entry_type(old, new)
        if kind is not None:
            entries.append((name, kind))
            learned_at = build_time
        else:
            learned_at = old["learned_at"]
        fields[name] = {**new, "learned_at": learned_at if new["value"] is not None else None}
    return fields, entries


def history_entry(kind: str, field: dict[str, Any], learned_at: str) -> dict[str, Any]:
    """The history entry recording ``field``'s selected value, which the build at ``learned_at`` made selected.

    An entry recording that a value disappeared has no ``true_from`` and no citations, but keeps the time
    of the build that recorded it.
    """
    return {"type": kind, "value": field["value"], "true_from": field["true_from"], "learned_at": learned_at,
            "citations": field["citations"]}


def feed_entry(seq: int, domain: str, name: str, kind: str, before: Any, field: dict[str, Any],
               build_time: str) -> dict[str, Any]:
    """The change feed entry for a ``change`` or ``correction`` (D-70)."""
    return {"seq": seq, "domain": domain, "field": name, "type": kind, "from": before, "to": field["value"],
            "true_from": field["true_from"], "learned_at": build_time}
