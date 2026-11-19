"""The dossier endpoints (stage-1.md §8, stage-2.md), with idempotency on the two write paths (stage-1.md §7)."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from app.builds import Researcher, start_build
from app.clock import Clock
from app.domains import normalise_domain
from app.http import json_response, malformed, not_found, read_json_object, validation
from app.idempotency import Idempotency, canonical_body, required_key
from app.inputs import authenticated_user, int_query
from app.state import Dossier, Service, State, new_id
from app.web import page as web_page
from app.web import wants_html

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


def _context(request: Request) -> tuple[State, Clock, Researcher]:
    service: Service = request.app.state.service
    return service.state, request.app.state.clock, request.app.state.researcher


def _domain(raw: str) -> str:
    domain = normalise_domain(raw)
    if domain is None:
        raise validation("domain is not a valid host name")
    return domain


def _summary(dossier: Dossier) -> dict[str, Any]:
    return {"dossier_id": dossier.id, "domain": dossier.domain, "state": dossier.state}


def dossier_view(dossier: Dossier) -> dict[str, Any]:
    return {
        "dossier_id": dossier.id,
        "domain": dossier.domain,
        "state": dossier.state,
        "researched_at": dossier.researched_at,
        "spent_units": dossier.spent_units,
        "fields": dossier.fields,
    }


async def create_dossier(request: Request) -> Response:
    state, clock, researcher = _context(request)
    received_at = clock.now()
    user_id = authenticated_user(request, state)
    key = required_key(request)
    body = await read_json_object(request)
    # The body may have taken a while to arrive; resolve everything against the state current now.
    state, clock, researcher = _context(request)
    user_id = authenticated_user(request, state)
    known = {"domain": body["domain"]} if "domain" in body else {}
    idempotency = Idempotency(state, user_id, request, key, canonical_body(known))
    replay = idempotency.replay()
    if replay is not None:
        return replay
    if "domain" not in body:
        raise validation("domain is required")
    if not isinstance(body["domain"], str):
        raise malformed("domain must be a string")
    domain = _domain(body["domain"])
    dossier = state.dossiers.get(domain)
    if dossier is not None:
        response, status = _summary(dossier), 200
    else:
        dossier = Dossier(id=new_id("d"), domain=domain, state="building")
        state.dossiers[domain] = dossier
        start_build(dossier, received_at, researcher)
        response, status = _summary(dossier), 202
    idempotency.remember(response)
    return json_response(response, status)


async def refresh_dossier(request: Request) -> Response:
    state, clock, researcher = _context(request)
    received_at = clock.now()
    user_id = authenticated_user(request, state)
    key = required_key(request)
    idempotency = Idempotency(state, user_id, request, key, canonical_body({}))
    replay = idempotency.replay()
    if replay is not None:
        return replay
    dossier = state.dossiers.get(_domain(request.path_params["domain"]))
    if dossier is None:
        raise not_found("no dossier for this domain")
    if not dossier.building:
        start_build(dossier, received_at, researcher)
    response = _summary(dossier)
    idempotency.remember(response)
    return json_response(response, 202)


async def get_dossier(request: Request) -> Response:
    if wants_html(request):  # the browser's dossier screen shares this route
        return web_page()
    state, _, _ = _context(request)
    authenticated_user(request, state)
    dossier = state.dossiers.get(_domain(request.path_params["domain"]))
    if dossier is None:
        raise not_found("no dossier for this domain")
    return json_response(dossier_view(dossier))


async def list_dossiers(request: Request) -> Response:
    state, _, _ = _context(request)
    authenticated_user(request, state)
    limit = int_query(request, "limit", DEFAULT_LIMIT, 1, MAX_LIMIT)
    offset = int_query(request, "offset", 0, 0, None)
    query = (request.query_params.get("q") or "").casefold()
    matching = []
    for domain in sorted(state.dossiers):
        dossier = state.dossiers[domain]
        legal_name = dossier.fields["legal_name"]["value"]
        if query and query not in domain.casefold() and (legal_name is None or query not in legal_name.casefold()):
            continue
        matching.append({
            "dossier_id": dossier.id,
            "domain": dossier.domain,
            "state": dossier.state,
            "legal_name": legal_name,
            "researched_at": dossier.researched_at,
            "spent_units": dossier.spent_units,
        })
    page = matching[offset:offset + limit]
    return json_response({"dossiers": page, "has_more": offset + limit < len(matching)})
