"""Batches: validation, idempotency, ownership, the shared budget and state (stage-4.md "Batches"; D-89 to D-92)."""

from __future__ import annotations

import asyncio

import pytest
from starlette.testclient import TestClient

from app.builds import BuildOutcome
from app.candidates import Candidate
from app.ledger import BUILD_CAP
from app.main import build_app
from app.timeline import PageVersion

FIXTURE = {
    "now": "2026-03-01T09:00:00+00:00",
    "users": [
        {"id": "u_ada", "email": "ada@example.com", "password": "correct horse", "display_name": "Ada"},
        {"id": "u_bob", "email": "bob@example.com", "password": "correct horse", "display_name": "Bob"},
    ],
}


class GreedyResearcher:
    """Makes its domain search (1 unit), then reserves ``chunk`` units at a time until refused; a build that got
    its domain search finds a legal name. ``hold`` keeps builds running until set."""

    def __init__(self, chunk: int = 7) -> None:
        self.chunk = chunk
        self.hold: asyncio.Event | None = None
        self.spent: dict[str, int] = {}

    async def research(self, domain, spending, retrieved_at):
        first = spending.reserve(1, domain_search=True)
        units = 1 if first else 0
        await asyncio.sleep(0)  # let the batch's other builds interleave
        while spending.reserve(self.chunk) is not None:
            units += self.chunk
            await asyncio.sleep(0)
        if self.hold is not None:
            await self.hold.wait()
        self.spent[domain] = units
        if first is None:
            return BuildOutcome(succeeded=units > 0)
        found = Candidate("legal_name", f"{domain} Inc.", f"https://{domain}/", "x", "nimble", "own", None,
                          retrieved_at)
        return BuildOutcome(succeeded=True, versions=[PageVersion(found.url, None, (found,))])


@pytest.fixture
def researcher():
    return GreedyResearcher()


@pytest.fixture
def client(researcher):
    with TestClient(build_app(researcher)) as c:
        assert c.post("/_test/reset", json=FIXTURE).status_code == 204
        yield c


def auth(client, email="ada@example.com", key=None):
    token = client.post("/auth/login", json={"email": email, "password": "correct horse"}).json()["token"]
    result = {"Authorization": f"Bearer {token}"}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def wait_done(client, batch_id, h):
    for _ in range(200):
        body = client.get(f"/batches/{batch_id}", headers=h).json()
        if body["state"] == "done":
            return body
        asyncio.run(asyncio.sleep(0.01))
    raise AssertionError("batch did not finish")


DOMAINS = ["a.test", "b.test", "c.test"]


def test_batch_starts_builds_and_reports_running_then_done(client):
    h = auth(client, key="k1")
    response = client.post("/batches", json={"domains": ["A.test", "www.b.test.", "c.test"], "budget_units": 500},
                           headers=h)
    assert response.status_code == 202
    body = response.json()
    assert body["batch_id"] == "b_1" and body["budget_units"] == 500
    assert [d["domain"] for d in body["dossiers"]] == DOMAINS
    done = wait_done(client, "b_1", h)
    assert all(d["state"] == "ready" for d in done["dossiers"])
    total = sum(client.get(f"/dossiers/{d}", headers=h).json()["spent_units"] for d in DOMAINS)
    assert done["spent_units"] == total
    assert all(client.get(f"/dossiers/{d}", headers=h).json()["spent_units"] <= BUILD_CAP for d in DOMAINS)
    assert client.post("/batches", json={"domains": ["d.test"], "budget_units": 5},
                       headers=auth(client, key="k2")).json()["batch_id"] == "b_2"


def test_shared_budget_is_never_exceeded_and_every_build_gets_its_domain_search(client, researcher):
    h = auth(client, key="k1")
    body = client.post("/batches", json={"domains": DOMAINS, "budget_units": 10}, headers=h).json()
    done = wait_done(client, body["batch_id"], h)
    assert done["spent_units"] <= 10
    assert all(units >= 1 for units in researcher.spent.values())  # the set-aside kept a unit for each
    assert all(d["state"] == "ready" for d in done["dossiers"])


def test_budget_smaller_than_the_builds_sets_aside_in_request_order(client, researcher):
    h = auth(client, key="k1")
    body = client.post("/batches", json={"domains": DOMAINS, "budget_units": 2}, headers=h).json()
    done = wait_done(client, body["batch_id"], h)
    assert done["spent_units"] == 2
    assert researcher.spent == {"a.test": 1, "b.test": 1, "c.test": 0}


def test_existing_dossiers_are_not_researched_and_cost_nothing(client, researcher):
    h = auth(client, key="k0")
    client.post("/dossiers", json={"domain": "a.test"}, headers=h)
    wait = auth(client)
    for _ in range(100):
        if client.get("/dossiers/a.test", headers=wait).json()["state"] != "building":
            break
        asyncio.run(asyncio.sleep(0.01))
    spent_before = client.get("/dossiers/a.test", headers=wait).json()["spent_units"]
    body = client.post("/batches", json={"domains": ["a.test"], "budget_units": 50}, headers=auth(client, key="k1"))
    assert body.status_code == 202
    assert body.json()["state"] == "done" and body.json()["spent_units"] == 0
    assert body.json()["dossiers"] == [{"domain": "a.test", "state": "ready"}]
    assert client.get("/dossiers/a.test", headers=wait).json()["spent_units"] == spent_before


def test_idempotent_replay_and_conflict(client):
    h = auth(client, key="same")
    first = client.post("/batches", json={"domains": ["a.test"], "budget_units": 9}, headers=h)
    again = client.post("/batches", json={"budget_units": 9, "domains": ["a.test"], "extra": 1}, headers=h)
    assert again.status_code == 200 and again.json() == first.json()
    conflict = client.post("/batches", json={"domains": ["a.test"], "budget_units": 10}, headers=h)
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "idempotency_key_reuse"
    # the same domains written differently are a different body
    assert client.post("/batches", json={"domains": ["A.test"], "budget_units": 9}, headers=h).status_code == 409


def test_ownership_and_unknown_batches(client):
    body = client.post("/batches", json={"domains": ["a.test"], "budget_units": 9},
                       headers=auth(client, key="k")).json()
    assert client.get(f"/batches/{body['batch_id']}", headers=auth(client, "bob@example.com")).status_code == 404
    assert client.get("/batches/b_99", headers=auth(client)).json()["error"]["code"] == "not_found"
    assert client.get(f"/batches/{body['batch_id']}").status_code == 401


@pytest.mark.parametrize("payload, status", [
    ({"budget_units": 5}, 422),
    ({"domains": [], "budget_units": 5}, 422),
    ({"domains": [f"d{i}.test" for i in range(51)], "budget_units": 5}, 422),
    ({"domains": "a.test", "budget_units": 5}, 400),
    ({"domains": [1], "budget_units": 5}, 400),
    ({"domains": ["not a domain"], "budget_units": 5}, 422),
    ({"domains": ["a.test", "WWW.A.test"], "budget_units": 5}, 422),
    ({"domains": ["a.test"]}, 422),
    ({"domains": ["a.test"], "budget_units": "200"}, 422),
    ({"domains": ["a.test"], "budget_units": True}, 422),
    ({"domains": ["a.test"], "budget_units": 1.5}, 422),
    ({"domains": ["a.test"], "budget_units": None}, 422),
    ({"domains": ["a.test"], "budget_units": 0}, 422),
    ({"domains": ["a.test"], "budget_units": 100001}, 422),
    ([], 400),
])
def test_validation(client, payload, status):
    response = client.post("/batches", json=payload, headers=auth(client, key="k"))
    assert response.status_code == status
    assert client.get("/dossiers", headers=auth(client)).json()["dossiers"] == []


def test_validation_order_and_boundaries(client):
    assert client.post("/batches", json={}).status_code == 401
    assert client.post("/batches", json={}, headers=auth(client)).json()["error"]["code"] == "missing_idempotency_key"
    assert client.post("/batches", json={}, headers=auth(client, key="x" * 256)).status_code == 422
    assert client.post("/batches", content=b"nope", headers=auth(client, key="k")).status_code == 400
    ok = client.post("/batches", json={"domains": [f"d{i}.test" for i in range(50)], "budget_units": 100000},
                     headers=auth(client, key="k50"))
    assert ok.status_code == 202
    assert client.post("/batches", json={"domains": ["z.test"], "budget_units": 1.0},
                       headers=auth(client, key="kf")).status_code == 202


def test_batches_survive_export_free_restart_store(client, researcher, tmp_path):
    h = auth(client, key="k")
    body = client.post("/batches", json={"domains": ["a.test"], "budget_units": 9}, headers=h).json()
    wait_done(client, body["batch_id"], h)
    state = client.app.state.service.state
    stored, _ = state.store.load()
    assert stored.batches["b_1"].spent_units == state.batches["b_1"].spent_units
    assert stored.batch_seq == 1
