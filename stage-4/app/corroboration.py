"""Since when a value has been corroborated: standing origins over a dossier's ready builds
(stage-4.md "Origins"; decisions D-86, D-87).

A pure module: no I/O. Only ready builds gather (D-62). For one of the six fields, the selected value's
standing origins are the origins of its candidates in every ready build from the one that added the
field's latest history entry (the build that made it selected) onward; ``corroborated_since`` is the
time of the first of those builds after which they number two or more. For ``executives`` and
``investors`` each member has its own standing origins, gathered from the build after which it last
became a member onward; the field's ``corroborated_since`` is the latest of the members' times, and null
while some member has fewer than two or the field is ``unknown``.
"""

from __future__ import annotations

from typing import Any

from app.candidates import decide_fields, member_candidates, member_keys
from app.state import BuildRecord, Dossier
from app.support import ALL_FIELDS, EXECUTIVES, INVESTORS

GROUPED = (EXECUTIVES, INVESTORS)


def _decided(record: BuildRecord) -> dict[str, dict[str, Any]]:
    """The fields a ready build selected, computed once per build record."""
    if record.decided is None:
        record.decided = decide_fields(record.candidates())
    return record.decided


def _reach(builds: list[BuildRecord], name: str, key: Any) -> BuildRecord | None:
    """The first of ``builds`` after which the member's candidates in them have two or more origins."""
    standing: set[str] = set()
    for record in builds:
        standing.update(c.source for c in member_candidates(name, key, record.candidates()))
        if len(standing) >= 2:
            return record
    return None


def _single_since(dossier: Dossier, name: str, field: dict[str, Any], ready: list[BuildRecord]) -> str | None:
    entries = [h for h in dossier.history[name] if h.build <= ready[-1].number]
    start = entries[-1].build if entries else ready[0].number
    reached = _reach([b for b in ready if b.number >= start], name, field["value"])
    return reached.time if reached is not None else None


def _grouped_since(name: str, field: dict[str, Any], ready: list[BuildRecord]) -> str | None:
    """The latest reach time over the current members; each member's builds start where it last joined."""
    joined: dict[Any, int] = {}  # member -> index in ``ready`` of the build after which it last became one
    previous: set[Any] = set()
    for index, record in enumerate(ready):
        current = set(member_keys(name, _decided(record)[name]))
        for key in current - previous:
            joined[key] = index
        previous = current
    latest: BuildRecord | None = None
    for key in member_keys(name, field):
        reached = _reach(ready[joined.get(key, 0):], name, key)
        if reached is None:
            return None
        if latest is None or reached.number > latest.number:
            latest = reached
    return latest.time if latest is not None else None


def add_corroborated_since(dossier: Dossier, upto: BuildRecord, fields: dict[str, dict[str, Any]]) -> None:
    """Fill each field's ``corroborated_since`` for the dossier as it stood after the ready build ``upto``.

    ``fields`` are the fields that build selected; the history must already hold the entries it added.
    """
    ready = [b for b in dossier.builds if b.ready and b.number <= upto.number]
    for name in ALL_FIELDS:
        field = fields[name]
        if field["value"] is None or not ready:
            field["corroborated_since"] = None
        elif name in GROUPED:
            field["corroborated_since"] = _grouped_since(name, field, ready)
        else:
            field["corroborated_since"] = _single_since(dossier, name, field, ready)
