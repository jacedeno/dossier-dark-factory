"""Export and import through the HTTP interface (spec §10)."""

from __future__ import annotations

import asyncio
import copy

import pytest
from starlette.testclient import TestClient

from app.main import build_app
from tests.test_dossiers_api import FIXTURE, ScriptedResearcher


@pytest.fixture
def researcher():
    return ScriptedResearcher()


def make_client(researcher):
    return TestClient(build_app(researcher))


def login(client, email="ada@example.com"):
    return client.post("/auth/login", json={"email": email, "password": "correct horse"}).json()["token"]


def test_round_trip_keeps_tokens_dossiers_and_replays(researcher):
    with make_client(researcher) as source, make_client(ScriptedResearcher()) as destination:
        source.post("/_test/reset", json=FIXTURE)
        token = login(source)
        h = {"Authorization": f"Bearer {token}", "Idempotency-Key": "k1"}
        created = source.post("/dossiers", json={"domain": "acme.test"}, headers=h).json()
        signup = source.post("/auth/signup", json={"email": "cy@example.com", "password": "12345678",
                                                   "display_name": "Cy"}).json()
        exported = source.get("/_test/export")
        assert exported.status_code == 200
        document = exported.json()
        assert document["track"] == "dossier" and document["format_version"] == 1

        destination.post("/_test/reset", json={"now": "2027-01-01T00:00:00+00:00", "users": []})
        destination.post("/_test/clock", json={"now": "2027-02-01T00:00:00+00:00"})
        assert destination.post("/_test/import", json=document).status_code == 204
        assert destination.post("/_test/import", json=document).status_code == 204  # replacement, not merge

        read = destination.get("/dossiers/acme.test", headers={"Authorization": f"Bearer {token}"}).json()
        assert read == source.get("/dossiers/acme.test", headers={"Authorization": f"Bearer {token}"}).json()
        replay = destination.post("/dossiers", json={"domain": "acme.test"}, headers=h)
        assert replay.status_code == 200 and replay.json() == created
        assert destination.post("/auth/login", json={"email": "cy@example.com", "password": "12345678"}) \
            .json()["user_id"] == signup["user_id"]
        listed = destination.get("/dossiers", headers={"Authorization": f"Bearer {token}"}).json()["dossiers"]
        assert len(listed) == 1
        assert researcher.calls == ["acme.test"]
        # import does not move the clock: an earlier time than the destination's is still refused
        assert destination.post("/_test/clock", json={"now": "2027-01-15T00:00:00+00:00"}).status_code == 422


def test_import_removes_previous_destination_data(researcher):
    with make_client(researcher) as source, make_client(ScriptedResearcher()) as destination:
        source.post("/_test/reset", json={"now": "2026-03-01T09:00:00+00:00", "users": []})
        document = source.get("/_test/export").json()
        destination.post("/_test/reset", json=FIXTURE)
        old_token = login(destination)
        destination.post("/_test/import", json=document)
        assert destination.get("/dossiers", headers={"Authorization": f"Bearer {old_token}"}).status_code == 401
        assert destination.post("/auth/login", json={"email": "ada@example.com", "password": "correct horse"}) \
            .status_code == 401


def test_building_dossier_exports_as_last_completed_build(researcher):
    with make_client(researcher) as client:
        client.post("/_test/reset", json=FIXTURE)
        h = {"Authorization": f"Bearer {login(client)}"}
        client.post("/dossiers", json={"domain": "done.test"}, headers={**h, "Idempotency-Key": "a"})
        researcher.hold = asyncio.Event()
        client.post("/dossiers/done.test/refresh", headers={**h, "Idempotency-Key": "b"})
        client.post("/dossiers", json={"domain": "never.test"}, headers={**h, "Idempotency-Key": "c"})
        document = client.get("/_test/export").json()
        client.post("/_test/import", json=document)
        done = client.get("/dossiers/done.test", headers=h).json()
        never = client.get("/dossiers/never.test", headers=h).json()
        assert done["state"] == "ready" and done["fields"]["legal_name"]["status"] == "known"
        assert never["state"] == "failed" and never["researched_at"] is None
        assert all(f["status"] == "unknown" for f in never["fields"].values())


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("track"),
        lambda d: d.update(track="other"),
        lambda d: d.update(format_version=2),
        lambda d: d.pop("state"),
        lambda d: d.update(state=[]),
        lambda d: d["state"].update(users="x"),
        lambda d: d["state"]["dossiers"][0].update(state="building"),
        lambda d: d["state"]["dossiers"][0]["fields"].pop("ceo"),
        lambda d: d["state"]["dossiers"][0].update(spent_units=-1),
        lambda d: d["state"]["tokens"].update(t="nobody"),
        lambda d: d["state"]["users"][0].update(password_hash="plain"),
    ],
)
def test_invalid_import_is_422_and_changes_nothing(researcher, mutate):
    with make_client(researcher) as client:
        client.post("/_test/reset", json=FIXTURE)
        h = {"Authorization": f"Bearer {login(client)}"}
        client.post("/dossiers", json={"domain": "acme.test"}, headers={**h, "Idempotency-Key": "a"})
        document = client.get("/_test/export").json()
        broken = copy.deepcopy(document)
        mutate(broken)
        response = client.post("/_test/import", json=broken)
        assert response.status_code == 422 and response.json()["error"]["code"] == "validation_failed"
        assert client.get("/dossiers/acme.test", headers=h).status_code == 200


def test_import_of_unparseable_body_is_400(researcher):
    with make_client(researcher) as client:
        response = client.post("/_test/import", content=b"nope", headers={"content-type": "application/json"})
        assert response.status_code == 400
