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
        assert document["state"]["schema"] == 4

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


def first_candidate(document):
    return document["state"]["dossiers"][0]["builds"][0]["versions"][0]["candidates"][0]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("track"),
        lambda d: d.update(track="other"),
        lambda d: d.update(format_version=2),
        lambda d: d["state"].update(schema=5),
        lambda d: first_candidate(d).update(kind="blog"),
        lambda d: first_candidate(d).update(value=7),
        lambda d: first_candidate(d).update(published_at="soon"),
        lambda d: first_candidate(d).update(true_from="2026-02-30"),
        lambda d: first_candidate(d).update(title="cfo"),
        lambda d: first_candidate(d).update(url="https://elsewhere.test/"),
        lambda d: d["state"]["dossiers"][0]["builds"][0].update(number=2),
        lambda d: d["state"]["dossiers"][0]["builds"][0].update(outcome=None),
        lambda d: d["state"]["dossiers"][0]["builds"][0].update(time="yesterday"),
        lambda d: d["state"]["dossiers"][0]["history"]["legal_name"][0].update(build=5),
        lambda d: d["state"]["dossiers"][0]["history"]["legal_name"].clear(),
        lambda d: d["state"]["dossiers"][0]["history"].pop("executives"),
        lambda d: d["state"]["dossiers"][0].update(researched_at=None),
        lambda d: d["state"].update(feed_seq=-1),
        lambda d: d["state"].update(changes=[{"seq": 1, "domain": "other.test", "field": "ceo", "type": "change",
                                              "from": None, "to": "A B", "true_from": None,
                                              "learned_at": "2026-03-01T09:00:00+00:00"}]),
        lambda d: d.pop("state"),
        lambda d: d.update(state=[]),
        lambda d: d["state"].update(users="x"),
        lambda d: d["state"]["dossiers"][0].update(state="building"),
        lambda d: d["state"]["dossiers"][0].pop("fields"),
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


STAGE1_DOSSIER = {
    "id": "d_1", "domain": "acme.test", "state": "ready", "researched_at": "2026-03-01T09:00:00+00:00",
    "spent_units": 12,
    "fields": {
        "legal_name": {"value": "Acme Inc.", "status": "known", "citations": [
            {"url": "https://acme.test/b", "excerpt": "Acme Inc. is the legal name.", "provider": "nimble"},
            {"url": "https://acme.test/a", "excerpt": "Acme is registered as Acme Inc.", "provider": "nimble"},
            {"url": "https://acme.test/a", "excerpt": "Second excerpt, same page.", "provider": "nimble"}]},
        **{name: {"value": None, "status": "unknown", "citations": []}
           for name in ("hq_city", "ceo", "founded_year", "headcount_range", "funding_total")},
    },
}


def stage1_document(users, tokens, idempotency=()):
    return {"track": "dossier", "format_version": 1,
            "state": {"users": users, "tokens": tokens, "dossiers": [copy.deepcopy(STAGE1_DOSSIER)],
                      "idempotency": list(idempotency)}}


def test_stage1_import_gains_candidates_from_citations(researcher):
    with make_client(researcher) as client:
        client.post("/_test/reset", json=FIXTURE)
        users = client.get("/_test/export").json()["state"]["users"]
        token = login(client)
        record = {"user_id": users[0]["id"], "method": "POST", "path": "/dossiers", "key": "lost",
                  "body": '{"domain":"acme.test"}',
                  "response": {"dossier_id": "d_1", "domain": "acme.test", "state": "building"}}
        assert client.post("/_test/import", json=stage1_document(users, {}, [record])).status_code == 204
        h = {"Authorization": f"Bearer {token}"}  # issued before the import: still signed in (D-48)
        field = client.get("/dossiers/acme.test", headers=h).json()["fields"]["legal_name"]
        assert field["status"] == "known" and field["value"] == "Acme Inc."
        assert [(c["url"], c["excerpt"], c["kind"], c["published_at"], c["retrieved_at"], c["selected"])
                for c in field["candidates"]] == [
            ("https://acme.test/a", "Acme is registered as Acme Inc.", None, None, "2026-03-01T09:00:00+00:00", True),
            ("https://acme.test/b", "Acme Inc. is the legal name.", None, None, "2026-03-01T09:00:00+00:00", False)]
        assert [c["url"] for c in field["citations"]] == ["https://acme.test/a", "https://acme.test/b"]
        assert client.get("/dossiers/acme.test", headers=h).json()["fields"]["ceo"]["candidates"] == []
        # the research request whose response was lost before export replays its original response
        replay = client.post("/dossiers", json={"domain": "acme.test"}, headers={**h, "Idempotency-Key": "lost"})
        assert replay.status_code == 200 and replay.json()["dossier_id"] == "d_1"
        assert researcher.calls == []


def test_tokens_carry_over_by_id_then_email_and_imported_tokens_win(researcher):
    with make_client(researcher) as client:
        client.post("/_test/reset", json=FIXTURE)
        ada, bob = login(client), login(client, "bob@example.com")
        users = client.get("/_test/export").json()["state"]["users"]
        renamed_bob = {**users[1], "id": "u_other"}
        imported = stage1_document([users[0], renamed_bob], {"imported-token": "u_other", ada: "u_other"})
        assert client.post("/_test/import", json=imported).status_code == 204
        me = lambda t: client.get("/dossiers", headers={"Authorization": f"Bearer {t}"}).status_code  # noqa: E731
        assert me(ada) == 200 and me(bob) == 200 and me("imported-token") == 200
        exported_tokens = client.get("/_test/export").json()["state"]["tokens"]
        assert exported_tokens[ada] == "u_other"  # the imported token's user wins the clash
        assert exported_tokens[bob] == "u_other"  # same email, new id


def test_tokens_of_users_gone_after_import_are_dropped(researcher):
    with make_client(researcher) as client:
        client.post("/_test/reset", json=FIXTURE)
        bob = login(client, "bob@example.com")
        users = client.get("/_test/export").json()["state"]["users"]
        assert client.post("/_test/import", json=stage1_document(users[:1], {})).status_code == 204
        assert client.get("/dossiers", headers={"Authorization": f"Bearer {bob}"}).status_code == 401


def test_contested_field_round_trips_with_candidates(researcher):
    with make_client(researcher) as source, make_client(ScriptedResearcher()) as destination:
        source.post("/_test/reset", json=FIXTURE)
        users = source.get("/_test/export").json()["state"]["users"]
        document = stage1_document(users, {})
        document["state"]["schema"] = 2
        fields = document["state"]["dossiers"][0]["fields"]
        fields["ceo"] = {"value": "x", "status": "contested", "citations": [], "candidates": [
            {"value": "Sam Ortiz", "url": "https://bizdata.test/acme", "excerpt": "Acme CEO: Sam Ortiz.",
             "provider": "nimble", "kind": "aggregator", "published_at": "2026-02-20T00:00:00+00:00",
             "retrieved_at": "2026-03-01T09:00:00+00:00", "selected": True},
            {"value": "Dana Ruiz", "url": "https://acme.test/about", "excerpt": "Acme CEO Dana Ruiz.",
             "provider": "kernel", "kind": "own", "published_at": None,
             "retrieved_at": "2026-03-01T09:00:00+00:00", "selected": False}]}
        for name, field in fields.items():
            if name != "ceo":
                field["candidates"] = []
        fields["legal_name"] = {"value": None, "status": "unknown", "citations": [], "candidates": []}
        assert source.post("/_test/import", json=document).status_code == 204
        exported = source.get("/_test/export").json()
        assert destination.post("/_test/import", json=exported).status_code == 204
        h = {"Authorization": f"Bearer {login(destination)}"}
        ceo = destination.get("/dossiers/acme.test", headers=h).json()["fields"]["ceo"]
        assert ceo["status"] == "contested" and ceo["value"] == "Dana Ruiz"  # re-derived by the rule
        assert [c["selected"] for c in ceo["candidates"]] == [True, False]
        assert ceo["citations"] == [{"url": "https://acme.test/about", "excerpt": "Acme CEO Dana Ruiz.",
                                     "provider": "kernel"}]


def batch_export(researcher):
    with make_client(researcher) as client:
        client.post("/_test/reset", json=FIXTURE)
        h = {"Authorization": f"Bearer {login(client)}"}
        client.post("/batches", json={"domains": ["a.test", "b.test"], "budget_units": 50},
                    headers={**h, "Idempotency-Key": "b"})
        for _ in range(200):
            if client.get("/batches/b_1", headers=h).json()["state"] == "done":
                break
        return client.get("/_test/export").json(), client.get("/batches/b_1", headers=h).json()


def test_batches_round_trip_and_ids_are_never_reused(researcher):
    exported, batch = batch_export(researcher)
    assert exported["state"]["batch_seq"] == 1 and len(exported["state"]["batches"]) == 1
    with make_client(ScriptedResearcher()) as client:
        client.post("/_test/reset", json=FIXTURE)
        h = {"Authorization": f"Bearer {login(client)}"}
        for key in ("x", "y"):  # this service's counter reaches 2
            client.post("/batches", json={"domains": [f"{key}.test"], "budget_units": 5},
                        headers={**h, "Idempotency-Key": key})
        assert client.post("/_test/import", json=exported).status_code == 204
        assert client.get("/batches/b_1", headers=h).json() == batch
        assert client.get("/_test/export").json()["state"]["batches"] == exported["state"]["batches"]
        created = client.post("/batches", json={"domains": ["z.test"], "budget_units": 5},
                              headers={**h, "Idempotency-Key": "z"}).json()
        assert created["batch_id"] == "b_3"


@pytest.mark.parametrize("mutate", [
    lambda s: s["batches"][0].update(id="batch-1"),
    lambda s: s["batches"][0].update(user_id="u_nobody"),
    lambda s: s["batches"][0].update(budget_units=0),
    lambda s: s["batches"][0].update(domains=["missing.test"]),
    lambda s: s["batches"][0].update(builds=[["a.test", 9]]),
    lambda s: s.update(batch_seq=0),
    lambda s: s.pop("batches"),
])
def test_invalid_batches_are_422(researcher, mutate):
    exported, _ = batch_export(researcher)
    mutate(exported["state"])
    with make_client(ScriptedResearcher()) as client:
        client.post("/_test/reset", json=FIXTURE)
        assert client.post("/_test/import", json=exported).status_code == 422
