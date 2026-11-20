"""Page kind and publication time, candidates per page, the selection rule and status (WO-2)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.candidates import Candidate, claim_candidate, decide_field, decide_fields, page_candidates, rank_key
from app.pages import fallback_kind, page_meta, parse_published

DOMAIN = "acme-robotics.test"
AT = "2026-03-01T09:00:00+00:00"


def candidate(value, url="https://acme-robotics.test/about", provider="nimble", kind="own", published_at=None,
              field="ceo", excerpt="x"):
    return Candidate(field, value, url, excerpt, provider, kind, published_at, AT)


# --- publication time ---------------------------------------------------------------------------------


@pytest.mark.parametrize("raw, text", [
    ("2026-02-20T00:00:00Z", "2026-02-20T00:00:00+00:00"),
    ("2026-02-20t00:00:00z", "2026-02-20T00:00:00+00:00"),
    ("2026-02-20T10:30:05+02:00", "2026-02-20T10:30:05+02:00"),
    ("2026-02-20T10:30:05-05:30", "2026-02-20T10:30:05-05:30"),
    ("2026-02-20T10:30:05.250Z", "2026-02-20T10:30:05.25+00:00"),
    ("2026-02-20T10:30:05.000Z", "2026-02-20T10:30:05+00:00"),
    ("2024-02-29T23:59:59+23:59", "2024-02-29T23:59:59+23:59"),
])
def test_published_accepts_rfc3339(raw, text):
    published = parse_published(raw)
    assert published is not None and published.text == text


@pytest.mark.parametrize("raw", [
    "2026-02-20", "2026-02-20 00:00:00Z", "2026-02-20T00:00Z", "2026-02-20T00:00:00", "2026-02-30T00:00:00Z",
    "2025-02-29T00:00:00Z", "2026-13-01T00:00:00Z", "2026-02-20T24:00:00Z", "2026-02-20T00:60:00Z",
    "2026-02-20T00:00:60Z", "2026-02-20T00:00:00+24:00", "2026-02-20T00:00:00+0200", "yesterday", "",
    " 2026-02-20T00:00:00Z", "2026-02-20T00:00:00.Z",
])
def test_published_rejects_everything_else(raw):
    assert parse_published(raw) is None


def test_published_compares_instants_across_offsets():
    utc = parse_published("2026-02-20T10:00:00Z")
    plus_two = parse_published("2026-02-20T12:00:00+02:00")
    assert utc is not None and plus_two is not None
    assert utc.instant == plus_two.instant
    later = parse_published("2026-02-20T10:00:00.5Z")
    assert later is not None and later.instant - utc.instant == Decimal("0.5")


# --- kind ---------------------------------------------------------------------------------------------


def test_header_kind_and_published():
    meta = page_meta("Kind: news\nPublished: 2026-02-20T00:00:00Z\n\nProse.", "https://wire.test/a", DOMAIN)
    assert meta.kind == "news" and meta.published is not None
    assert meta.published.text == "2026-02-20T00:00:00+00:00"


@pytest.mark.parametrize("text", [
    "Effective: 2026-01-01\n\nProse.",          # no Kind line
    "Kind: blog\n\nProse.",                      # not a listed kind
    "Kind: News\n\nProse.",                      # listed kinds are exact
    "Prose first.\nKind: news\n\nMore prose.",   # no header at all
    "Effective: 2026-01-01\n\nKind: news",      # a Kind line in the prose is not a header line
])
def test_kind_falls_back_by_host(text):
    assert page_meta(text, "https://wire.test/a", DOMAIN).kind == "aggregator"
    assert page_meta(text, "https://acme-robotics.test/a", DOMAIN).kind == "own"


def test_first_header_occurrence_counts():
    meta = page_meta("Kind: filing\nKind: news\nPublished: nope\nPublished: 2026-01-01T00:00:00Z\n\nP.",
                     "https://x.test/", DOMAIN)
    assert meta.kind == "filing" and meta.published is None


@pytest.mark.parametrize("url, kind", [
    ("https://acme-robotics.test/about", "own"),
    ("https://WWW.Acme-Robotics.TEST./about", "own"),
    ("http://acme-robotics.test:8443/x", "own"),
    ("https://blog.acme-robotics.test/post", "aggregator"),
    ("https://acme-robotics.test.evil.test/", "aggregator"),
    ("not a url", "aggregator"),
])
def test_fallback_kind(url, kind):
    assert fallback_kind(url, DOMAIN) == kind


# --- candidates per page -----------------------------------------------------------------------------


PAGE = ("Kind: own\nPublished: 2026-01-10T00:00:00Z\n\n"
        "Dana Ruiz has led Acme Robotics as chief executive since 2021. Acme Robotics was founded in 2014.\n"
        "Acme Robotics CEO Dana Ruiz spoke today. Acme Robotics employs about 120 people.")


def test_page_candidates_one_per_field_value_first_sentence():
    found = page_candidates("https://acme-robotics.test/about", PAGE, DOMAIN, "nimble", AT)
    by_field = {c.field: c for c in found}
    assert len(found) == 3
    ceo = by_field["ceo"]
    assert ceo.value == "Dana Ruiz"
    assert ceo.excerpt == "Dana Ruiz has led Acme Robotics as chief executive since 2021."
    assert (ceo.kind, ceo.published_at, ceo.retrieved_at, ceo.provider) == (
        "own", "2026-01-10T00:00:00+00:00", AT, "nimble")
    assert by_field["founded_year"].value == 2014
    assert by_field["headcount_range"].value == "51-200"


def test_page_candidates_ignore_header_lines():
    text = "Kind: news\nFacts: {\"ceo\": \"Acme Robotics CEO Sam Ortiz.\"}\n\nNothing here."
    assert page_candidates("https://wire.test/a", text, DOMAIN, "nimble", AT) == []


def test_page_with_two_values_gives_two_candidates():
    text = "Acme Robotics CEO Dana Ruiz spoke. Acme Robotics CEO Sam Ortiz replied."
    values = sorted(c.value for c in page_candidates("https://wire.test/a", text, DOMAIN, "kernel", AT))
    assert values == ["Dana Ruiz", "Sam Ortiz"]


# --- the selection rule and status --------------------------------------------------------------------


def test_spec_example_own_beats_later_aggregator():
    own = candidate("Dana Ruiz", kind="own", published_at="2026-01-10T00:00:00+00:00")
    agg = candidate("Sam Ortiz", url="https://bizdata.test/acme-robotics", provider="tavily", kind="aggregator",
                    published_at="2026-02-20T00:00:00+00:00")
    field = decide_field([agg, own])
    assert field["value"] == "Dana Ruiz" and field["status"] == "contested"
    assert [c["value"] for c in field["candidates"]] == ["Dana Ruiz", "Sam Ortiz"]
    assert [c["selected"] for c in field["candidates"]] == [True, False]
    assert field["citations"] == [{"url": own.url, "excerpt": own.excerpt, "provider": "nimble"}]


def test_authority_order():
    kinds = ["aggregator", None, "news", "filing", "own"]
    ranked = sorted((candidate(f"V{i}", url=f"https://h{i}.test/", kind=k) for i, k in enumerate(kinds)),
                    key=rank_key)
    assert [c.kind for c in ranked][:2] == ["filing", "own"]  # equal authority: URL decides
    assert [c.kind for c in ranked][2] == "news"
    assert {c.kind for c in ranked[3:]} == {"aggregator", None}


def test_recency_within_authority_and_missing_time_last():
    old = candidate("Old Name", url="https://a.test/", kind="news", published_at="2025-01-01T00:00:00+00:00")
    new = candidate("New Name", url="https://b.test/", kind="news", published_at="2026-01-01T00:00:00+00:00")
    none = candidate("Aaa Name", url="https://0.test/", kind="news")
    assert [c["value"] for c in decide_field([none, old, new])["candidates"]] == ["New Name", "Old Name", "Aaa Name"]


def test_recency_compares_instants_and_lower_authority_never_wins():
    a = candidate("Ann Lee", url="https://b.test/", kind="news", published_at="2026-01-01T12:00:00+02:00")
    b = candidate("Bo Lin", url="https://a.test/", kind="news", published_at="2026-01-01T10:00:00+00:00")
    # equal instants: URL decides
    assert decide_field([a, b])["value"] == "Bo Lin"
    newest_agg = candidate("Cy Dunn", url="https://c.test/", kind="aggregator", published_at="2027-01-01T00:00:00Z")
    assert decide_field([a, newest_agg])["value"] == "Ann Lee"


def test_url_by_code_point_then_provider_then_value():
    upper = candidate("X Y", url="https://acme-robotics.test/Z", kind="own")
    lower = candidate("A B", url="https://acme-robotics.test/a", kind="own")
    assert decide_field([lower, upper])["value"] == "X Y"  # "Z" < "a" by code point
    kernel = candidate("Kim Kay", provider="kernel")
    nimble = candidate("Zed Zane", provider="nimble")
    assert decide_field([kernel, nimble])["value"] == "Zed Zane"
    assert decide_field([candidate("Bea Bo"), candidate("Al Ay")])["value"] == "Al Ay"


def test_integer_values_compare_as_numbers():
    field = decide_field([candidate(10000000, field="funding_total"), candidate(9000000, field="funding_total")])
    assert field["value"] == 9000000


def test_same_value_after_trimming_is_known_with_every_citation():
    a = candidate("Dana Ruiz", url="https://acme-robotics.test/a", excerpt="one")
    b = candidate(" Dana Ruiz ", url="https://acme-robotics.test/b", excerpt="two", kind="news")
    field = decide_field([b, a])
    assert field["status"] == "known" and field["value"] == "Dana Ruiz"
    assert [c["excerpt"] for c in field["citations"]] == ["one", "two"]


def test_citations_follow_rank_and_only_selected_value():
    own = candidate("Dana Ruiz", url="https://acme-robotics.test/b", excerpt="own")
    news = candidate("Dana Ruiz", url="https://wire.test/", kind="news", excerpt="news")
    other = candidate("Sam Ortiz", url="https://acme-robotics.test/a", kind="filing", excerpt="filing",
                      published_at="2020-01-01T00:00:00+00:00")
    field = decide_field([news, own, other])
    assert field["value"] == "Sam Ortiz"  # a publication time beats none at equal authority
    assert [c["excerpt"] for c in field["citations"]] == ["filing"]
    assert [c["excerpt"] for c in field["candidates"]] == ["filing", "own", "news"]


def test_same_candidates_same_value_in_any_order():
    pool = [candidate("A A", url="https://x.test/1", kind="news"), candidate("B B", url="https://x.test/1",
                                                                             kind="news", provider="kernel"),
            candidate("C C", url="https://x.test/0", kind="aggregator", published_at="2026-01-01T00:00:00Z")]
    results = {decide_field(order)["value"] for order in (pool, pool[::-1], pool[1:] + pool[:1])}
    assert results == {"A A"}


def test_unknown_field_and_seven_fields():
    fields = decide_fields([candidate("Dana Ruiz")])
    assert list(fields) == ["legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total",
                            "executives", "investors"]
    assert fields["hq_city"] == {"value": None, "status": "unknown", "true_from": None, "learned_at": None,
                                 "citations": [], "candidates": [], "origins": [], "corroborated": False, "corroborated_since": None}
    assert fields["ceo"]["status"] == "known"


# --- research claims whose page was not read -----------------------------------------------------------


def test_claim_candidate_when_excerpt_supports_claim():
    found = claim_candidate("ceo", "Dana Ruiz", "https://acme-robotics.test/team",
                            "Acme Robotics CEO Dana Ruiz opened the plant.", DOMAIN, AT)
    assert found is not None
    assert (found.provider, found.kind, found.published_at, found.value) == ("nimble", "own", None, "Dana Ruiz")


def test_claim_candidate_rejects_unsupported_claim():
    assert claim_candidate("ceo", "Sam Ortiz", "https://x.test/", "Acme Robotics CEO Dana Ruiz spoke.",
                           DOMAIN, AT) is None
    assert claim_candidate("ceo", None, "https://x.test/", "Acme Robotics CEO Dana Ruiz spoke.", DOMAIN, AT) is None
