"""Self-tests of the reviewer's stage-3 oracle, from the specification's own examples and
constructed cases. Run: review/stage-2/py -m pytest review/stage-3/oracle -q"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stage3 import (apply_versions, entry_type, history_after, outcome_exec, outcomes,  # noqa: E402
                    page_candidates3, page_true_from, title_supported, values_at)

D = "acme-robotics.test"


def test_true_from_effective_and_fallbacks():
    assert page_true_from("Kind: own\nEffective: 2026-02-15\nPublished: 2026-03-01T00:00:00Z\n\nx") == "2026-02-15"
    # invalid Effective -> Published date in UTC
    assert page_true_from("Effective: 2026-02-30\nPublished: 2026-03-01T23:30:00-02:00\n\nx") == "2026-03-02"
    assert page_true_from("Effective: 2026-2-15\nPublished: 2026-03-01T00:30:00+01:00\n\nx") == "2026-02-28"
    assert page_true_from("Effective:  2026-02-15 \n\nx") == "2026-02-15"       # trimmed
    assert page_true_from("Effective: 2026-02-15T00:00:00Z\n\nx") is None        # not a date
    assert page_true_from("Effective: ２０２６-02-15\n\nx") is None              # non-ASCII digits
    assert page_true_from("Kind: own\n\nEffective: 2026-02-15") is None          # not in header block
    # first occurrence wins
    assert page_true_from("Effective: 2025-01-01\nEffective: 2026-01-01\n\nx") == "2025-01-01"
    assert page_true_from("Effective: bad\nEffective: 2026-01-01\n\nx") is None
    assert page_true_from("Kind: news\n\nx") is None
    assert page_true_from("Effective: 2024-02-29\n\nx") == "2024-02-29"
    assert page_true_from("Effective: 2023-02-29\n\nx") is None


def test_executives_support():
    assert title_supported("Ana Silva is the chief financial officer of Acme Robotics.", "cfo", D) == "Ana Silva"
    assert title_supported("Acme Robotics CTO: Ben Okafor.", "cto", D) == "Ben Okafor"
    assert title_supported("acme robotics cto Ben Okafor joined.", "cto", D) == "Ben Okafor"
    assert title_supported("Acme Robotics CTO: Ben Okafor.", "cfo", D) is None
    # two people in one sentence: no single value for either title
    assert title_supported("Acme Robotics CFO Ana Silva and CTO Ben Okafor met.", "cfo", D) is None
    # one person, two titles: both supported
    s = "Ana Silva is the CFO and COO of Acme Robotics."
    assert title_supported(s, "cfo", D) == "Ana Silva" and title_supported(s, "coo", D) == "Ana Silva"
    assert title_supported("Acme Robotics former CFO Ana Silva left.", "cfo", D) is None
    assert title_supported("Ana Silva is the CFO of Brightco.", "cfo", D) is None
    assert title_supported("Acme Robotics CFOs Ana Silva.", "cfo", D) is None    # not a whole word


def test_page_candidates_and_exec_outcome():
    t1 = ("Kind: own\nEffective: 2025-09-01\n\nAna Silva is the chief financial officer of Acme Robotics.\n"
          "Acme Robotics CEO: Dana Ruiz.")
    t2 = "Kind: aggregator\nPublished: 2026-01-01T00:00:00Z\n\nAcme Robotics CTO: Ben Okafor."
    c = page_candidates3(t1, "https://acme-robotics.test/team", D, "nimble") + \
        page_candidates3(t2, "https://bizdata.test/acme-robotics", D, "tavily")
    o = outcomes(c)
    ex = o["executives"]
    assert ex["value"] == [{"title": "cfo", "name": "Ana Silva"}, {"title": "cto", "name": "Ben Okafor"}]
    assert ex["status"] == "known" and ex["true_from"] == "2026-01-01"
    assert [x["url"] for x in ex["citations"]] == ["https://acme-robotics.test/team", "https://bizdata.test/acme-robotics"]
    assert o["ceo"]["value"] == "Dana Ruiz" and o["ceo"]["true_from"] == "2025-09-01"
    # null member true_from -> field null
    t3 = "Kind: own\n\nAcme Robotics COO: Lia Moss."
    c3 = c + page_candidates3(t3, "https://acme-robotics.test/ops", D, "nimble")
    ex3 = outcomes(c3)["executives"]
    assert [m["title"] for m in ex3["value"]] == ["cfo", "coo", "cto"] and ex3["true_from"] is None
    # contested within a title
    t4 = "Kind: news\nPublished: 2026-02-01T00:00:00Z\n\nAcme Robotics CTO: Rae Lund."
    ex4 = outcomes(c + page_candidates3(t4, "https://wire.test/a", D, "nimble"))["executives"]
    assert ex4["status"] == "contested"
    assert ex4["value"][1] == {"title": "cto", "name": "Rae Lund"}   # news beats aggregator
    assert [(x["title"], x["selected"]) for x in ex4["candidates"]] == [("cfo", True), ("cto", True), ("cto", False)]
    assert outcome_exec([])["value"] is None


def _o(v, tf, mtf=None):
    return {"value": v, "true_from": tf, "member_true_from": mtf or {}, "citations": []}


def test_entry_types_six_fields():
    assert entry_type("ceo", None, _o("A", "2020-01-01")) == "initial"
    assert entry_type("ceo", None, _o(None, None)) is None
    assert entry_type("ceo", _o("A", "2020-01-01"), _o("A", "2021-01-01")) is None
    assert entry_type("ceo", _o("A", "2020-01-01"), _o("B", "2021-01-01")) == "change"
    assert entry_type("ceo", _o("A", "2020-01-01"), _o("B", "2020-01-01")) == "correction"
    assert entry_type("ceo", _o("A", "2020-01-01"), _o("B", "2019-01-01")) == "correction"
    assert entry_type("ceo", _o("A", None), _o("B", "2019-01-01")) == "change"
    assert entry_type("ceo", _o("A", "2020-01-01"), _o("B", None)) == "change"
    assert entry_type("ceo", _o(None, None), _o("B", "2019-01-01")) == "change"
    assert entry_type("ceo", _o("A", "2020-01-01"), _o(None, None)) == "change"
    assert entry_type("founded_year", _o(2001, "2020-01-01"), _o(2002, "2020-01-01")) == "correction"


def test_entry_types_executives():
    a = [{"title": "cfo", "name": "Ana Silva"}, {"title": "cto", "name": "Ben Okafor"}]
    b = [{"title": "cfo", "name": "Ana Lind"}, {"title": "cto", "name": "Ben Okafor"}]
    old = _o(a, "2025-01-01", {"cfo": "2025-01-01", "cto": "2024-01-01"})
    assert entry_type("executives", old, _o(b, "2025-01-01", {"cfo": "2024-06-01", "cto": "2025-01-01"})) == "correction"
    assert entry_type("executives", old, _o(b, "2026-01-01", {"cfo": "2026-01-01", "cto": "2024-01-01"})) == "change"
    # same members, different true_from -> no entry
    assert entry_type("executives", old, _o(a, "2026-01-01", {"cfo": "2026-01-01", "cto": "2026-01-01"})) is None
    # a title appears: not a correction even if the other one is
    c = b + [{"title": "coo", "name": "Lia Moss"}]
    c = sorted(c, key=lambda m: ["cfo", "coo", "cto"].index(m["title"]))
    assert entry_type("executives", old, _o(c, "2025-01-01", {"cfo": "2024-01-01", "coo": "2020-01-01", "cto": "2024-01-01"})) == "change"
    # null member true_from on a differing title -> change
    assert entry_type("executives", old, _o(b, None, {"cfo": None, "cto": "2024-01-01"})) == "change"
    # null true_from on a non-differing title does not matter
    old2 = _o(a, None, {"cfo": "2025-01-01", "cto": None})
    assert entry_type("executives", old2, _o(b, None, {"cfo": "2024-01-01", "cto": None})) == "correction"
    assert entry_type("executives", old, _o(None, None)) == "change"


def test_history_after_initial_then_change():
    o1 = {f: _o(None, None) for f in ("legal_name", "hq_city", "ceo", "founded_year", "headcount_range",
                                       "funding_total", "executives")}
    o1["ceo"] = _o("Dana Ruiz", "2021-04-01")
    o2 = dict(o1, ceo=_o("Lee Park", "2026-03-20"), hq_city=_o("Porto", None))
    o3 = dict(o2)
    h, feed = history_after([("t1", o1), ("t2", o2), ("t3", o3)])
    assert [e["type"] for e in h["ceo"]] == ["initial", "change"]
    assert [e["type"] for e in h["hq_city"]] == ["change"]
    assert [(x["field"], x["from"], x["to"]) for x in feed] == [("hq_city", None, "Porto"), ("ceo", "Dana Ruiz", "Lee Park")]


def test_versions_rule():
    U = "https://x.test/p"
    ca, cb, cc = [{"k": "a"}], [{"k": "b"}], [{"k": "c"}]
    # forward: A from 2020, then B from 2024: A holds 2020..2024, B from 2024
    vs = apply_versions([(1, U, "2020-01-01", ca), (2, U, "2024-01-01", cb)])
    assert [v.holds("2022-01-01") for v in vs] == [True, False]
    assert [v.holds("2024-01-01") for v in vs] == [False, True]
    assert [v.holds("2019-12-31") for v in vs] == [False, False]
    # backward: B from 2019 replaces A (2020 >= 2019)
    vs = apply_versions([(1, U, "2020-01-01", ca), (2, U, "2019-01-01", cb)])
    assert [v.holds("2022-01-01") for v in vs] == [False, True]
    # equal true_from replaces
    vs = apply_versions([(1, U, "2020-01-01", ca), (2, U, "2020-01-01", cb)])
    assert [v.holds("2022-01-01") for v in vs] == [False, True]
    # three: A 2020, B 2024, C 2022 -> B replaced, A ends at 2022
    vs = apply_versions([(1, U, "2020-01-01", ca), (2, U, "2024-01-01", cb), (3, U, "2022-01-01", cc)])
    assert [v.holds("2021-01-01") for v in vs] == [True, False, False]
    assert [v.holds("2025-01-01") for v in vs] == [False, False, True]
    # null replaces everything and holds on no date
    vs = apply_versions([(1, U, "2020-01-01", ca), (2, U, None, cb)])
    assert not any(v.holds("2022-01-01") for v in vs)
    # after null, a dated version holds from its date
    vs = apply_versions([(1, U, None, ca), (2, U, "2021-01-01", cb)])
    assert [v.holds("2022-01-01") for v in vs] == [False, True]
    # empty version still ends earlier ones
    vs = apply_versions([(1, U, "2020-01-01", ca), (2, U, "2023-01-01", [])])
    assert [v.holds("2024-01-01") for v in vs] == [False, True] and vs[0].holds("2022-12-31")
    # other URLs untouched
    vs = apply_versions([(1, U, "2020-01-01", ca), (2, U + "2", "2010-01-01", cb)])
    assert all(v.holds("2022-01-01") for v in vs)


def test_values_at():
    U = "https://acme-robotics.test/about"
    p1 = page_candidates3("Kind: own\nEffective: 2021-04-01\n\nAcme Robotics CEO: Dana Ruiz.", U, D, "nimble")
    p2 = page_candidates3("Kind: own\nEffective: 2026-03-20\n\nAcme Robotics CEO: Lee Park.", U, D, "nimble")
    g = [(1, U, "2021-04-01", p1), (2, U, "2026-03-20", p2)]
    assert values_at(g, "2025-06-01")["ceo"]["value"] == "Dana Ruiz"
    assert values_at(g, "2026-04-01")["ceo"]["value"] == "Lee Park"
    v = values_at(g, "2020-01-01")["ceo"]
    assert v == {"value": None, "true_from": None, "citations": []}
    assert values_at(g[:1], "2026-04-01")["ceo"]["true_from"] == "2021-04-01"
