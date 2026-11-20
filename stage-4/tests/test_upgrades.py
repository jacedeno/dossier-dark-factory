"""Upgrades (stage-3.md "Upgrades", D-72): stage-1 and stage-2 exports become one ready build at
researched_at with initial history; a stage-3 export round-trips builds, history and feed."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from starlette.testclient import TestClient

from app.main import build_app
from tests.test_time_api import DOMAIN, FIXTURE, T0, T1, T2, TEAM, Builds, page
from tests.test_transfer import STAGE1_DOSSIER

RESEARCHED = STAGE1_DOSSIER["researched_at"]


def login(client):
    return {"Authorization": "Bearer " + client.post(
        "/auth/login", json={"email": "ada@example.com", "password": "correct horse"}).json()["token"]}


def stage2_dossier():
    unknown = {"value": None, "status": "unknown", "citations": [], "candidates": []}
    candidate = {"value": "Porto", "url": "https://acme.test/about", "excerpt": "Acme is headquartered in Porto.",
                 "provider": "nimble", "kind": "own", "published_at": "2026-02-01T00:00:00+00:00",
                 "retrieved_at": RESEARCHED, "selected": True}
    fields = {name: dict(unknown) for name in ("legal_name", "ceo", "founded_year", "headcount_range",
                                               "funding_total")}
    fields["hq_city"] = {"value": "Porto", "status": "known", "citations": [], "candidates": [candidate]}
    return {"id": "d_2", "domain": "acme.test", "state": "ready", "researched_at": RESEARCHED, "spent_units": 40,
            "fields": fields}


def document(client, dossiers, schema=None):
    users = client.get("/_test/export").json()["state"]["users"]
    state = {"users": users, "tokens": {}, "dossiers": dossiers, "idempotency": []}
    if schema is not None:
        state["schema"] = schema
    return {"track": "dossier", "format_version": 1, "state": state}


def test_stage1_upgrade_is_one_ready_build_with_initial_history():
    builds = Builds()
    with TestClient(build_app(builds)) as client:
        client.post("/_test/reset", json=FIXTURE)
        h = login(client)
        assert client.post("/_test/import", json=document(client, [copy.deepcopy(STAGE1_DOSSIER)])).status_code == 204
        read = client.get("/dossiers/acme.test", headers=h).json()
        legal = read["fields"]["legal_name"]
        assert legal["learned_at"] == RESEARCHED and legal["true_from"] is None
        assert all(c["learned_at"] == RESEARCHED and c["true_from"] is None for c in legal["candidates"])
        assert read["fields"]["executives"]["status"] == "unknown"
        history = client.get("/dossiers/acme.test/history", headers=h).json()["fields"]
        assert history["legal_name"] == [{"type": "initial", "value": "Acme Inc.", "true_from": None,
                                          "learned_at": RESEARCHED, "citations": legal["citations"]}]
        assert history["executives"] == [] and history["ceo"] == []
        assert client.get("/changes", headers=h).json()["changes"] == []
        assert client.get("/dossiers/acme.test?as_of=2026-03-01T08:59:59Z", headers=h).status_code == 404
        as_of = client.get(f"/dossiers/acme.test?as_of={RESEARCHED}", headers=h).json()
        assert as_of["fields"] == read["fields"] and as_of["spent_units"] == 12
        # imported versions have no true_from, so they hold on no date
        values = client.get("/dossiers/acme.test/values?true_at=2026-03-01", headers=h).json()
        assert values["fields"]["legal_name"] == {"value": None, "true_from": None, "citations": [],
                                                    "origins": [], "corroborated": False, "corroborated_since": None}


def test_stage2_upgrade_then_first_build_compares_with_the_imported_values():
    builds = Builds()
    with TestClient(build_app(builds)) as client:
        client.post("/_test/reset", json={**FIXTURE, "now": T1})
        h = login(client)
        assert client.post("/_test/import", json=document(client, [stage2_dossier()], schema=2)).status_code == 204
        read = client.get("/dossiers/acme.test", headers=h).json()
        assert read["fields"]["hq_city"]["candidates"][0]["learned_at"] == RESEARCHED
        assert read["fields"]["hq_city"]["true_from"] is None  # the export does not record Effective lines
        builds.script.append([page("https://acme.test/about", "2025-01-01", ("hq_city", "Lisbon"),
                                   ("executives", "cfo", "Ana Silva"))])
        client.post("/dossiers/acme.test/refresh", headers={**h, "Idempotency-Key": "r"})
        for _ in range(100):
            if client.get("/dossiers/acme.test", headers=h).json()["state"] != "building":
                break
        changes = client.get("/changes", headers=h).json()["changes"]
        assert [(c["field"], c["type"], c["from"]) for c in changes] == [("hq_city", "change", "Porto"),
                                                                         ("executives", "change", None)]
        assert client.get(f"/dossiers/acme.test?as_of={RESEARCHED}", headers=h).json()["spent_units"] == 40


def test_dossier_never_researched_answers_404_to_as_of():
    with TestClient(build_app(Builds())) as client:
        client.post("/_test/reset", json=FIXTURE)
        h = login(client)
        never = {**copy.deepcopy(STAGE1_DOSSIER), "researched_at": None, "state": "failed", "spent_units": 3}
        never["fields"]["legal_name"] = {"value": None, "status": "unknown", "citations": []}
        assert client.post("/_test/import", json=document(client, [never])).status_code == 204
        assert client.get("/dossiers/acme.test?as_of=2030-01-01T00:00:00Z", headers=h).status_code == 404
        assert client.get("/dossiers/acme.test/values?true_at=2026-01-01", headers=h).status_code == 404
        assert client.get("/dossiers/acme.test", headers=h).json()["spent_units"] == 3


def test_stage3_round_trip_answers_as_the_exporting_service():
    builds = Builds()
    paths = [f"/dossiers/{DOMAIN}", f"/dossiers/{DOMAIN}?as_of={T0}", f"/dossiers/{DOMAIN}?as_of={T2}",
             f"/dossiers/{DOMAIN}/values?true_at=2025-06-01&as_of={T1}", f"/dossiers/{DOMAIN}/values?true_at=2026-04-01",
             f"/dossiers/{DOMAIN}/history", "/changes", "/dossiers"]
    with TestClient(build_app(builds)) as source, TestClient(build_app(Builds())) as destination:
        source.post("/_test/reset", json=FIXTURE)
        h = login(source)
        for at, versions in [(None, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))]), (T1, None),
                             (T2, [page(TEAM, "2026-03-20", ("ceo", "Lee Park"), ("executives", "coo", "Jo Bloggs"))])]:
            if at:
                source.post("/_test/clock", json={"now": at})
            builds.script.append(versions)
            if at is None:
                source.post("/dossiers", json={"domain": DOMAIN}, headers={**h, "Idempotency-Key": "c"})
            else:
                source.post(f"/dossiers/{DOMAIN}/refresh", headers={**h, "Idempotency-Key": at})
        before = {p: source.get(p, headers=h).json() for p in paths}
        exported = source.get("/_test/export").json()
        destination.post("/_test/reset", json={"now": T2, "users": []})
        assert destination.post("/_test/import", json=exported).status_code == 204
        assert {p: destination.get(p, headers=h).json() for p in paths} == before
        assert destination.get("/_test/export").json() == exported


# --- a real export of the frozen stage-3 service (stage-4.md "Upgrades"; D-95) --------------------------------

STAGE3 = json.loads((Path(__file__).parent / "fixtures" / "stage3_export.json").read_text())
NEW_FIELD_KEYS = ("origins", "corroborated", "corroborated_since")


def without_stage4_keys(body):
    """A stage-4 read with what stage 4 adds taken out: the new field keys, candidates' origins, investors."""
    if isinstance(body, dict):
        return {k: without_stage4_keys(v) for k, v in body.items()
                if k not in (*NEW_FIELD_KEYS, "origin", "investors")}
    if isinstance(body, list):
        return [without_stage4_keys(v) for v in body]
    return body


def test_stage3_export_answers_as_the_stage3_service_with_the_new_keys():
    builds = Builds()
    with TestClient(build_app(builds)) as client:
        client.post("/_test/reset", json={**FIXTURE, "now": "2026-05-02T09:00:00+00:00"})
        assert client.post("/_test/import", json=STAGE3["export"]).status_code == 204
        h = login(client)
        for path, before in STAGE3["reads"].items():
            after = client.get(path, headers=h).json()
            assert without_stage4_keys(after) == before, path
        read = client.get(f"/dossiers/{DOMAIN}", headers=h).json()
        assert read["fields"]["investors"]["status"] == "unknown" and read["fields"]["investors"]["candidates"] == []
        assert read["fields"]["ceo"]["candidates"][0]["origin"] == "acme-robotics.test"  # the host of its URL
        assert read["fields"]["ceo"]["corroborated_since"] is None  # Lee Park became selected in the last build
        as_of = client.get(f"/dossiers/{DOMAIN}?as_of={T1}", headers=h).json()["fields"]["ceo"]
        # Dana Ruiz: the team page in the first build and the registry page in the second
        assert as_of["value"] == "Dana Ruiz" and as_of["corroborated_since"] == T1
        assert as_of["origins"] == ["registry.test"] and as_of["corroborated"] is False
        values = client.get(f"/dossiers/{DOMAIN}/values?true_at=2025-06-01&as_of={T1}", headers=h).json()
        assert values["fields"]["ceo"]["corroborated_since"] == T1
        assert values["fields"]["investors"] == {"value": None, "true_from": None, "citations": [], "origins": [],
                                                 "corroborated": False, "corroborated_since": None}
        history = client.get(f"/dossiers/{DOMAIN}/history", headers=h).json()["fields"]
        assert history["investors"] == []
        # the first ready build with an investors value adds a change
        builds.script.append([page("https://registry.test/acme", "2024-01-01", ("investors", "Northwind Ventures"),
                                   kind="filing")])
        client.post(f"/dossiers/{DOMAIN}/refresh", headers={**h, "Idempotency-Key": "inv"})
        for _ in range(200):
            if client.get(f"/dossiers/{DOMAIN}", headers=h).json()["state"] != "building":
                break
        history = client.get(f"/dossiers/{DOMAIN}/history", headers=h).json()["fields"]
        assert [e["type"] for e in history["investors"]] == ["change"]
        changes = client.get("/changes", headers=h).json()["changes"]
        assert changes[-1]["field"] == "investors" and changes[-1]["to"] == ["Northwind Ventures"]
        # a stage-4 round trip changes nothing
        exported = client.get("/_test/export").json()
        assert exported["state"]["schema"] == 4
        assert client.post("/_test/import", json=exported).status_code == 204
        assert client.get("/_test/export").json() == exported


def test_stage3_export_with_investors_is_invalid():
    broken = copy.deepcopy(STAGE3["export"])
    broken["state"]["dossiers"][0]["history"]["investors"] = []
    with TestClient(build_app(Builds())) as client:
        client.post("/_test/reset", json=FIXTURE)
        assert client.post("/_test/import", json=broken).status_code == 422
