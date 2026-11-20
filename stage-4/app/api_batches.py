"""The batch endpoints (stage-4.md "Batches"; decisions D-89 to D-92): ``POST /batches``, an idempotent write
path that starts builds under one shared budget, and ``GET /batches/{id}``."""

from __future__ import annotations

import math
from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from app.builds import Researcher, start_build
from app.domains import normalise_domain
from app.http import json_response, malformed, not_found, read_json_object, validation
from app.idempotency import Idempotency, canonical_body, required_key
from app.inputs import authenticated_user
from app.state import Batch, Dossier, Service, State, new_id

MAX_DOMAINS = 50
MIN_BUDGET, MAX_BUDGET = 1, 100_000
SET_ASIDE_UNITS = 1  # per new build: its domain search (D-91)


def _state(request: Request) -> State:
    service: Service = request.app.state.service
    return service.state


def batch_view(batch: Batch, state: State) -> dict[str, Any]:
    """The batch as both endpoints answer it: ``running`` while any build it started runs, else ``done``."""
    running = any(state.dossiers[domain].builds[number - 1].outcome is None for domain, number in batch.builds)
    return {
        "batch_id": batch.id,
        "state": "running" if running else "done",
        "budget_units": batch.budget_units,
        "spent_units": batch.spent_units,
        "dossiers": [{"domain": domain, "state": state.dossiers[domain].state} for domain in batch.domains],
    }


def _domains(body: dict[str, Any]) -> list[str]:
    """``domains`` checked in D-89's order and normalised."""
    if "domains" not in body:
        raise validation("domains is required")
    raw = body["domains"]
    if not isinstance(raw, list):
        raise malformed("domains must be a list")
    if not 1 <= len(raw) <= MAX_DOMAINS:
        raise validation(f"domains must have 1 to {MAX_DOMAINS} entries")
    if not all(isinstance(entry, str) for entry in raw):
        raise malformed("each entry of domains must be a string")
    domains = [normalise_domain(entry) for entry in raw]
    if any(domain is None for domain in domains):
        raise validation("an entry of domains is not a valid host name")
    if len(set(domains)) != len(domains):
        raise validation("two entries of domains are the same after normalisation")
    return domains  # type: ignore[return-value]


def _budget(body: dict[str, Any]) -> int:
    """``budget_units``: an integer from 1 to 100000, whatever the JSON type it is sent as (D-89)."""
    raw = body.get("budget_units")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not math.isfinite(raw) or raw != int(raw):
        raise validation("budget_units must be an integer")
    if not MIN_BUDGET <= raw <= MAX_BUDGET:
        raise validation(f"budget_units must be {MIN_BUDGET} to {MAX_BUDGET}")
    return int(raw)


async def create_batch(request: Request) -> Response:
    state = _state(request)
    received_at = request.app.state.clock.now()
    authenticated_user(request, state)
    key = required_key(request)
    body = await read_json_object(request)
    # The body may have taken a while to arrive; resolve everything against the state current now.
    state = _state(request)
    researcher: Researcher = request.app.state.researcher
    user_id = authenticated_user(request, state)
    known = {name: body[name] for name in ("domains", "budget_units") if name in body}
    idempotency = Idempotency(state, user_id, request, key, canonical_body(known))
    replay = idempotency.replay()
    if replay is not None:
        return replay
    domains = _domains(body)
    budget = _budget(body)
    state.batch_seq += 1
    batch = Batch(id=f"b_{state.batch_seq}", user_id=user_id, budget_units=budget, domains=domains)
    new = [domain for domain in domains if domain not in state.dossiers]
    for domain in new[:budget // SET_ASIDE_UNITS]:  # in request order, while the budget lasts
        batch.set_aside[domain] = SET_ASIDE_UNITS
    started = []
    for domain in new:
        dossier = Dossier(id=new_id("d"), domain=domain, state="building")
        state.dossiers[domain] = dossier
        started.append((dossier, start_build(state, dossier, received_at, researcher, batch)))
    state.batches[batch.id] = batch
    response = batch_view(batch, state)
    idempotency.remember(response)
    state.save(dossiers=[d for d, _ in started], builds=started, batches=[batch], idempotency=[idempotency.identity])
    return json_response(response, 202)


async def get_batch(request: Request) -> Response:
    state = _state(request)
    user_id = authenticated_user(request, state)
    batch = state.batches.get(request.path_params["batch_id"])
    if batch is None or batch.user_id != user_id:
        raise not_found("no such batch")
    return json_response(batch_view(batch, state))
