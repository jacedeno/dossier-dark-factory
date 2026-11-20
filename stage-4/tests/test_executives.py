"""Executives (stage-3.md "Executives", D-63): support per title, candidates with title, the field's value,
status, citations, candidates order and true_from. Constructed cases only."""

from __future__ import annotations

import pytest

from app.candidates import Candidate, decide_executives, decide_fields, page_candidates
from app.support import supported_executives, supported_values

DOMAIN = "acme-robotics.test"
AT = "2026-03-01T09:00:00+00:00"


@pytest.mark.parametrize("excerpt, expected", [
    ("Ana Silva is the chief financial officer of Acme Robotics.", {"cfo": "Ana Silva"}),
    ("Acme Robotics CTO: Ben Okafor.", {"cto": "Ben Okafor"}),
    ("Acme Robotics named Joe Van Dyke its chief operating officer.", {"coo": "Joe Van Dyke"}),
    ("acme-robotics.test cfo Ana Silva.", {"cfo": "Ana Silva"}),  # phrases match without regard to case
    ("Ana Silva, Acme Robotics CFO and COO, spoke.", {"cfo": "Ana Silva", "coo": "Ana Silva"}),
    ("Acme Robotics CFO Ana Silva and CTO Ben Okafor spoke.", {}),  # two names: neither title supported
    ("Ana Silva is the former CFO of Acme Robotics.", {}),  # negating phrase
    ("Ana Silva is the CFO of Bolt Motors.", {}),  # does not name the company
    ("Ana Silva is the CFOs pick at Acme Robotics.", {}),  # CFO only as a whole word
    ("Acme Robotics CFO Ana Maria Silva Costa.", {}),  # four capitalised words: not a name
    ("Ana Silva leads finance at Acme Robotics. She is CFO.", {}),  # two sentences
    ("Acme Robotics chief financial officer is Ana.", {}),  # one word is not a name
])
def test_supported_executives(excerpt, expected):
    assert supported_executives(excerpt, DOMAIN) == expected


def test_title_phrases_are_not_ceo_phrases():
    assert supported_values("Ana Silva is the chief financial officer of Acme Robotics.", DOMAIN) == {}
    assert supported_executives("Dana Ruiz is the CEO of Acme Robotics.", DOMAIN) == {}


def test_page_gives_one_candidate_per_title_and_name_with_the_first_sentence():
    text = ("Kind: own\nEffective: 2025-09-01\n\nAna Silva is the CFO of Acme Robotics. "
            "Acme Robotics CFO: Ana Silva. Acme Robotics COO: Ana Silva. Dana Ruiz is the CEO of Acme Robotics.")
    found = page_candidates("https://acme-robotics.test/team", text, DOMAIN, "nimble", AT)
    executives = [c for c in found if c.field == "executives"]
    assert [(c.title, c.value, c.excerpt) for c in executives] == [
        ("cfo", "Ana Silva", "Ana Silva is the CFO of Acme Robotics."),
        ("coo", "Ana Silva", "Acme Robotics COO: Ana Silva.")]
    assert all(c.true_from == "2025-09-01" and c.kind == "own" for c in executives)
    assert executives[0].to_json(True) == {
        "title": "cfo", "value": "Ana Silva", "url": "https://acme-robotics.test/team",
        "excerpt": "Ana Silva is the CFO of Acme Robotics.", "provider": "nimble", "kind": "own",
        "published_at": None, "retrieved_at": AT, "true_from": "2025-09-01", "learned_at": None,
        "origin": "acme-robotics.test", "selected": True}
    assert [c.field for c in found if c.field != "executives"] == ["ceo"]


def ex(title, name, url, kind="own", true_from="2025-09-01", provider="nimble"):
    return Candidate("executives", name, url, f"Acme Robotics {title.upper()} {name}.", provider, kind, None, AT,
                     true_from, None, title)


def test_field_value_status_citations_and_candidate_order():
    pool = [
        ex("cto", "Ben Okafor", "https://bizdata.test/acme-robotics", kind="aggregator", provider="tavily"),
        ex("cfo", "Ana Silva", "https://acme-robotics.test/team"),
        ex("cfo", "Ana Silva", "https://news.test/a", kind="news"),
    ]
    field = decide_executives(pool)
    assert field["value"] == [{"title": "cfo", "name": "Ana Silva"}, {"title": "cto", "name": "Ben Okafor"}]
    assert field["status"] == "known"
    assert [c["url"] for c in field["citations"]] == [
        "https://acme-robotics.test/team", "https://news.test/a", "https://bizdata.test/acme-robotics"]
    assert [(c["title"], c["url"], c["selected"]) for c in field["candidates"]] == [
        ("cfo", "https://acme-robotics.test/team", True), ("cfo", "https://news.test/a", False),
        ("cto", "https://bizdata.test/acme-robotics", True)]
    assert field["true_from"] == "2025-09-01"


def test_contested_when_some_title_has_two_names_and_citations_follow_the_selected_name():
    pool = [ex("cfo", "Ana Silva", "https://acme-robotics.test/team"),
            ex("cfo", "Rui Costa", "https://agg.test/acme", kind="aggregator"),
            ex("coo", "Joe Bloggs", "https://acme-robotics.test/team")]
    field = decide_executives(pool)
    assert field["status"] == "contested"
    assert field["value"] == [{"title": "cfo", "name": "Ana Silva"}, {"title": "coo", "name": "Joe Bloggs"}]
    assert [c["excerpt"] for c in field["citations"]] == ["Acme Robotics CFO Ana Silva.", "Acme Robotics COO Joe Bloggs."]


def test_true_from_is_the_latest_member_or_null_when_any_is_null():
    a = ex("cfo", "Ana Silva", "https://acme-robotics.test/a", true_from="2025-09-01")
    b = ex("cto", "Ben Okafor", "https://acme-robotics.test/b", true_from="2026-01-15")
    assert decide_executives([a, b])["true_from"] == "2026-01-15"
    c = ex("coo", "Joe Bloggs", "https://acme-robotics.test/c", true_from=None)
    assert decide_executives([a, b, c])["true_from"] is None


def test_member_true_from_is_its_selected_candidate():
    own = ex("cfo", "Ana Silva", "https://acme-robotics.test/a", true_from="2025-09-01")
    agg = ex("cfo", "Ana Silva", "https://agg.test/a", kind="aggregator", true_from=None)
    assert decide_executives([agg, own])["true_from"] == "2025-09-01"


def test_no_title_with_a_person_is_unknown():
    assert decide_executives([])["value"] is None
    assert decide_fields([])["executives"]["status"] == "unknown"
