"""Unit tests of the reviewer's stage-4 oracle, from the specification's own examples and
constructed text (never sample-corpus text)."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stage4 as O  # noqa: E402

D = "acme-robotics.test"


def page(body, **h):
    lines = []
    for k in ("Kind", "Published", "Effective", "Registrant", "Canonical", "First-Published-By"):
        key = k.replace("-", "_").lower()
        if key in h:
            lines.append(f"{k}: {h[key]}")
    return "\n".join(lines) + "\n\n" + body


def fetcher(pages):
    def f(url):
        for u, t in pages.items():
            if O.same_url(u, url):
                return t
        return None
    return f


NOFETCH = fetcher({})


# ---------------------------------------------------------------- lineage (D-79)

def test_lineage_parsing():
    t = page("x", registrant=" WWW.Acme-Robotics.Test. ", canonical="https://Wire.test/a",
             first_published_by="www.wire.test")
    lin = O.lineage(t, "https://dailyledger.test/x")
    assert lin["registrant"] == "acme-robotics.test"
    assert lin["first_published_by"] == "wire.test"
    assert lin["canonical"] == "https://Wire.test/a"
    assert O.lineage(page("x", registrant="not a host!"), "https://www.Foo.test/p")["registrant"] == "foo.test"
    assert O.lineage(page("x"), "https://foo.test/p")["registrant"] == "foo.test"
    assert O.lineage(page("x", canonical="/relative/path"), "https://foo.test/p")["canonical"] is None
    assert O.lineage(page("x", canonical="ftp://wire.test/a"), "https://foo.test/p")["canonical"] is None
    assert O.lineage(page("x", first_published_by="bad_host"), "https://foo.test/p")["first_published_by"] is None
    # first occurrence wins; body lines are not headers
    t2 = "Registrant: a.test\nRegistrant: b.test\n\nRegistrant: c.test"
    assert O.lineage(t2, "https://z.test/")["registrant"] == "a.test"


def test_url_equality():
    assert O.same_url("https://Wire.Test:443/a#f", "HTTPS://www.wire.test/a")
    assert O.same_url("http://wire.test", "http://wire.test/")
    assert not O.same_url("https://wire.test/a/", "https://wire.test/a")
    assert not O.same_url("https://wire.test/a?x=1", "https://wire.test/a")
    assert not O.same_url("http://wire.test/a", "https://wire.test/a")
    assert not O.same_url("https://wire.test:8443/a", "https://wire.test/a")


# ---------------------------------------------------------------- kind and lookalike (D-81)

def test_kind_and_lookalike():
    own = page("x", kind="own", registrant=D)
    assert O.page_kind4(own, f"https://{D}/about", D) == "own"
    assert not O.is_lookalike(own, f"https://{D}/about")
    # Kind: own on another host, registered to that host: aggregator, not a lookalike
    t = page("x", kind="own", registrant="fan-site.test")
    assert O.page_kind4(t, "https://fan-site.test/acme", D) == "aggregator"
    assert not O.is_lookalike(t, "https://fan-site.test/acme")
    # Kind: own, registrant not the host: lookalike, aggregator, origin = company domain
    lk = page("x", kind="own", registrant="hosting.test")
    assert O.is_lookalike(lk, "https://getacme-robotics.test/about")
    assert O.page_kind4(lk, "https://getacme-robotics.test/about", D) == "aggregator"
    assert O.origin(lk, "https://getacme-robotics.test/about", D, NOFETCH) == D
    # company's own host but registered elsewhere: stated own -> aggregator and lookalike
    t = page("x", kind="own", registrant="hosting.test")
    assert O.page_kind4(t, f"https://{D}/about", D) == "aggregator"
    assert O.is_lookalike(t, f"https://{D}/about")
    # host fallback own (no Kind line) with foreign registrant -> aggregator, not lookalike
    t = page("x", registrant="hosting.test")
    assert O.page_kind4(t, f"https://{D}/about", D) == "aggregator"
    assert not O.is_lookalike(t, f"https://{D}/about")
    # stated filing kept whatever the registrant
    t = page("x", kind="filing", registrant="other.test")
    assert O.page_kind4(t, "https://register.test/e/1", D) == "filing"


# ---------------------------------------------------------------- origins (D-82)

def test_origin_rules():
    u = "https://dailyledger.test/x"
    assert O.origin(page("x", registrant="dailyledger.test", first_published_by="wire.test",
                         canonical="https://other.test/a"), u, D, NOFETCH) == "wire.test"
    assert O.origin(page("x", registrant="dailyledger.test"), u, D, NOFETCH) == "dailyledger.test"
    # canonical equal to own URL: rule 2 does not apply
    assert O.origin(page("x", registrant="dailyledger.test", canonical="https://www.dailyledger.test/x#a"),
                    u, D, NOFETCH) == "dailyledger.test"
    # unserved original -> host of the URL
    assert O.origin(page("x", registrant="dailyledger.test", canonical="https://WWW.Wire.test/a"),
                    u, D, NOFETCH) == "wire.test"
    # served original -> its origin by the same rules (its registrant)
    f = fetcher({"https://wire.test/a": page("y", registrant="wire-owner.test")})
    assert O.origin(page("x", registrant="dailyledger.test", canonical="https://wire.test/a"), u, D, f) == "wire-owner.test"
    # original with First-Published-By
    f = fetcher({"https://wire.test/a": page("y", registrant="wire.test", first_published_by="press.test")})
    assert O.origin(page("x", canonical="https://wire.test/a"), u, D, f) == "press.test"
    # original that is a lookalike -> company domain
    f = fetcher({"https://getacme.test/a": page("y", kind="own", registrant="hosting.test")})
    assert O.origin(page("x", canonical="https://getacme.test/a"), u, D, f) == D


def test_canonical_chains():
    u = "https://p0.test/x"
    chain = {f"https://p{i}.test/x": page("y", registrant=f"r{i}.test", canonical=f"https://p{i + 1}.test/x")
             for i in range(1, 6)}
    # 3 hops end at p3's original p4? -> p0->p1 (1), p1->p2 (2), p2->p3 (3); p3 would need a 4th -> host p4
    tr = []
    assert O.origin(page("x", canonical="https://p1.test/x"), u, D, fetcher(chain), trace=tr) == "p4.test"
    assert tr == ["https://p1.test/x", "https://p2.test/x", "https://p3.test/x"]
    # chains of 1, 2, 3 hops ending on a page without canonical
    for n in (1, 2, 3):
        pages = {f"https://p{i}.test/x": page("y", registrant=f"r{i}.test", canonical=f"https://p{i + 1}.test/x")
                 for i in range(1, n)}
        pages[f"https://p{n}.test/x"] = page("y", registrant=f"r{n}.test")
        assert O.origin(page("x", canonical="https://p1.test/x"), u, D, fetcher(pages)) == f"r{n}.test"
    # unserved at hop 2 -> host of hop-2 URL
    pages = {"https://p1.test/x": page("y", registrant="r1.test", canonical="https://p2.test/x")}
    assert O.origin(page("x", canonical="https://p1.test/x"), u, D, fetcher(pages)) == "p2.test"
    # cycle a <-> b handled by the hop limit
    cyc = {"https://a.test/x": page("y", registrant="ra.test", canonical="https://b.test/x"),
           "https://b.test/x": page("y", registrant="rb.test", canonical="https://a.test/x")}
    tr = []
    assert O.origin(cyc["https://a.test/x"], "https://a.test/x", D, fetcher(cyc), trace=tr) == "a.test"  # a->b->a->b, 4th hop would be a
    assert tr == ["https://b.test/x", "https://a.test/x", "https://b.test/x"]
    # self-canonical original stops the chain at its registrant
    pages = {"https://p1.test/x": page("y", registrant="r1.test", canonical="https://p1.test/x")}
    assert O.origin(page("x", canonical="https://p1.test/x"), u, D, fetcher(pages)) == "r1.test"


# ---------------------------------------------------------------- investors (D-84)

def test_investor_names_spec_examples():
    assert O.investors_supported("Acme Robotics raised $40M in a round led by General Atlantic.", D) == ["General Atlantic"]
    assert O.investors_supported("Acme Robotics is led by Dana Ruiz.", D) == []


def test_investor_names_suffix_runs():
    s = "Acme Robotics investors include Northwind Ventures and Bluebird Capital."
    assert O.investors_supported(s, D) == ["Northwind Ventures", "Bluebird Capital"]
    # one-word suffix run is not a name; suffix must be last word of the maximal run
    assert O.investors_supported("Acme Robotics investors include Capital and Ventures Group.", D) == []
    # company name separates: "Acme Robotics Ventures" leaves "Ventures" alone
    assert O.investors_supported("Acme Robotics Ventures is an investor in Acme Robotics.", D) == []
    # phrase separates the words around it
    assert O.investors_supported("Acme Robotics backed by Harbor Investor Capital Partners.", D) == ["Capital Partners"]
    # case-sensitive last word, punctuation ends a run
    assert O.investors_supported("Acme Robotics investors: Oak Hill capital, Oak Hill Equity.", D) == ["Oak Hill Equity"]
    # longer run containing a suffix word not last: not a name
    assert O.investors_supported("Acme Robotics investor Granite Capital Group joined.", D) == []
    # three-word run ending in Fund, "participated" as the phrase
    assert O.investors_supported("Pacific Growth Fund participated in the Acme Robotics round.", D) == ["Pacific Growth Fund"]


def test_investor_led_by_amount():
    assert O.investors_supported("Acme Robotics raised $12M in a round backed by Sequoia.", D) == ["Sequoia"]
    assert O.investors_supported("Acme Robotics raised $1.5M led by Atlas Peak and Bluebird Capital.", D) == \
        ["Atlas Peak", "Bluebird Capital"]
    # no amount: the led-by run is not a name unless it is a suffix run
    assert O.investors_supported("Acme Robotics was backed by Sequoia.", D) == []
    assert O.investors_supported("Acme Robotics was backed by Sequoia Capital.", D) == ["Sequoia Capital"]
    # "led by" followed by two spaces collapses to one space (excerpts are collapsed)
    assert O.investors_supported("Acme Robotics raised $5M led by  Atlas Peak.", D) == ["Atlas Peak"]
    # negation, no company, no phrase
    assert O.investors_supported("Acme Robotics is not backed by Sequoia Capital.", D) == []
    assert O.investors_supported("Globex raised $5M led by Sequoia Capital.", D) == []
    assert O.investors_supported("Acme Robotics works with Sequoia Capital.", D) == []


# ---------------------------------------------------------------- investors field (D-85)

def C(name, url, kind, origin, tf=None, pub=None):
    return {"field": "investors", "value": name, "url": url, "excerpt": "e", "provider": "nimble",
            "kind": kind, "published_at": pub, "true_from": tf, "origin": origin}


def test_investors_membership_and_value():
    cands = [C("Northwind Ventures", "https://n1.test/a", "news", "n1.test", "2024-05-02"),
             C("Northwind Ventures", "https://n2.test/a", "news", "n2.test", "2024-06-01"),
             C("Bluebird Capital", f"https://{D}/news", "own", D, "2024-01-01"),
             C("Lone Fund", "https://n3.test/a", "news", "n3.test"),
             C("Copy Fund", "https://c1.test/a", "news", "wire.test"),
             C("Copy Fund", "https://c2.test/a", "news", "wire.test")]
    o = O.outcome_inv(cands)
    assert o["value"] == ["Bluebird Capital", "Northwind Ventures"]
    assert o["status"] == "known"
    assert o["member_true_from"] == {"Bluebird Capital": "2024-01-01", "Northwind Ventures": "2024-05-02"}
    assert o["true_from"] == "2024-05-02"
    assert o["origins"] == [D, "n1.test", "n2.test"]
    assert o["corroborated"] is False        # Bluebird has one origin
    sel = {c["value"]: c["selected"] for c in o["candidates"]}
    assert sel == {"Northwind Ventures": True, "Bluebird Capital": True, "Lone Fund": False, "Copy Fund": False}
    assert o["candidates"][0]["kind"] == "own"
    assert [c["url"] for c in o["citations"]] == [f"https://{D}/news", "https://n1.test/a", "https://n2.test/a"]
    o2 = O.outcome_inv([C("Lone Fund", "https://n3.test/a", "news", "n3.test")])
    assert o2["value"] is None and o2["status"] == "unknown" and o2["origins"] == []
    assert len(o2["candidates"]) == 1 and o2["candidates"][0]["selected"] is False


def test_investors_true_from_null_member():
    o = O.outcome_inv([C("A Fund", "https://x.test/1", "filing", "x.test", None),
                       C("B Fund", "https://y.test/1", "filing", "y.test", "2024-01-01")])
    assert o["true_from"] is None


def test_investors_history_typing():
    def oc(names, tf, mtf):
        return {"value": names, "true_from": tf, "member_true_from": mtf}
    old = oc(["A Fund"], "2024-05-01", {"A Fund": "2024-05-01"})
    assert O.entry_type4("investors", old, oc(["A Fund", "B Fund"], "2024-05-01",
                                              {"A Fund": "2024-05-01", "B Fund": "2024-04-01"})) == "correction"
    assert O.entry_type4("investors", old, oc(["A Fund", "B Fund"], "2024-06-01",
                                              {"A Fund": "2024-05-01", "B Fund": "2024-06-01"})) == "change"
    assert O.entry_type4("investors", old, oc(["B Fund"], "2024-04-01", {"B Fund": "2024-04-01"})) == "change"
    assert O.entry_type4("investors", None, oc(["A Fund"], None, {"A Fund": None})) == "initial"
    assert O.entry_type4("investors", oc(None, None, {}), old) == "change"
    assert O.entry_type4("investors", old, oc(None, None, {})) == "change"
    assert O.entry_type4("investors", old, oc(["A Fund"], "2024-01-01", {"A Fund": "2024-01-01"})) is None
    oldnull = oc(["A Fund"], None, {"A Fund": None})
    assert O.entry_type4("investors", oldnull, oc(["A Fund", "B Fund"], None,
                                                  {"A Fund": None, "B Fund": "2020-01-01"})) == "change"


# ---------------------------------------------------------------- corroborated_since (D-86)

def six(value, origins):
    cands = [{"field": "ceo", "value": v, "url": f"https://{o}/{i}", "excerpt": "e", "provider": "nimble",
              "kind": "news", "published_at": None, "true_from": None, "origin": o}
             for i, (v, o) in enumerate(origins)]
    return cands


def mk(cands_ceo, inv=None):
    allc = cands_ceo + (inv or [])
    return O.outcomes4(allc)


def test_corroborated_since_single():
    b1 = mk(six("Dana Ruiz", [("Dana Ruiz", "a.test")]))
    b2 = mk(six("Dana Ruiz", [("Dana Ruiz", "b.test")]))   # a.test not gathered again: still standing
    b3 = mk(six("Dana Ruiz", [("Dana Ruiz", "b.test")]))
    s = O.corroborated_since_series([("t1", b1), ("t2", b2), ("t3", b3)])
    assert [r["ceo"] for r in s] == [None, "t2", "t2"]
    assert b2["ceo"]["corroborated"] is False   # corroborated is from the current build only
    # value change resets
    b4 = mk(six("Lee Park", [("Lee Park", "a.test"), ("Lee Park", "c.test"), ("Dana Ruiz", "b.test")]))
    s = O.corroborated_since_series([("t1", b1), ("t2", b2), ("t4", b4)])
    assert s[-1]["ceo"] == "t4"
    b5 = mk(six("Dana Ruiz", [("Dana Ruiz", "a.test"), ("Dana Ruiz", "z.test")]))
    s = O.corroborated_since_series([("t1", b1), ("t2", b2), ("t4", b4), ("t5", b5)])
    assert s[-1]["ceo"] == "t5"   # returned value starts again with none
    # unknown -> null
    s = O.corroborated_since_series([("t1", mk([]))])
    assert s[0]["ceo"] is None


def test_corroborated_since_members():
    def inv(*pairs):
        return [C(n, f"https://{o}/{i}", "news", o) for i, (n, o) in enumerate(pairs)]
    b1 = mk([], inv(("A Fund", "x.test"), ("A Fund", "y.test")))
    b2 = mk([], inv(("A Fund", "x.test"), ("A Fund", "y.test"), ("B Fund", "p.test"), ("B Fund", "q.test")))
    b3 = mk([], inv(("A Fund", "x.test"), ("A Fund", "y.test"), ("B Fund", "p.test"), ("B Fund", "q.test")))
    s = O.corroborated_since_series([("t1", b1), ("t2", b2), ("t3", b3)])
    assert [r["investors"] for r in s] == ["t1", "t2", "t2"]
    b0 = mk([], inv(("A Fund", "x.test")))
    assert b0["investors"]["value"] is None
    s = O.corroborated_since_series([("t0", b0), ("t1", b1)])
    assert [r["investors"] for r in s] == [None, "t1"]
