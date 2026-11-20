"""origins, corroborated and corroborated_since across builds (stage-4.md "Origins"; D-86, D-87)."""

from __future__ import annotations

from app.builds import BuildOutcome, complete_build
from app.candidates import Candidate
from app.reads import dossier_as_of, values_at
from app.state import BuildRecord, Dossier, State
from app.timeline import PageVersion

DOMAIN = "acme-robotics.test"
T = [f"2026-03-0{d}T09:00:00+00:00" for d in range(1, 10)]


def cand(field: str, value, origin: str, url: str | None = None, title: str | None = None, kind: str = "news",
         true_from: str | None = "2025-01-01") -> Candidate:
    url = url or f"https://{origin}/{field}/{title or ''}/{value}".replace(" ", "-")
    return Candidate(field, value, url, "excerpt", "nimble", kind, None, "x", true_from, None, title, origin)


def build(dossier: Dossier, time: str, candidates: list[Candidate], succeeded: bool = True) -> dict:
    record = BuildRecord(number=len(dossier.builds) + 1, time=time)
    dossier.builds.append(record)
    by_url: dict[str, list[Candidate]] = {}
    for c in candidates:
        by_url.setdefault(c.url, []).append(c)
    versions = [PageVersion(url, "2025-01-01", tuple(found)) for url, found in by_url.items()]
    complete_build(State(), dossier, record, BuildOutcome(succeeded=succeeded, versions=versions))
    return dossier.fields


def new_dossier() -> Dossier:
    return Dossier(id="d_1", domain=DOMAIN, state="building")


def keys(field: dict) -> tuple:
    return field["origins"], field["corroborated"], field["corroborated_since"]


def test_single_field_since_accumulates_over_builds():
    d = new_dossier()
    assert keys(build(d, T[0], [cand("ceo", "Dana Ruiz", "a.test")])["ceo"]) == (["a.test"], False, None)
    # a second origin in a later build: corroborated since that build, though it alone has one origin
    assert keys(build(d, T[1], [cand("ceo", "Dana Ruiz", "b.test")])["ceo"]) == (["b.test"], False, T[1])
    assert keys(build(d, T[2], [cand("ceo", "Dana Ruiz", "a.test")])["ceo"]) == (["a.test"], False, T[1])
    # a failed build gathers nothing and changes nothing
    build(d, T[3], [], succeeded=False)
    assert d.fields["ceo"]["corroborated_since"] == T[1]


def test_two_origins_in_one_build_and_same_origin_many_urls():
    d = new_dossier()
    fields = build(d, T[0], [cand("ceo", "Dana Ruiz", "wire.test", url="https://x.test/1"),
                             cand("ceo", "Dana Ruiz", "wire.test", url="https://y.test/2")])
    assert keys(fields["ceo"]) == (["wire.test"], False, None)
    fields = build(d, T[1], [cand("ceo", "Dana Ruiz", "a.test"), cand("ceo", "Dana Ruiz", "b.test"),
                             cand("ceo", "Lee Park", "c.test", kind="aggregator")])
    assert keys(fields["ceo"]) == (["a.test", "b.test"], True, T[1])


def test_a_new_selected_value_starts_with_no_standing_origins():
    d = new_dossier()
    build(d, T[0], [cand("ceo", "Dana Ruiz", "a.test"), cand("ceo", "Dana Ruiz", "b.test")])
    assert d.fields["ceo"]["corroborated_since"] == T[0]
    # Lee Park was gathered from c.test in the earlier build, but before it became the selected value
    build(d, T[1], [cand("ceo", "Lee Park", "c.test", kind="filing")])
    assert keys(d.fields["ceo"]) == (["c.test"], False, None)
    build(d, T[2], [cand("ceo", "Lee Park", "d.test", kind="filing")])
    assert d.fields["ceo"]["corroborated_since"] == T[2]
    # back to Dana Ruiz: a new selected value again
    build(d, T[3], [cand("ceo", "Dana Ruiz", "a.test", kind="filing")])
    assert d.fields["ceo"]["corroborated_since"] is None


def test_unknown_field_has_no_corroboration():
    d = new_dossier()
    assert keys(build(d, T[0], [])["hq_city"]) == ([], False, None)


def test_executives_follow_their_members():
    d = new_dossier()
    cfo = lambda origin: cand("executives", "Ana Silva", origin, title="cfo")  # noqa: E731
    cto = lambda origin, name="Bo Chen": cand("executives", name, origin, title="cto")  # noqa: E731
    fields = build(d, T[0], [cfo("a.test"), cfo("b.test")])
    assert keys(fields["executives"]) == (["a.test", "b.test"], True, T[0])
    # a new member with one origin: not every member corroborated
    fields = build(d, T[1], [cfo("a.test"), cto("a.test")])
    assert keys(fields["executives"]) == (["a.test"], False, None)
    # the new member reaches two standing origins: the latest member's time
    fields = build(d, T[2], [cfo("a.test"), cto("c.test")])
    assert keys(fields["executives"]) == (["a.test", "c.test"], False, T[2])
    # a member that leaves and returns starts again
    build(d, T[3], [cfo("a.test"), cto("a.test", "Cy Dee"), cto("b.test", "Cy Dee")])
    fields = build(d, T[4], [cfo("a.test"), cto("d.test")])
    assert fields["executives"]["value"][1] == {"title": "cto", "name": "Bo Chen"}
    assert fields["executives"]["corroborated_since"] is None


def test_investors_follow_their_members():
    d = new_dossier()
    filed = cand("investors", "Filed Capital", "registry.test", kind="filing")
    fields = build(d, T[0], [filed])
    # a member by kind with one origin: corroborated false
    assert fields["investors"]["value"] == ["Filed Capital"]
    assert keys(fields["investors"]) == (["registry.test"], False, None)
    fields = build(d, T[1], [filed, cand("investors", "Filed Capital", "wire.test")])
    assert keys(fields["investors"]) == (["registry.test", "wire.test"], True, T[1])
    # unknown investors: no corroboration, even with candidates
    fields = build(d, T[2], [cand("investors", "Lone Fund", "c.test")])
    assert fields["investors"]["status"] == "unknown"
    assert keys(fields["investors"]) == ([], False, None)


def test_as_of_and_values_use_the_builds_up_to_the_chosen_one():
    d = new_dossier()
    build(d, T[0], [cand("ceo", "Dana Ruiz", "a.test")])
    build(d, T[1], [cand("ceo", "Dana Ruiz", "b.test")])
    from app.pages import parse_published

    def at(t: str):
        published = parse_published(t)
        assert published is not None
        return published.instant

    assert dossier_as_of(d, at(T[0]))["fields"]["ceo"]["corroborated_since"] is None
    assert dossier_as_of(d, at(T[1]))["fields"]["ceo"]["corroborated_since"] == T[1]
    values = values_at(d, "2025-06-01", at(T[1]))
    # both versions hold on the date: two origins, and the selected value's corroborated_since
    assert keys(values["ceo"]) == (["a.test", "b.test"], True, T[1])
    assert values_at(d, "2025-06-01", at(T[0]))["ceo"]["corroborated_since"] is None
