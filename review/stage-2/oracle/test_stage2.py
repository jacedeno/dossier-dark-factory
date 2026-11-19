"""Self-tests of the reviewer's stage-2 oracle, from the specification text and the reviewer's
own constructed pages (never corpus text). Run: py -m pytest review/stage-2/oracle -q"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stage2 import field_outcome, page_candidates, page_kind, parse_rfc3339, rank  # noqa: E402

D = "zephyrine-tools.test"


def c(value, url, kind, pub=None, provider="nimble"):
    return {"value": value, "url": url, "excerpt": "x", "provider": provider, "kind": kind,
            "published_at": pub}


def test_rfc3339():
    ok = ["2026-01-10T00:00:00Z", "2026-01-10t00:00:00z", "2026-01-10T00:00:00.5+02:00",
          "2024-02-29T23:59:59-23:59", "2026-01-10T00:00:00.000Z"]
    bad = ["2026-01-10 00:00:00Z", "2026-01-10T00:00Z", "2026-01-10T00:00:00", "2026-02-30T00:00:00Z",
           "2026-01-10T24:00:00Z", "2026-01-10T00:60:00Z", "2016-12-31T23:59:60Z",
           "2026-01-10T00:00:00+24:00", "2026-1-10T00:00:00Z", "", "yesterday",
           "2026-01-10T00:00:00.Z", "2025-02-29T00:00:00Z"]
    for s in ok:
        assert parse_rfc3339(s) is not None, s
    for s in bad:
        assert parse_rfc3339(s) is None, s
    assert parse_rfc3339("2026-01-10T00:00:00Z").text == "2026-01-10T00:00:00+00:00"
    assert parse_rfc3339("2026-01-10T00:00:00.000Z").text == "2026-01-10T00:00:00+00:00"
    assert parse_rfc3339("2026-01-10T05:00:00.250+05:00").text == "2026-01-10T05:00:00.25+05:00"
    assert parse_rfc3339("2026-01-10T05:00:00+05:00").instant == parse_rfc3339("2026-01-10T00:00:00Z").instant


def test_kind_fallback():
    assert page_kind(["Kind: news"], "https://other.test/a", D) == "news"
    assert page_kind(["Kind: News"], "https://zephyrine-tools.test/a", D) == "own"
    assert page_kind(["Kind: blog"], "https://other.test/a", D) == "aggregator"
    assert page_kind([], "https://WWW.Zephyrine-Tools.test./about", D) == "own"
    assert page_kind([], "https://blog.zephyrine-tools.test/about", D) == "aggregator"
    assert page_kind(["Kind: filing", "Kind: news"], "https://x.test/", D) == "filing"


def test_page_candidates_header_and_first_sentence():
    text = ("Kind: news\nPublished: 2026-02-01T10:00:00+01:00\n\n"
            "Zephyrine Tools has been led by chief executive Mara Quell since 2020. "
            "Zephyrine Tools CEO Mara Quell spoke today.\nZephyrine Tools is headquartered in Tromso.")
    cs = page_candidates(text, "https://wire.test/z", D)
    by = {(x["field"], x["value"]): x for x in cs}
    assert ("ceo", "Mara Quell") in by
    assert by[("ceo", "Mara Quell")]["excerpt"].startswith("Zephyrine Tools has been led")
    assert by[("ceo", "Mara Quell")]["kind"] == "news"
    assert by[("ceo", "Mara Quell")]["published_at"] == "2026-02-01T10:00:00+01:00"
    assert sum(1 for x in cs if x["field"] == "ceo") == 1


def test_rule_authority_recency_url_provider_value():
    # filing ties own; both above news; aggregator last even if newest
    r = rank([c("A", "https://b.test", "aggregator", "2026-05-01T00:00:00Z"),
              c("B", "https://c.test", "news", "2026-04-01T00:00:00Z"),
              c("C", "https://d.test", "filing", "2025-01-01T00:00:00Z"),
              c("D", "https://a.test", "own", None)])
    assert [x["value"] for x in r] == ["C", "D", "B", "A"]
    # same authority, same instant in different offsets -> URL decides
    r = rank([c("X", "https://z.test", "own", "2026-01-01T01:00:00+01:00"),
              c("Y", "https://y.test", "own", "2026-01-01T00:00:00Z")])
    assert [x["value"] for x in r] == ["Y", "X"]
    # code point order: uppercase before lowercase
    r = rank([c("X", "https://a.test/b", "news"), c("Y", "https://a.test/B", "news")])
    assert [x["value"] for x in r] == ["Y", "X"]
    # same URL: provider order, then value
    r = rank([c("Q", "https://a.test/", "news", provider="kernel"),
              c("P", "https://a.test/", "news", provider="nimble"),
              c(" O", "https://a.test/", "news", provider="nimble")])
    assert [x["value"] for x in r] == [" O", "P", "Q"]
    r = rank([c(100, "https://a.test/", "news"), c(9, "https://a.test/", "news")])
    assert [x["value"] for x in r] == [9, 100]
    # imported null kind = aggregator authority
    r = rank([c("I", "https://a.test/", None, "2026-01-01T00:00:00Z"),
              c("J", "https://z.test/", "aggregator", "2026-02-01T00:00:00Z")])
    assert [x["value"] for x in r] == ["J", "I"]


def test_status_and_citations():
    o = field_outcome([])
    assert o == {"value": None, "status": "unknown", "citations": [], "candidates": []}
    o = field_outcome([c("A", "https://b.test", "own"), c("A", "https://a.test", "news")])
    assert o["status"] == "known" and [x["url"] for x in o["citations"]] == ["https://b.test", "https://a.test"]
    o = field_outcome([c("A", "https://b.test", "news"), c("B", "https://a.test", "own"),
                       c("A", "https://c.test", "own")])
    assert o["status"] == "contested" and o["value"] == "B"
    assert [x["selected"] for x in o["candidates"]] == [True, False, False]
    assert [x["url"] for x in o["citations"]] == ["https://a.test"]
