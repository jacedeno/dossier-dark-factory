"""The investors field: extraction, membership, value and history typing (stage-4.md "Investors"; D-84, D-85)."""

from __future__ import annotations

import pytest

from app.candidates import Candidate, decide_fields, decide_investors, page_candidates
from app.timeline import CHANGE, CORRECTION, INITIAL, advance, investors_entry_type
from app.state import unknown_fields
from app.support import supported_investors

DOMAIN = "acme-robotics.test"
AT = "2026-03-01T09:00:00+00:00"


# --- extraction (D-84) ------------------------------------------------------------------------------------


@pytest.mark.parametrize("excerpt, names", [
    # the spec's examples
    ("Acme Robotics raised $40M in a round led by General Atlantic.", ["General Atlantic"]),
    ("Acme Robotics is led by Dana Ruiz.", []),
    # suffix runs of two or more words, each listed suffix
    ("Acme Robotics investors include Northwind Ventures, Bluebird Capital and Harbor Lane Partners.",
     ["Northwind Ventures", "Bluebird Capital", "Harbor Lane Partners"]),
    ("Acme Robotics investor Sun Fund and Moon Investments joined.", ["Sun Fund", "Moon Investments"]),
    ("Acme Robotics is backed by Delta Holdings and Kappa Equity.", ["Delta Holdings", "Kappa Equity"]),
    # a single suffix word is no name; suffixes are exact
    ("Acme Robotics investors include Capital and Northwind ventures.", []),
    ("Acme Robotics investors include Northwind Venture.", []),
    # a run is maximal: a longer run that does not end in a suffix is no name
    ("Acme Robotics investors include Northwind Ventures Group.", []),
    # led by / backed by without an amount: only suffix runs
    ("Acme Robotics is backed by Sequoia.", []),
    ("Acme Robotics is backed by Northwind Ventures.", ["Northwind Ventures"]),
    # with an amount: the run directly after, whatever its length and last word
    ("Acme Robotics raised $5M backed by Sequoia.", ["Sequoia"]),
    ("Acme Robotics raised 12 million dollars in a round led by Atlas Peak Growth Group.",
     ["Atlas Peak Growth Group"]),
    ("Acme Robotics raised $2.5M led by Orion and backed by Northwind Ventures.", ["Orion", "Northwind Ventures"]),
    ("Acme Robotics raised $40M in a round Led By General Atlantic.", ["General Atlantic"]),
    # the word after the phrase must be capitalised to start a run
    ("Acme Robotics raised $40M in a round led by two funds.", []),
    # the company's name separates the words around it
    ("Northwind Acme Robotics Ventures invested in Acme Robotics as an investor.", []),
    ("Acme Robotics investors: Northwind Ventures.", ["Northwind Ventures"]),
    # statement phrases separate the words around them
    ("Bluebird Investors Capital backs Acme Robotics.", []),
    # punctuation ends a run
    ("Acme Robotics investors include Northwind, Ventures.", []),
    # participated
    ("Northwind Ventures participated in the Acme Robotics round.", ["Northwind Ventures"]),
    # A.2: the company must be named, a phrase present, no negation, one sentence
    ("Northwind Ventures participated in the round.", []),
    ("Acme Robotics welcomes Northwind Ventures.", []),
    ("Acme Robotics might add Northwind Ventures as an investor.", []),
    ("Acme Robotics investors grew. Northwind Ventures joined.", []),
    # each name once
    ("Acme Robotics investor Northwind Ventures and investor Northwind Ventures.", ["Northwind Ventures"]),
])
def test_investor_names(excerpt, names):
    assert supported_investors(excerpt, DOMAIN) == names


def test_page_gives_one_candidate_per_name_with_the_first_sentence():
    text = ("Kind: news\nRegistrant: wire.test\nEffective: 2025-01-02\n\n"
            "Acme Robotics investors include Northwind Ventures. "
            "Northwind Ventures and Bluebird Capital participated in Acme Robotics funding.")
    found = [c for c in page_candidates("https://wire.test/a", text, DOMAIN, "nimble", AT) if c.field == "investors"]
    assert [(c.value, c.excerpt) for c in found] == [
        ("Northwind Ventures", "Acme Robotics investors include Northwind Ventures."),
        ("Bluebird Capital", "Northwind Ventures and Bluebird Capital participated in Acme Robotics funding.")]
    assert all(c.kind == "news" and c.true_from == "2025-01-02" and c.title is None for c in found)


# --- the field (D-85) --------------------------------------------------------------------------------------


def cand(name: str, url: str, kind: str | None = "news", origin: str | None = None, true_from: str | None = None,
         published_at: str | None = None) -> Candidate:
    return Candidate("investors", name, url, f"Acme Robotics investor {name}.", "nimble", kind, published_at, AT,
                     true_from, None, None, origin)


def test_no_member_is_unknown_with_candidates_listed():
    field = decide_investors([cand("Northwind Ventures", "https://a.test/1", origin="a.test")])
    assert (field["value"], field["status"], field["true_from"], field["citations"]) == (None, "unknown", None, [])
    assert [c["selected"] for c in field["candidates"]] == [False]
    assert decide_fields([])["investors"]["candidates"] == []


def test_membership_by_kind_or_two_origins():
    candidates = [
        cand("Filed Capital", "https://registry.test/f", kind="filing", origin="registry.test"),
        cand("Own Ventures", "https://acme-robotics.test/i", kind="own", origin=DOMAIN),
        cand("Twice Partners", "https://a.test/1", origin="a.test"),
        cand("Twice Partners", "https://b.test/1", origin="b.test"),
        cand("Copied Fund", "https://a.test/2", origin="wire.test"),
        cand("Copied Fund", "https://b.test/2", origin="wire.test"),  # one source, however many URLs
        cand("Lone Holdings", "https://c.test/1", kind="aggregator", origin="c.test"),
    ]
    field = decide_investors(candidates)
    assert field["value"] == ["Filed Capital", "Own Ventures", "Twice Partners"]
    assert field["status"] == "known"
    selected = {c["value"] for c in field["candidates"] if c["selected"]}
    assert selected == {"Filed Capital", "Own Ventures", "Twice Partners"}


def test_origin_defaults_to_the_host_of_the_url():
    field = decide_investors([cand("Twice Partners", "https://www.a.test/1"), cand("Twice Partners", "https://b.test/1")])
    assert field["value"] == ["Twice Partners"]
    assert {c["origin"] for c in field["candidates"]} == {"a.test", "b.test"}


def test_value_sorted_by_code_point_and_citations_by_member_then_rank():
    candidates = [
        cand("bluebird Capital", "https://registry.test/b", kind="filing"),  # lowercase sorts after uppercase
        cand("Zeta Capital", "https://z.test/1", origin="z.test", published_at="2026-01-01T00:00:00Z"),
        cand("Zeta Capital", "https://y.test/1", origin="y.test", published_at="2026-02-01T00:00:00Z"),
        cand("Alpha Ventures", "https://registry.test/a", kind="filing"),
    ]
    field = decide_investors(candidates)
    assert field["value"] == ["Alpha Ventures", "Zeta Capital", "bluebird Capital"]
    assert [c["url"] for c in field["citations"]] == [
        "https://registry.test/a", "https://y.test/1", "https://z.test/1", "https://registry.test/b"]
    # candidates in rank order: filings first (by URL), then news by recency
    assert [c["url"] for c in field["candidates"]] == [
        "https://registry.test/a", "https://registry.test/b", "https://y.test/1", "https://z.test/1"]


def test_true_from_member_earliest_and_field_latest():
    candidates = [
        cand("Alpha Ventures", "https://registry.test/a", kind="filing", true_from="2024-05-02"),
        cand("Alpha Ventures", "https://x.test/a", true_from="2023-01-01"),
        cand("Beta Capital", "https://registry.test/b", kind="filing", true_from="2024-01-01"),
        cand("Beta Capital", "https://y.test/b"),
    ]
    assert decide_investors(candidates)["true_from"] == "2024-01-01"  # latest of 2023-01-01 and 2024-01-01
    candidates.append(cand("Gamma Fund", "https://registry.test/g", kind="filing"))
    assert decide_investors(candidates)["true_from"] is None  # a member with no true_from


# --- history typing (D-85) ---------------------------------------------------------------------------------


def field_of(*members: tuple[str, str | None]) -> dict:
    return decide_investors([cand(name, f"https://registry.test/{i}", kind="filing", true_from=tf)
                             for i, (name, tf) in enumerate(members)])


@pytest.mark.parametrize("old, new, expected", [
    ([("A Capital", "2024-01-01")], [("A Capital", "2024-01-01")], None),
    ([("A Capital", "2024-06-01")], [("A Capital", "2024-06-01"), ("B Capital", "2024-03-01")], CORRECTION),
    ([("A Capital", "2024-06-01")], [("A Capital", "2024-06-01"), ("B Capital", "2024-06-01")], CORRECTION),
    ([("A Capital", "2024-06-01")], [("A Capital", "2024-06-01"), ("B Capital", "2024-07-01")], CHANGE),
    ([("A Capital", "2024-06-01")], [("A Capital", "2024-06-01"), ("B Capital", None)], CHANGE),
    ([("A Capital", None)], [("A Capital", None), ("B Capital", "2024-01-01")], CHANGE),
    ([("A Capital", "2024-06-01")], [("B Capital", "2024-01-01")], CHANGE),  # A removed: never a correction
    ([("A Capital", "2024-06-01"), ("B Capital", "2024-01-01")], [("A Capital", "2024-06-01")], CHANGE),
    ([], [("A Capital", "2024-01-01")], CHANGE),
    ([("A Capital", "2024-01-01")], [], CHANGE),
])
def test_entry_type_by_name(old, new, expected):
    assert investors_entry_type(field_of(*old), field_of(*new)) == expected


def test_advance_adds_initial_then_typed_entries():
    first = {**decide_fields([]), "investors": field_of(("A Capital", "2024-06-01"))}
    fields, kinds = advance(unknown_fields(), True, first, AT)
    assert ("investors", INITIAL) in kinds and fields["investors"]["learned_at"] == AT
    later = {**decide_fields([]), "investors": field_of(("A Capital", "2024-06-01"), ("B Capital", "2024-01-01"))}
    fields, kinds = advance(fields, False, later, "2026-04-01T00:00:00+00:00")
    assert kinds == [("investors", CORRECTION)]
    assert [name for name, _ in advance(unknown_fields(), True, decide_fields([]), AT)[1]] == []
