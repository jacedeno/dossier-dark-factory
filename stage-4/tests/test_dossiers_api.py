"""Dossier endpoints and idempotency through the HTTP interface, with a scripted researcher."""

from __future__ import annotations

import asyncio

import pytest
from starlette.testclient import TestClient

from app.builds import BuildOutcome
from app.candidates import Candidate
from app.timeline import PageVersion
from app.main import build_app

FIXTURE = {
    "now": "2026-03-01T09:00:00+00:00",
    "users": [
        {"id": "u_ada", "email": "ada@example.com", "password": "correct horse", "display_name": "Ada"},
        {"id": "u_bob", "email": "bob@example.com", "password": "correct horse", "display_name": "Bob"},
    ],
}


class ScriptedResearcher:
    """Spends 3 units, then either finishes with a legal name or waits until released."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.hold: asyncio.Event | None = None
        self.succeed = True

    async def research(self, domain, spend, retrieved_at):
        self.calls.append(domain)
        spend.reserve(3)
        if self.hold is not None:
            await self.hold.wait()
        found = Candidate("legal_name", f"{domain} Inc.", f"https://{domain}/", "x", "nimble", "own", None,
                          retrieved_at)
        return BuildOutcome(succeeded=self.succeed, versions=[PageVersion(found.url, None, (found,))])


@pytest.fixture
def researcher():
    return ScriptedResearcher()


@pytest.fixture
def client(researcher):
    with TestClient(build_app(researcher)) as c:
        assert c.post("/_test/reset", json=FIXTURE).status_code == 204
        yield c


def token(client, email="ada@example.com"):
    return client.post("/auth/login", json={"email": email, "password": "correct horse"}).json()["token"]


def headers(client, key=None, email="ada@example.com"):
    result = {"Authorization": f"Bearer {token(client, email)}"}
    if key is not None:
        result["Idempotency-Key"] = key
    return result


def code(response):
    return response.json()["error"]["code"]


def test_create_then_read(client, researcher):
    h = headers(client, "k1")
    created = client.post("/dossiers", json={"domain": "Acme-Robotics.TEST."}, headers=h)
    assert created.status_code == 202
    body = created.json()
    assert body["domain"] == "acme-robotics.test" and body["state"] == "building"
    read = client.get("/dossiers/www.acme-robotics.test", headers=h).json()
    assert read["state"] == "ready" and read["spent_units"] == 3
    assert read["researched_at"] == "2026-03-01T09:00:00+00:00"
    assert read["fields"]["legal_name"]["value"] == "acme-robotics.test Inc."
    assert list(read["fields"]) == ["legal_name", "hq_city", "ceo", "founded_year", "headcount_range",
                                    "funding_total", "executives", "investors"]
    again = client.post("/dossiers", json={"domain": "acme-robotics.test"}, headers=headers(client, "k2"))
    assert again.status_code == 200 and again.json() == {**body, "state": "ready"}
    assert researcher.calls == ["acme-robotics.test"]


def test_auth_comes_before_idempotency_key(client):
    response = client.post("/dossiers", json={"domain": "acme.test"})
    assert response.status_code == 401 and code(response) == "unauthenticated"
    bad = client.post("/dossiers", json={"domain": "acme.test"}, headers={"Authorization": "Bearer nope"})
    assert bad.status_code == 401


def test_missing_and_long_keys(client):
    h = headers(client)
    assert code(client.post("/dossiers", json={"domain": "acme.test"}, headers=h)) == "missing_idempotency_key"
    h["Idempotency-Key"] = ""
    assert client.post("/dossiers", json={"domain": "acme.test"}, headers=h).status_code == 400
    h["Idempotency-Key"] = "k" * 256
    assert client.post("/dossiers", json={"domain": "acme.test"}, headers=h).status_code == 422
    h["Idempotency-Key"] = "k" * 255
    assert client.post("/dossiers", json={"domain": "acme.test"}, headers=h).status_code == 202


@pytest.mark.parametrize(
    ("body", "status"),
    [({}, 422), ({"domain": 7}, 400), ({"domain": "https://acme.test/x"}, 422), ({"domain": "acme"}, 422),
     ({"domain": "-acme.test"}, 422), ({"domain": "a" * 64 + ".test"}, 422)],
)
def test_create_validation(client, body, status):
    assert client.post("/dossiers", json=body, headers=headers(client, "kv")).status_code == status


def test_replay_returns_original_body(client):
    h = headers(client, "same")
    first = client.post("/dossiers", json={"domain": "acme.test"}, headers=h)
    replay = client.post("/dossiers", json={"domain": "acme.test", "extra": 1}, headers=h)
    assert first.status_code == 202 and replay.status_code == 200 and replay.json() == first.json()
    conflict = client.post("/dossiers", json={"domain": "ACME.test"}, headers=h)
    assert conflict.status_code == 409 and code(conflict) == "idempotency_key_reuse"
    invalid = client.post("/dossiers", json={"domain": "not valid"}, headers=h)
    assert code(invalid) == "idempotency_key_reuse"


def test_keys_are_per_user_and_per_path(client):
    ada = headers(client, "shared")
    bob = headers(client, "shared", email="bob@example.com")
    assert client.post("/dossiers", json={"domain": "acme.test"}, headers=ada).status_code == 202
    assert client.post("/dossiers", json={"domain": "other.test"}, headers=bob).status_code == 202
    assert client.post("/dossiers/acme.test/refresh", headers=ada).status_code == 202


def test_failed_request_frees_its_key(client):
    h = headers(client, "retry")
    assert client.post("/dossiers", json={"domain": "bad domain"}, headers=h).status_code == 422
    assert client.post("/dossiers", json={"domain": "acme.test"}, headers=h).status_code == 202


def test_refresh(client, researcher):
    h = headers(client, "c")
    client.post("/dossiers", json={"domain": "acme.test"}, headers=h)
    assert code(client.post("/dossiers/nope.test/refresh", headers=headers(client, "r0"))) == "not_found"
    refreshed = client.post("/dossiers/acme.test/refresh", headers=headers(client, "r1"))
    assert refreshed.status_code == 202 and refreshed.json()["state"] == "building"
    replay = client.post("/dossiers/acme.test/refresh", json={"anything": 1}, headers=headers(client, "r1"))
    assert replay.status_code == 200 and replay.json() == refreshed.json()
    assert researcher.calls == ["acme.test", "acme.test"]
    assert client.get("/dossiers/acme.test", headers=h).json()["spent_units"] == 6


def test_failed_build_keeps_fields(client, researcher):
    h = headers(client, "c")
    client.post("/dossiers", json={"domain": "acme.test"}, headers=h)
    researcher.succeed = False
    client.post("/dossiers/acme.test/refresh", headers=headers(client, "r"))
    read = client.get("/dossiers/acme.test", headers=h).json()
    assert read["state"] == "failed" and read["fields"]["legal_name"]["status"] == "known"
    assert read["researched_at"] == "2026-03-01T09:00:00+00:00" and read["spent_units"] == 6


def test_get_errors(client):
    h = headers(client)
    assert client.get("/dossiers/acme.test").status_code == 401
    assert code(client.get("/dossiers/acme.test", headers=h)) == "not_found"
    assert code(client.get("/dossiers/acme", headers=h)) == "validation_failed"


def test_list(client):
    h = headers(client, "k")
    for i, domain in enumerate(["zeta.test", "alpha.test", "mid.test"]):
        client.post("/dossiers", json={"domain": domain}, headers={**h, "Idempotency-Key": f"k{i}"})
    listed = client.get("/dossiers", headers=h).json()
    assert [d["domain"] for d in listed["dossiers"]] == ["alpha.test", "mid.test", "zeta.test"]
    assert listed["has_more"] is False and listed["dossiers"][0]["legal_name"] == "alpha.test Inc."
    page = client.get("/dossiers?limit=1&offset=1", headers=h).json()
    assert [d["domain"] for d in page["dossiers"]] == ["mid.test"] and page["has_more"] is True
    assert [d["domain"] for d in client.get("/dossiers?q=ZET", headers=h).json()["dossiers"]] == ["zeta.test"]
    assert len(client.get("/dossiers?q=", headers=h).json()["dossiers"]) == 3
    for bad in ["limit=0", "limit=201", "limit=1e9", "limit=4.0", "limit=+4", "offset=-1", "limit="]:
        assert client.get(f"/dossiers?{bad}", headers=h).status_code == 422, bad


def test_reset_mid_build_leaves_new_state_alone(client, researcher):
    researcher.hold = asyncio.Event()
    h = headers(client, "c")
    client.post("/dossiers", json={"domain": "acme.test"}, headers=h)
    assert client.get("/dossiers/acme.test", headers=h).json()["state"] == "building"
    assert client.post("/_test/reset", json=FIXTURE).status_code == 204
    h = headers(client)
    assert client.get("/dossiers/acme.test", headers=h).status_code == 404
    assert client.get("/dossiers", headers=h).json()["dossiers"] == []
