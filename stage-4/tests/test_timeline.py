"""The time engine: true_from (D-61), learned_at (D-62), history typing (D-64) and page versions (D-66).

Every case is constructed here from the specification's rules; none uses sample-corpus text.
"""

from __future__ import annotations

import pytest

from app.candidates import Candidate, decide_fields, page_candidates
from app.pages import page_meta, parse_date
from app.timeline import (CHANGE, CORRECTION, INITIAL, PageVersion, advance, holding_candidates, value_fields,
                          with_learned_at)

DOMAIN = "acme-robotics.test"
T1, T2, T3 = "2026-03-01T09:00:00+00:00", "2026-04-01T09:00:00+00:00", "2026-05-01T09:00:00+00:00"


def page(header: str, prose: str = "Acme Robotics was founded in 2014.") -> str:
    return f"{header}\n\n{prose}"


# --- true_from (D-61) ----------------------------------------------------------------------------------


@pytest.mark.parametrize("header, expected", [
    ("Kind: own\nEffective: 2025-09-01\nPublished: 2026-01-02T10:00:00+00:00", "2025-09-01"),
    ("Kind: own\nEffective:   2025-09-01  ", "2025-09-01"),  # trimmed
    ("Kind: own\nEffective: 2025-02-30\nPublished: 2026-01-02T10:00:00+00:00", "2026-01-02"),  # no such date
    ("Kind: own\nEffective: 2025-9-01\nPublished: 2026-01-02T10:00:00+00:00", "2026-01-02"),  # not 10 characters
    ("Kind: own\nEffective: 2025-09-01T00:00:00Z\nPublished: 2026-01-02T10:00:00+00:00", "2026-01-02"),
    ("Kind: own\nEffective: ２０２５-09-01\nPublished: 2026-01-02T10:00:00+00:00", "2026-01-02"),  # not ASCII
    ("Kind: own\nEffective: 0000-01-01", None),
    ("Kind: own\nEffective: 2024-02-29", "2024-02-29"),  # leap day
    ("Kind: own\nEffective: 2025-09-01\nEffective: 2020-01-01", "2025-09-01"),  # first occurrence wins
    ("Kind: own\nEffective: bad\nEffective: 2020-01-01\nPublished: 2026-01-02T10:00:00Z", "2026-01-02"),
    ("Kind: own\nPublished: 2026-01-02T23:30:00-05:00", "2026-01-03"),  # the UTC date
    ("Kind: own\nPublished: 2026-01-02T00:30:00+02:00", "2026-01-01"),
    ("Kind: own\nPublished: 2026-01-02T10:00:00.75+00:00", "2026-01-02"),
    ("Kind: own\nPublished: 2026-01-02 10:00:00+00:00", None),  # not D-35's production
    ("Kind: own", None),
])
def test_true_from_from_effective_then_published(header, expected):
    assert page_meta(page(header), "https://acme-robotics.test/", DOMAIN).true_from == expected


def test_effective_in_prose_is_not_read():
    text = page("Kind: own", "Effective: 2025-09-01\nAcme Robotics was founded in 2014.")
    assert page_meta(text, "https://acme-robotics.test/", DOMAIN).true_from is None


def test_candidates_carry_their_page_true_from():
    text = page("Kind: news\nEffective: 2025-09-01")
    [found] = page_candidates("https://news.test/a", text, DOMAIN, "nimble", T1)
    assert found.true_from == "2025-09-01"
    assert found.to_json(True)["true_from"] == "2025-09-01"


@pytest.mark.parametrize("raw, valid", [("2026-03-15", True), ("2026-3-15", False), ("2026-03-15 ", False),
                                        ("2026-13-01", False), ("20260315", False), ("2023-02-29", False)])
def test_parse_date(raw, valid):
    assert (parse_date(raw) is not None) is valid


# --- learned_at (D-62) ----------------------------------------------------------------------------------


def cand(field="ceo", value="Dana Ruiz", url="https://acme-robotics.test/team", provider="nimble",
         true_from="2021-04-01", retrieved_at=T1, kind="own", published_at=None, title=None, learned_at=None):
    return Candidate(field, value, url, f"Acme Robotics chief executive {value}.", provider, kind, published_at,
                     retrieved_at, true_from, learned_at, title)


def test_learned_at_is_the_first_build_with_the_same_field_value_url_and_provider():
    first = with_learned_at([PageVersion("https://acme-robotics.test/team", "2021-04-01", (cand(),))], [], T1)
    earlier = [c for v in first for c in v.candidates]
    assert earlier[0].learned_at == T1
    again = [cand(retrieved_at=T2), cand(provider="kernel", retrieved_at=T2), cand(value="Lee Park", retrieved_at=T2),
             cand(url="https://acme-robotics.test/about", retrieved_at=T2)]
    second = with_learned_at([PageVersion(c.url, c.true_from, (c,)) for c in again], earlier, T2)
    assert [v.candidates[0].learned_at for v in second] == [T1, T2, T2, T2]
    assert second[0].candidates[0].retrieved_at == T2  # retrieved_at stays the gathering build's time


def test_learned_at_of_executives_keys_on_title():
    earlier = [cand(field="executives", title="cfo", value="Ana Silva", learned_at=T1)]
    later = [cand(field="executives", title="cfo", value="Ana Silva", retrieved_at=T2),
             cand(field="executives", title="coo", value="Ana Silva", retrieved_at=T2)]
    result = with_learned_at([PageVersion("u", None, tuple(later))], earlier, T2)
    assert [c.learned_at for c in result[0].candidates] == [T1, T2]


# --- advance: history typing (D-64) -----------------------------------------------------------------------


def fields_of(*candidates):
    return decide_fields(list(candidates))


def test_first_ready_build_gives_initial_entries_to_fields_with_a_value_only():
    previous = decide_fields([])
    fields, entries = advance(previous, True, fields_of(cand()), T1)
    assert entries == [("ceo", INITIAL)]
    assert fields["ceo"]["learned_at"] == T1 and fields["ceo"]["true_from"] == "2021-04-01"
    assert fields["hq_city"]["learned_at"] is None


def test_same_value_adds_nothing_even_when_true_from_and_citations_differ():
    previous, _ = advance(decide_fields([]), True, fields_of(cand()), T1)
    fields, entries = advance(previous, False, fields_of(cand(true_from="2020-01-01", url="https://x.test/a")), T2)
    assert entries == []
    assert fields["ceo"]["learned_at"] == T1  # the build that made it the selected value
    assert fields["ceo"]["true_from"] == "2020-01-01"  # the current selected candidate's


@pytest.mark.parametrize("old_tf, new_tf, expected", [
    ("2021-04-01", "2026-03-20", CHANGE),  # later: a change
    ("2021-04-01", "2021-04-01", CORRECTION),  # same day: on or before
    ("2021-04-01", "2020-01-01", CORRECTION),  # earlier: a correction
    (None, "2020-01-01", CHANGE),  # either true_from null: a change
    ("2021-04-01", None, CHANGE),
    (None, None, CHANGE),
])
def test_change_versus_correction(old_tf, new_tf, expected):
    previous, _ = advance(decide_fields([]), True, fields_of(cand(true_from=old_tf)), T1)
    fields, entries = advance(previous, False, fields_of(cand(value="Lee Park", true_from=new_tf)), T2)
    assert entries == [("ceo", expected)]
    assert fields["ceo"]["learned_at"] == T2


def test_value_appearing_or_disappearing_is_a_change():
    previous, _ = advance(decide_fields([]), True, fields_of(cand(field="hq_city", value="Porto")), T1)
    fields, entries = advance(previous, False, fields_of(cand(true_from="2000-01-01")), T2)
    assert entries == [("hq_city", CHANGE), ("ceo", CHANGE)]  # field order
    assert fields["hq_city"]["learned_at"] is None and fields["ceo"]["learned_at"] == T2


def test_first_value_after_an_unknown_first_build_is_a_change():
    previous, entries = advance(decide_fields([]), True, decide_fields([]), T1)
    assert entries == []
    _, entries = advance(previous, False, fields_of(cand()), T2)
    assert entries == [("ceo", CHANGE)]


def ex(title, name, true_from="2025-09-01", url=None, kind="own"):
    return cand(field="executives", title=title, value=name, true_from=true_from,
                url=url or f"https://acme-robotics.test/{title}/{name.replace(' ', '-')}", kind=kind)


@pytest.mark.parametrize("before, after, expected", [
    # a title gained or lost: change
    ([ex("cfo", "Ana Silva")], [ex("cfo", "Ana Silva"), ex("cto", "Ben Okafor")], CHANGE),
    ([ex("cfo", "Ana Silva"), ex("cto", "Ben Okafor")], [ex("cfo", "Ana Silva")], CHANGE),
    # one title's name differs with an earlier true_from: correction
    ([ex("cfo", "Ana Silva", "2025-09-01")], [ex("cfo", "Ana Sylva", "2025-01-01")], CORRECTION),
    ([ex("cfo", "Ana Silva", "2025-09-01")], [ex("cfo", "Ana Sylva", "2025-09-01")], CORRECTION),
    ([ex("cfo", "Ana Silva", "2025-09-01")], [ex("cfo", "Rui Costa", "2026-01-01")], CHANGE),
    ([ex("cfo", "Ana Silva", None)], [ex("cfo", "Rui Costa", "2020-01-01")], CHANGE),
    # every differing title must count as a correction
    ([ex("cfo", "Ana Silva", "2025-09-01"), ex("coo", "Joe Bloggs", "2025-09-01")],
     [ex("cfo", "Ana Sylva", "2025-01-01"), ex("coo", "Jo Bloggs", "2026-01-01")], CHANGE),
    ([ex("cfo", "Ana Silva", "2025-09-01"), ex("coo", "Joe Bloggs", "2025-09-01")],
     [ex("cfo", "Ana Sylva", "2025-01-01"), ex("coo", "Jo Bloggs", "2025-02-01")], CORRECTION),
    # a correction on one title and a title gained: change
    ([ex("cfo", "Ana Silva", "2025-09-01")], [ex("cfo", "Ana Sylva", "2025-01-01"), ex("coo", "Jo Bloggs")], CHANGE),
    # a title that does not differ does not count, whatever its true_from does
    ([ex("cfo", "Ana Silva", "2025-09-01"), ex("cto", "Ben Okafor", "2020-01-01")],
     [ex("cfo", "Ana Sylva", "2025-01-01"), ex("cto", "Ben Okafor", "2026-06-01")], CORRECTION),
    # same members, different true_from: no entry
    ([ex("cfo", "Ana Silva", "2025-09-01")], [ex("cfo", "Ana Silva", "2024-01-01")], None),
])
def test_executives_typing_by_title(before, after, expected):
    previous, _ = advance(decide_fields([]), True, fields_of(*before), T1)
    _, entries = advance(previous, False, fields_of(*after), T2)
    assert entries == ([] if expected is None else [("executives", expected)])


def test_executives_from_null_is_a_change_and_to_null_is_a_change():
    previous, _ = advance(decide_fields([]), True, fields_of(cand()), T1)
    fields, entries = advance(previous, False, fields_of(cand(), ex("cfo", "Ana Silva")), T2)
    assert entries == [("executives", CHANGE)]
    _, entries = advance(fields, False, fields_of(cand()), T3)
    assert entries == [("executives", CHANGE)]


# --- page versions (D-66) ----------------------------------------------------------------------------------


def version(url, true_from, value):
    return PageVersion(url, true_from, (cand(url=url, value=value, true_from=true_from),) if value else ())


def holding(builds, true_at):
    return sorted(c.value for c in holding_candidates(builds, true_at))


def test_version_holds_from_its_true_from():
    builds = [[version("u", "2021-04-01", "Dana Ruiz")]]
    assert holding(builds, "2021-03-31") == []
    assert holding(builds, "2021-04-01") == ["Dana Ruiz"]
    assert holding(builds, "2030-01-01") == ["Dana Ruiz"]


def test_later_version_with_later_true_from_ends_the_earlier_one():
    builds = [[version("u", "2021-04-01", "Dana Ruiz")], [version("u", "2026-03-20", "Lee Park")]]
    assert holding(builds, "2025-06-01") == ["Dana Ruiz"]
    assert holding(builds, "2026-03-19") == ["Dana Ruiz"]
    assert holding(builds, "2026-03-20") == ["Lee Park"]


def test_later_version_with_earlier_or_equal_true_from_replaces():
    builds = [[version("u", "2021-04-01", "Dana Ruiz")], [version("u", "2020-01-01", "Lee Park")]]
    assert holding(builds, "2021-06-01") == ["Lee Park"]
    builds = [[version("u", "2021-04-01", "Dana Ruiz")], [version("u", "2021-04-01", "Lee Park")]]
    assert holding(builds, "2021-04-01") == ["Lee Park"]


def test_replacement_then_stop_on_the_latest_remaining():
    builds = [[version("u", "2020-01-01", "A Aa")], [version("u", "2022-01-01", "B Bb")],
              [version("u", "2021-01-01", "C Cc")]]
    assert holding(builds, "2020-06-01") == ["A Aa"]
    assert holding(builds, "2021-06-01") == ["C Cc"]  # B replaced; A stops on 2021-01-01
    assert holding(builds, "2023-01-01") == ["C Cc"]


def test_null_true_from_replaces_every_earlier_version_and_holds_on_no_date():
    builds = [[version("u", "2020-01-01", "A Aa")], [version("u", None, "B Bb")]]
    assert holding(builds, "2025-01-01") == []
    builds.append([version("u", "2021-01-01", "C Cc")])
    assert holding(builds, "2020-06-01") == []
    assert holding(builds, "2021-06-01") == ["C Cc"]


def test_empty_version_still_ends_or_replaces():
    builds = [[version("u", "2020-01-01", "A Aa")], [version("u", "2022-01-01", None)]]
    assert holding(builds, "2021-01-01") == ["A Aa"]
    assert holding(builds, "2023-01-01") == []
    builds = [[version("u", "2020-01-01", "A Aa")], [version("u", "2019-01-01", None)]]
    assert holding(builds, "2021-01-01") == []


def test_versions_of_other_urls_are_independent():
    builds = [[version("u", "2020-01-01", "A Aa"), version("v", "2018-01-01", "B Bb")],
              [version("u", "2019-01-01", None)]]
    assert holding(builds, "2021-01-01") == ["B Bb"]


def test_value_fields_choose_by_the_selection_rule():
    own = cand(url="https://acme-robotics.test/team", value="Dana Ruiz", true_from="2021-04-01")
    agg = cand(url="https://agg.test/acme", value="Lee Park", true_from="2022-01-01", kind="aggregator")
    fields = value_fields([agg, own])
    assert fields["ceo"]["value"] == "Dana Ruiz" and fields["ceo"]["true_from"] == "2021-04-01"
    assert [c["url"] for c in fields["ceo"]["citations"]] == ["https://acme-robotics.test/team"]
    assert fields["hq_city"] == {"value": None, "true_from": None, "citations": [], "origins": [], "corroborated": False, "corroborated_since": None}
    assert list(fields) == ["legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total",
                            "executives", "investors"]
