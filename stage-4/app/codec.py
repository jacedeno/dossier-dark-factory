"""The JSON form of the state's parts, shared by the durable store and the state export (D-71, D-72).

Pure functions: each ``*_json`` gives plain JSON values, each ``*_from_json`` reads them back. Readers
assume the shape their writer gives; the import vets untrusted input before it reaches them.
"""

from __future__ import annotations

from typing import Any

from app.candidates import Candidate
from app.state import Batch, BuildRecord, Dossier, HistoryEntry, User
from app.timeline import PageVersion


def candidate_json(c: Candidate) -> dict[str, Any]:
    head: dict[str, Any] = {"title": c.title} if c.title is not None else {}
    return {"field": c.field, **head, "value": c.value, "url": c.url, "excerpt": c.excerpt, "provider": c.provider,
            "kind": c.kind, "published_at": c.published_at, "retrieved_at": c.retrieved_at,
            "true_from": c.true_from, "learned_at": c.learned_at, "origin": c.origin}


def candidate_from_json(raw: dict[str, Any]) -> Candidate:
    return Candidate(raw["field"], raw["value"], raw["url"], raw["excerpt"], raw["provider"], raw["kind"],
                     raw["published_at"], raw["retrieved_at"], raw["true_from"], raw["learned_at"], raw.get("title"),
                     raw.get("origin"))


def version_json(v: PageVersion) -> dict[str, Any]:
    return {"url": v.url, "true_from": v.true_from, "candidates": [candidate_json(c) for c in v.candidates]}


def version_from_json(raw: dict[str, Any]) -> PageVersion:
    return PageVersion(raw["url"], raw["true_from"], tuple(candidate_from_json(c) for c in raw["candidates"]))


def build_json(b: BuildRecord) -> dict[str, Any]:
    return {"number": b.number, "time": b.time, "outcome": b.outcome, "units": b.units,
            "versions": [version_json(v) for v in b.versions]}


def build_from_json(raw: dict[str, Any]) -> BuildRecord:
    return BuildRecord(number=raw["number"], time=raw["time"], outcome=raw["outcome"], units=raw["units"],
                       versions=[version_from_json(v) for v in raw["versions"]])


def history_json(h: HistoryEntry) -> dict[str, Any]:
    return {"build": h.build, **h.entry}


def history_from_json(raw: dict[str, Any]) -> HistoryEntry:
    entry = dict(raw)
    return HistoryEntry(build=entry.pop("build"), entry=entry)


def dossier_json(d: Dossier) -> dict[str, Any]:
    """The dossier's own row: everything but its builds and history, which have rows of their own."""
    return {"id": d.id, "domain": d.domain, "state": d.state, "completed_state": d.completed_state,
            "researched_at": d.researched_at, "spent_units": d.spent_units, "fields": d.fields}


def dossier_from_json(raw: dict[str, Any]) -> Dossier:
    return Dossier(id=raw["id"], domain=raw["domain"], state=raw["state"], fields=raw["fields"],
                   researched_at=raw["researched_at"], spent_units=raw["spent_units"],
                   completed_state=raw["completed_state"])


def user_json(u: User) -> dict[str, Any]:
    return {"id": u.id, "email": u.email, "password_hash": u.password_hash, "display_name": u.display_name}


def user_from_json(raw: dict[str, Any]) -> User:
    return User(id=raw["id"], email=raw["email"], password_hash=raw["password_hash"], display_name=raw["display_name"])


def batch_json(b: Batch) -> dict[str, Any]:
    return {"id": b.id, "user_id": b.user_id, "budget_units": b.budget_units, "domains": list(b.domains),
            "spent_units": b.spent_units, "builds": [[domain, number] for domain, number in b.builds]}


def batch_from_json(raw: dict[str, Any]) -> Batch:
    return Batch(id=raw["id"], user_id=raw["user_id"], budget_units=raw["budget_units"], domains=list(raw["domains"]),
                 spent_units=raw["spent_units"], builds=[(domain, number) for domain, number in raw["builds"]])
