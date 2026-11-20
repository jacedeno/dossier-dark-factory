"""The reads over a dossier's past: ``?as_of=``, ``/values``, ``/history`` and the change feed
(stage-3.md; decisions D-66, D-68, D-70).

Pure functions of the state: no I/O and no awaits, so each read sees one consistent state.
"""

from __future__ import annotations

from bisect import bisect_right
from decimal import Decimal
from typing import Any

from app.candidates import decide_fields
from app.corroboration import add_corroborated_since
from app.pages import parse_published
from app.state import BuildRecord, Dossier, State
from app.support import ALL_FIELDS
from app.timeline import holding_candidates, value_fields


def build_instant(record: BuildRecord) -> Decimal:
    """The build's time as an instant, so times written with different offsets compare as instants."""
    published = parse_published(record.time)
    assert published is not None, record.time
    return published.instant


def dossier_view(dossier: Dossier) -> dict[str, Any]:
    """``GET /dossiers/{domain}`` without ``as_of``."""
    return {
        "dossier_id": dossier.id,
        "domain": dossier.domain,
        "state": dossier.state,
        "researched_at": dossier.researched_at,
        "spent_units": dossier.spent_units,
        "fields": dossier.fields,
    }


def dossier_as_of(dossier: Dossier, as_of: Decimal) -> dict[str, Any] | None:
    """The dossier as this service had it at ``as_of`` (D-68), or ``None`` when no build completed ready by then.

    The chosen build is the latest ready build whose time is at or before ``as_of``, the last in build
    order among builds with the same time. ``spent_units`` totals every completed build (ready or failed)
    whose time is at or before ``as_of``. Each field's ``learned_at`` is that of its latest history entry
    added by the chosen build or an earlier one; its ``true_from`` is the chosen build's selected candidate's.
    """
    chosen: BuildRecord | None = None
    chosen_at = Decimal(0)
    spent = 0
    for record in dossier.builds:
        if record.outcome is None:
            continue
        at = build_instant(record)
        if at > as_of:
            continue
        spent += record.units
        if record.ready and (chosen is None or at >= chosen_at):
            chosen, chosen_at = record, at
    if chosen is None:
        return None
    fields = decide_fields(chosen.candidates())
    for name in ALL_FIELDS:
        field = fields[name]
        if field["value"] is None:
            continue
        entries = [h for h in dossier.history[name] if h.build <= chosen.number]
        field["learned_at"] = entries[-1].entry["learned_at"] if entries else None
    add_corroborated_since(dossier, chosen, fields)
    return {
        "dossier_id": dossier.id,
        "domain": dossier.domain,
        "state": "ready",
        "researched_at": chosen.time,
        "spent_units": spent,
        "fields": fields,
    }


def values_at(dossier: Dossier, true_at: str, as_of: Decimal) -> dict[str, dict[str, Any]] | None:
    """Each field's value on ``true_at`` by the evidence known at ``as_of`` (D-66), or ``None`` when no build
    completed ready by ``as_of``.

    ``origins`` and ``corroborated`` come from the holding candidates with the chosen value; standing origins
    are defined only for the selected value, so ``corroborated_since`` is the ``?as_of=`` read's when the
    value is that read's selected value, else null (D-87).
    """
    known = [record.versions for record in dossier.builds if record.ready and build_instant(record) <= as_of]
    if not known:
        return None
    fields = value_fields(holding_candidates(known, true_at))
    view = dossier_as_of(dossier, as_of)
    assert view is not None
    for name, field in fields.items():
        selected = view["fields"][name]
        same = field["value"] is not None and field["value"] == selected["value"]
        field["corroborated_since"] = selected["corroborated_since"] if same else None
    return fields


def history_view(dossier: Dossier) -> dict[str, Any]:
    return {"domain": dossier.domain,
            "fields": {name: [h.entry for h in dossier.history[name]] for name in ALL_FIELDS}}


def changes_view(state: State, since: int, limit: int) -> dict[str, Any]:
    """The feed entries whose ``seq`` is greater than ``since``, at most ``limit`` of them, by ``seq``."""
    start = bisect_right(state.feed, since, key=lambda entry: entry["seq"])
    page = state.feed[start:start + limit]
    return {"changes": page, "has_more": start + limit < len(state.feed)}
