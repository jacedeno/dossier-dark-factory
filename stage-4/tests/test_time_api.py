"""The reads over time through the HTTP interface (stage-3.md; D-64, D-66 to D-70), with scripted builds."""

from __future__ import annotations

import asyncio

import pytest
from starlette.testclient import TestClient

from app.builds import BuildOutcome
from app.candidates import Candidate
from app.main import build_app
from app.timeline import PageVersion

DOMAIN = "acme-robotics.test"
T0 = "2026-03-01T09:00:00+00:00"
T1 = "2026-04-01T09:00:00+00:00"
T2 = "2026-05-01T09:00:00+00:00"
FIXTURE = {"now": T0, "users": [{"id": "u_ada", "email": "ada@example.com", "password": "correct horse",
                                 "display_name": "Ada"}]}
TEAM = "https://acme-robotics.test/team"
NEWS = "https://news.test/acme"


def page(url, true_from, *facts, kind="own"):
    """A page version: facts are (field, value) or ("executives", title, name)."""
    found = []
    for fact in facts:
        field, *rest = fact
        title, value = (rest[0], rest[1]) if field == "executives" else (None, rest[0])
        found.append(Candidate(field, value, url, f"Acme Robotics {field} {value}.", "nimble", kind, None, "",
                               true_from, None, title))
    return PageVersion(url, true_from, tuple(found))


class Builds:
    """Each build gathers the next scripted list of versions (None: the build fails); ``hold`` pauses builds."""

    def __init__(self) -> None:
        self.script: list[list[PageVersion] | None] = []
        self.hold: asyncio.Event | None = None
        self.calls = 0

    async def research(self, domain, spend, retrieved_at):
        self.calls += 1
        spend.reserve(5)
        if self.hold is not None:
            await self.hold.wait()
        versions = self.script.pop(0)
        if versions is None:
            return BuildOutcome(succeeded=False)
        stamped = [PageVersion(v.url, v.true_from, tuple(Candidate(c.field, c.value, c.url, c.excerpt, c.provider,
                                                                   c.kind, c.published_at, retrieved_at, c.true_from,
                                                                   None, c.title) for c in v.candidates))
                   for v in versions]
        return BuildOutcome(succeeded=True, versions=stamped)


@pytest.fixture
def builds():
    return Builds()


@pytest.fixture
def client(builds):
    with TestClient(build_app(builds)) as c:
        assert c.post("/_test/reset", json=FIXTURE).status_code == 204
        c.headers["Authorization"] = "Bearer " + c.post(
            "/auth/login", json={"email": "ada@example.com", "password": "correct horse"}).json()["token"]
        yield c


def run_build(client, builds, versions, at=None, create=False):
    if at is not None:
        assert client.post("/_test/clock", json={"now": at}).status_code == 204
    builds.script.append(versions)
    key = {"Idempotency-Key": f"k{builds.calls}-{len(builds.script)}-{at}"}
    if create:
        response = client.post("/dossiers", json={"domain": DOMAIN}, headers=key)
    else:
        response = client.post(f"/dossiers/{DOMAIN}/refresh", headers=key)
    assert response.status_code == 202, response.text
    return client.get(f"/dossiers/{DOMAIN}").json()


def test_first_build_initial_then_change_and_correction_in_feed(client, builds):
    first = run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"), ("hq_city", "Porto"))],
                      create=True)
    assert first["fields"]["ceo"]["true_from"] == "2021-04-01" and first["fields"]["ceo"]["learned_at"] == T0
    assert first["fields"]["legal_name"]["learned_at"] is None
    history = client.get(f"/dossiers/{DOMAIN}/history").json()
    assert list(history["fields"]) == ["legal_name", "hq_city", "ceo", "founded_year", "headcount_range",
                                       "funding_total", "executives", "investors"]
    assert history["fields"]["ceo"] == [{"type": "initial", "value": "Dana Ruiz", "true_from": "2021-04-01",
                                         "learned_at": T0, "citations": [
                                             {"url": TEAM, "excerpt": "Acme Robotics ceo Dana Ruiz.",
                                              "provider": "nimble"}]}]
    assert client.get("/changes").json() == {"changes": [], "has_more": False}

    second = run_build(client, builds, [page(TEAM, "2026-03-20", ("ceo", "Lee Park"), ("hq_city", "Lisbon"),
                                             ("executives", "cfo", "Ana Silva"))], at=T1)
    assert second["fields"]["ceo"]["learned_at"] == T1
    third = run_build(client, builds, [page(TEAM, "2026-01-01", ("ceo", "Lee Parks"), ("hq_city", "Lisbon"),
                                            ("executives", "cfo", "Ana Silva"))], at=T2)
    assert third["fields"]["hq_city"]["learned_at"] == T1  # same value: unchanged
    feed = client.get("/changes").json()
    assert feed["has_more"] is False
    assert feed["changes"] == [
        {"seq": 1, "domain": DOMAIN, "field": "hq_city", "type": "change", "from": "Porto", "to": "Lisbon",
         "true_from": "2026-03-20", "learned_at": T1},
        {"seq": 2, "domain": DOMAIN, "field": "ceo", "type": "change", "from": "Dana Ruiz", "to": "Lee Park",
         "true_from": "2026-03-20", "learned_at": T1},
        {"seq": 3, "domain": DOMAIN, "field": "executives", "type": "change", "from": None,
         "to": [{"title": "cfo", "name": "Ana Silva"}], "true_from": "2026-03-20", "learned_at": T1},
        {"seq": 4, "domain": DOMAIN, "field": "ceo", "type": "correction", "from": "Lee Park", "to": "Lee Parks",
         "true_from": "2026-01-01", "learned_at": T2},
    ]
    ceo = client.get(f"/dossiers/{DOMAIN}/history").json()["fields"]["ceo"]
    assert [(e["type"], e["value"], e["learned_at"]) for e in ceo] == [
        ("initial", "Dana Ruiz", T0), ("change", "Lee Park", T1), ("correction", "Lee Parks", T2)]


def test_failed_build_and_same_value_add_nothing(client, builds):
    run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))], create=True)
    run_build(client, builds, None, at=T1)
    run_build(client, builds, [page(NEWS, "2020-01-01", ("ceo", "Dana Ruiz"), kind="news")], at=T2)
    history = client.get(f"/dossiers/{DOMAIN}/history").json()["fields"]
    assert [e["type"] for e in history["ceo"]] == ["initial"]
    assert client.get("/changes").json()["changes"] == []
    read = client.get(f"/dossiers/{DOMAIN}").json()
    assert read["fields"]["ceo"]["true_from"] == "2020-01-01" and read["fields"]["ceo"]["learned_at"] == T0


def test_as_of_picks_the_build_known_then_and_404_before(client, builds):
    run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))], create=True)
    run_build(client, builds, None, at=T1)
    run_build(client, builds, [page(TEAM, "2026-03-20", ("ceo", "Lee Park"))], at=T2)
    get = lambda as_of: client.get(f"/dossiers/{DOMAIN}?as_of={as_of}")  # noqa: E731 -- sent unencoded
    assert get("2026-03-01T08:59:59+00:00").status_code == 404
    before = get("2026-03-01T09:00:00+00:00").json()
    assert before["state"] == "ready" and before["researched_at"] == T0 and before["spent_units"] == 5
    assert before["fields"]["ceo"]["value"] == "Dana Ruiz" and before["fields"]["ceo"]["learned_at"] == T0
    assert before["fields"]["ceo"]["candidates"][0]["learned_at"] == T0
    between = get("2026-04-15T00:00:00Z").json()
    assert between["researched_at"] == T0 and between["spent_units"] == 10  # the failed build's units count
    after = get("2026-05-01T11:00:00+02:00").json()  # the same instant as T2, another offset
    assert after["fields"]["ceo"]["value"] == "Lee Park" and after["spent_units"] == 15
    assert after["fields"]["ceo"]["learned_at"] == T2
    assert get("2026-05-01T10:59:59+02:00").json()["fields"]["ceo"]["value"] == "Dana Ruiz"


@pytest.mark.parametrize("as_of", ["2026-03-01T09:00:00", "2026-03-01", "2026-03-01 09:00:00Z",
                                   "2026-03-01T09:00:00%2B0000", "2026-02-30T09:00:00Z", "", "now"])
def test_as_of_not_a_timestamp_with_offset_is_422(client, builds, as_of):
    run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))], create=True)
    response = client.get(f"/dossiers/{DOMAIN}?as_of={as_of}")
    assert response.status_code == 422 and response.json()["error"]["code"] == "validation_failed"
    assert client.get(f"/dossiers/{DOMAIN}/values?true_at=2025-01-01&as_of={as_of}").status_code == 422


def test_as_of_query_rules(client, builds):
    run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))], create=True)
    ok = client.get(f"/dossiers/{DOMAIN}?as_of=2026-03-01T09%3A00%3A00%2B00%3A00&as_of=bad&other=1")
    assert ok.status_code == 200  # percent-encoded; the first occurrence counts; unknown parameters ignored
    assert client.get(f"/dossiers/{DOMAIN}?as_of=2026-03-01t09:00:00z").status_code == 200
    assert client.get("/dossiers/missing.test?as_of=2026-03-01T09:00:00Z").status_code == 404
    assert client.get("/dossiers/missing.test?as_of=bad").status_code == 422
    assert client.get(f"/dossiers/{DOMAIN}?as_of=x", headers={"Authorization": ""}).status_code == 401


def test_as_of_ties_return_the_last_build_in_build_order(client, builds):
    run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))], create=True)
    run_build(client, builds, [page(TEAM, "2022-01-01", ("ceo", "Lee Park"))])  # clock not moved: same time
    assert client.get(f"/dossiers/{DOMAIN}?as_of={T0}").json()["fields"]["ceo"]["value"] == "Lee Park"
    assert client.get(f"/dossiers/{DOMAIN}?as_of=2026-03-01T10:00:00+01:00").json()["spent_units"] == 10


def test_values_follow_page_versions(client, builds):
    run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))], create=True)
    run_build(client, builds, [page(TEAM, "2026-03-20", ("ceo", "Lee Park"))], at=T1)
    values = lambda q: client.get(f"/dossiers/{DOMAIN}/values?{q}")  # noqa: E731
    body = values(f"true_at=2025-06-01&as_of={T1}").json()
    assert body["domain"] == DOMAIN and body["true_at"] == "2025-06-01" and body["as_of"] == T1
    assert body["fields"]["ceo"] == {"value": "Dana Ruiz", "true_from": "2021-04-01", "citations": [
        {"url": TEAM, "excerpt": "Acme Robotics ceo Dana Ruiz.", "provider": "nimble"}],
        "origins": ["acme-robotics.test"], "corroborated": False, "corroborated_since": None}
    assert body["fields"]["hq_city"] == {"value": None, "true_from": None, "citations": [], "origins": [], "corroborated": False, "corroborated_since": None}
    assert list(body["fields"]) == ["legal_name", "hq_city", "ceo", "founded_year", "headcount_range",
                                    "funding_total", "executives", "investors"]
    assert values("true_at=2026-03-20").json()["fields"]["ceo"]["value"] == "Lee Park"  # as_of: now
    assert values("true_at=2026-03-20").json()["as_of"] == T1
    assert values("true_at=2026-03-20&as_of=2026-03-31T00:00:00Z").json()["fields"]["ceo"]["value"] == "Dana Ruiz"
    assert values("true_at=2021-03-31").json()["fields"]["ceo"]["value"] is None
    assert values("true_at=2026-03-20&as_of=2026-02-01T00:00:00Z").status_code == 404
    assert client.get("/dossiers/missing.test/values?true_at=2026-03-20").status_code == 404


@pytest.mark.parametrize("query", ["", "true_at=", "true_at=2026-3-20", "true_at=2026-02-30", "true_at=20260320",
                                   "true_at=2026-03-20T00:00:00Z", "as_of=2026-03-01T09:00:00Z"])
def test_values_422(client, builds, query):
    run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))], create=True)
    assert client.get(f"/dossiers/{DOMAIN}/values?{query}").status_code == 422


def test_history_404_and_auth(client):
    assert client.get("/dossiers/missing.test/history").status_code == 404
    assert client.get("/dossiers/not a domain/history").status_code == 422
    assert client.get("/changes", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_feed_paging_and_limits(client, builds):
    run_build(client, builds, [page(TEAM, "2020-01-01", ("ceo", "A Aa"))], create=True)
    for index, name in enumerate(["B Bb", "C Cc", "D Dd", "E Ee"]):
        run_build(client, builds, [page(TEAM, f"202{index + 1}-01-01", ("ceo", name))])
    first = client.get("/changes?limit=2").json()
    assert [c["seq"] for c in first["changes"]] == [1, 2] and first["has_more"] is True
    rest = client.get("/changes?since=2&limit=2").json()
    assert [c["seq"] for c in rest["changes"]] == [3, 4] and rest["has_more"] is False
    assert client.get("/changes?since=4").json() == {"changes": [], "has_more": False}
    assert client.get("/changes?since=99999999999999999999").json()["changes"] == []
    assert [c["seq"] for c in client.get("/changes?limit=200&since=0&limit=1").json()["changes"]] == [1, 2, 3, 4]
    for bad in ["limit=0", "limit=201", "limit=a", "limit=-1", "limit=", "since=-1", "since=1.5", "since=+1",
                "limit=%EF%BC%91", "since=%201"]:
        response = client.get(f"/changes?{bad}")
        assert response.status_code == 422, bad
        assert response.json()["error"]["code"] == "validation_failed"


def test_concurrent_refreshes_run_one_build_and_add_each_change_once(client, builds):
    run_build(client, builds, [page(TEAM, "2020-01-01", ("ceo", "A Aa"))], create=True)
    builds.hold = asyncio.Event()
    builds.script.append([page(TEAM, "2021-01-01", ("ceo", "B Bb"))])
    for index in range(5):
        assert client.post(f"/dossiers/{DOMAIN}/refresh", headers={"Idempotency-Key": f"c{index}"}).status_code == 202
    assert client.get(f"/dossiers/{DOMAIN}").json()["state"] == "building"
    assert client.get(f"/dossiers/{DOMAIN}?as_of={T0}").json()["fields"]["ceo"]["value"] == "A Aa"
    client.portal.call(builds.hold.set)
    for _ in range(100):
        if client.get(f"/dossiers/{DOMAIN}").json()["state"] != "building":
            break
    assert builds.calls == 2
    assert [c["to"] for c in client.get("/changes").json()["changes"]] == ["B Bb"]


def test_unknown_after_first_build_then_first_value_is_a_change(client, builds):
    run_build(client, builds, [page(TEAM, "2020-01-01")], create=True)
    assert client.get(f"/dossiers/{DOMAIN}/history").json()["fields"]["ceo"] == []
    run_build(client, builds, [page(TEAM, "2020-01-01", ("ceo", "A Aa"))], at=T1)
    assert [e["type"] for e in client.get(f"/dossiers/{DOMAIN}/history").json()["fields"]["ceo"]] == ["change"]


def test_value_disappearing_is_recorded_with_its_build_time(client, builds):
    run_build(client, builds, [page(TEAM, "2021-04-01", ("ceo", "Dana Ruiz"))], create=True)
    read = run_build(client, builds, [page(TEAM, "2021-04-01")], at=T1)
    assert read["fields"]["ceo"]["learned_at"] is None and read["fields"]["ceo"]["true_from"] is None
    last = client.get(f"/dossiers/{DOMAIN}/history").json()["fields"]["ceo"][-1]
    assert last == {"type": "change", "value": None, "true_from": None, "learned_at": T1, "citations": []}
    [change] = client.get("/changes").json()["changes"]
    assert (change["from"], change["to"], change["true_from"], change["learned_at"]) == ("Dana Ruiz", None, None, T1)
