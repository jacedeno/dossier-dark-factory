"""The dossier endpoints (stage-1.md §8, stage-2.md, stage-3.md), with idempotency on the two write paths
(stage-1.md §7), and the change feed."""

from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from app.builds import Researcher, start_build
from app.clock import Clock
from app.domains import normalise_domain
from app.clock import format_timestamp
from app.http import json_response, malformed, not_found, read_json_object, validation
from app.idempotency import Idempotency, canonical_body, required_key
from app.inputs import as_of_query, authenticated_user, digits_query, int_query, raw_query_value, true_at_query
from app.pages import parse_published
from app.reads import changes_view, dossier_as_of, dossier_view, history_view, values_at
from app.state import Dossier, Service, State, new_id
from app.web import page as web_page
from app.web import wants_html

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
CHANGES_LIMIT = 50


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
        record = start_build(state, dossier, received_at, researcher)
        response, status = _summary(dossier), 202
        idempotency.remember(response)
        state.save(dossiers=[dossier], builds=[(dossier, record)], idempotency=[idempotency.identity])
        return json_response(response, status)
    idempotency.remember(response)
    state.save(idempotency=[idempotency.identity])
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
    builds = []
    if not dossier.building:  # concurrent refreshes share the running build (stage-1.md §8)
        builds.append((dossier, start_build(state, dossier, received_at, researcher)))
    response = _summary(dossier)
    idempotency.remember(response)
    state.save(dossiers=[dossier] if builds else [], builds=builds, idempotency=[idempotency.identity])
    return json_response(response, 202)


def _dossier(request: Request, state: State) -> Dossier:
    dossier = state.dossiers.get(_domain(request.path_params["domain"]))
    if dossier is None:
        raise not_found("no dossier for this domain")
    return dossier


async def get_dossier(request: Request) -> Response:
    if wants_html(request):  # the browser's dossier screen shares this route
        return web_page()
    state, _, _ = _context(request)
    authenticated_user(request, state)
    domain = _domain(request.path_params["domain"])
    as_of = as_of_query(request)
    dossier = state.dossiers.get(domain)
    if dossier is None:
        raise not_found("no dossier for this domain")
    if as_of is None:
        return json_response(dossier_view(dossier))
    view = dossier_as_of(dossier, as_of.instant)
    if view is None:
        raise not_found("no build of this dossier completed ready at or before as_of")
    return json_response(view)


async def get_values(request: Request) -> Response:
    """``GET /dossiers/{domain}/values?true_at=&as_of=``: each field's value on a date (stage-3.md)."""
    state, clock, _ = _context(request)
    authenticated_user(request, state)
    domain = _domain(request.path_params["domain"])
    true_at = true_at_query(request)
    as_of = as_of_query(request)
    if as_of is None:
        as_of = parse_published(format_timestamp(clock.now()))
        assert as_of is not None
    dossier = state.dossiers.get(domain)
    if dossier is None:
        raise not_found("no dossier for this domain")
    fields = values_at(dossier, true_at, as_of.instant)
    if fields is None:
        raise not_found("no build of this dossier completed ready at or before as_of")
    shown = raw_query_value(request, "as_of") or as_of.text  # as the client wrote it, else the current time
    return json_response({"domain": dossier.domain, "true_at": true_at, "as_of": shown, "fields": fields})


async def get_history(request: Request) -> Response:
    """``GET /dossiers/{domain}/history``: every field's history, oldest first (stage-3.md)."""
    state, _, _ = _context(request)
    authenticated_user(request, state)
    return json_response(history_view(_dossier(request, state)))


async def list_changes(request: Request) -> Response:
    """``GET /changes?since=&limit=``: the change feed (stage-3.md, D-70)."""
    state, _, _ = _context(request)
    authenticated_user(request, state)
    since = digits_query(request, "since", 0, 0, None)
    limit = digits_query(request, "limit", CHANGES_LIMIT, 1, MAX_LIMIT)
    return json_response(changes_view(state, since, limit))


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
