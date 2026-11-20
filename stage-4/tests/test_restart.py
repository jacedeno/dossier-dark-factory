"""Restarts (stage-3.md "Restarts", D-71): a new process on the same data directory answers as before.

Each test runs one service, stops it, and starts another on the same directory. The abrupt kill itself
(docker kill -s KILL) is exercised against the container at delivery; here the stop also cancels a running
build without completing it, which is what a kill leaves behind.
"""

from __future__ import annotations

import asyncio

from starlette.testclient import TestClient

from app.main import build_app
from tests.test_time_api import DOMAIN, FIXTURE, T1, TEAM, Builds, page

AUTH_PATHS = [f"/dossiers/{DOMAIN}", f"/dossiers/{DOMAIN}?as_of=2026-03-01T09:00:00Z",
              f"/dossiers/{DOMAIN}?as_of={T1}", f"/dossiers/{DOMAIN}/values?true_at=2025-01-01",
              f"/dossiers/{DOMAIN}/values?true_at=2026-03-25&as_of={T1}", f"/dossiers/{DOMAIN}/history",
              "/dossiers", "/changes"]


def wait_ready(client, headers):
    for _ in range(200):
        body = client.get(f"/dossiers/{DOMAIN}", headers=headers).json()
        if body["state"] != "building":
            return body
    raise AssertionError("build did not finish")


def test_everything_answers_the_same_after_a_restart():
    builds = Builds()
    with TestClient(build_app(builds)) as client:
        assert client.post("/_test/reset", json=FIXTURE).status_code == 204
        signup = client.post("/auth/signup", json={"email": "eve@example.com", "password": "longpassword",
                                                    "display_name": "Eve"}).json()
        headers = {"Authorization": f"Bearer {signup['token']}"}
        builds.script.append([page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))])
        created = client.post("/dossiers", json={"domain": DOMAIN}, headers={**headers, "Idempotency-Key": "a"})
        wait_ready(client, headers)
        assert client.post("/_test/clock", json={"now": T1}).status_code == 204
        builds.script.append([page(TEAM, "2026-03-20", ("ceo", "Lee Park"), ("executives", "cto", "Ben Okafor"))])
        client.post(f"/dossiers/{DOMAIN}/refresh", headers={**headers, "Idempotency-Key": "b"})
        wait_ready(client, headers)
        before = {path: client.get(path, headers=headers).json() for path in AUTH_PATHS}
        export = client.get("/_test/export").json()
    assert before["/changes"]["changes"] and before[f"/dossiers/{DOMAIN}/history"]["fields"]["ceo"]

    with TestClient(build_app(Builds())) as client:
        after = {path: client.get(path, headers=headers).json() for path in AUTH_PATHS}
        assert after == before
        assert client.get("/_test/export").json() == export
        login = client.post("/auth/login", json={"email": "eve@example.com", "password": "longpassword"})
        assert login.status_code == 200
        replay = client.post("/dossiers", json={"domain": DOMAIN}, headers={**headers, "Idempotency-Key": "a"})
        assert replay.status_code == 200 and replay.json() == created.json()
        assert client.post("/dossiers", json={"domain": "x.test"}, headers={**headers, "Idempotency-Key": "a"}
                           ).status_code == 409
        # the clock reads what it read before the stop: a new build gets that time
        builds_after = Builds()
        client.app.state.researcher = builds_after
        builds_after.script.append([page(TEAM, "2026-03-20", ("ceo", "Kim Lee"))])
        client.post(f"/dossiers/{DOMAIN}/refresh", headers={**headers, "Idempotency-Key": "c"})
        assert wait_ready(client, headers)["researched_at"] == T1
        changes = client.get("/changes", headers=headers).json()["changes"]
        assert [(c["seq"], c["field"]) for c in changes] == [(1, "ceo"), (2, "executives"), (3, "ceo"), (4, "executives")]


def test_build_interrupted_by_the_stop_ends_failed_with_its_units():
    builds = Builds()
    with TestClient(build_app(builds)) as client:
        assert client.post("/_test/reset", json=FIXTURE).status_code == 204
        token = client.post("/auth/login", json={"email": "ada@example.com", "password": "correct horse"}
                            ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        builds.script.append([page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))])
        client.post("/dossiers", json={"domain": DOMAIN}, headers={**headers, "Idempotency-Key": "a"})
        wait_ready(client, headers)
        builds.hold = asyncio.Event()  # the next build spends 5 units, then never finishes
        builds.script.append([page(TEAM, "2026-03-20", ("ceo", "Lee Park"))])
        client.post(f"/dossiers/{DOMAIN}/refresh", headers={**headers, "Idempotency-Key": "b"})
        assert client.get(f"/dossiers/{DOMAIN}", headers=headers).json()["spent_units"] == 10
    with TestClient(build_app(Builds())) as client:
        body = client.get(f"/dossiers/{DOMAIN}", headers=headers).json()
        assert body["state"] == "failed" and body["spent_units"] == 10
        assert body["fields"]["ceo"]["value"] == "Dana Ruiz"
        assert client.get(f"/dossiers/{DOMAIN}?as_of=2030-01-01T00:00:00Z", headers=headers).json()["spent_units"] == 10
        assert client.get(f"/dossiers/{DOMAIN}/history", headers=headers).json()["fields"]["ceo"][-1]["type"] == "initial"
        assert client.get("/changes", headers=headers).json()["changes"] == []


def test_unset_clock_keeps_following_system_time_and_reset_empties_the_store():
    with TestClient(build_app(Builds())) as client:
        assert client.post("/auth/signup", json={"email": "z@example.com", "password": "longpassword",
                                                 "display_name": "Z"}).status_code == 201
    with TestClient(build_app(Builds())) as client:
        assert client.app.state.clock.fixed is None
        assert client.post("/auth/login", json={"email": "z@example.com", "password": "longpassword"}
                           ).status_code == 200
        assert client.post("/_test/reset", json=FIXTURE).status_code == 204
    with TestClient(build_app(Builds())) as client:
        assert client.app.state.clock.fixed.isoformat() == FIXTURE["now"]
        assert client.post("/auth/login", json={"email": "z@example.com", "password": "longpassword"}
                           ).status_code == 401


def test_batch_with_running_builds_ends_done_after_a_restart_with_every_reserved_unit():
    builds = Builds()
    with TestClient(build_app(builds)) as client:
        assert client.post("/_test/reset", json=FIXTURE).status_code == 204
        token = client.post("/auth/login", json={"email": "ada@example.com", "password": "correct horse"}
                            ).json()["token"]
        headers = {"Authorization": f"Bearer {token}"}
        builds.hold = asyncio.Event()  # each build reserves 5 units, then never finishes
        builds.script.extend([[], []])
        body = client.post("/batches", json={"domains": [DOMAIN, "other.test"], "budget_units": 7},
                           headers={**headers, "Idempotency-Key": "a"}).json()
        running = client.get(f"/batches/{body['batch_id']}", headers=headers).json()
        assert running["state"] == "running" and running["spent_units"] <= 7
        spent = running["spent_units"]
    with TestClient(build_app(Builds())) as client:
        after = client.get(f"/batches/{body['batch_id']}", headers=headers).json()
        assert after["state"] == "done" and after["spent_units"] == spent
        assert all(d["state"] == "failed" for d in after["dossiers"])
        total = sum(client.get(f"/dossiers/{d}", headers=headers).json()["spent_units"] for d in (DOMAIN, "other.test"))
        assert total == spent
        assert client.post("/batches", json={"domains": ["new.test"], "budget_units": 7},
                           headers={**headers, "Idempotency-Key": "b"}).json()["batch_id"] == "b_2"
