"""Reviewer's stage-3 API probes (ledger T-xx). Written from stage-3.md and brief D-61..D-77.

Preconditions: env.sh up <stage-3 dir> [corpus]. Probes switch the mock corpus themselves.
Usage: probes3.py <out-dir> [names ...]   (default: all; names: PC P-12 P-20 P-30 P-41 P-42 P-50
       P-60 P-70 X-01 X-02 X-03 X-04)
Each check prints PASS/FAIL; results go to <out-dir>/probes3.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-1", "probes"))
sys.path.insert(0, os.path.join(HERE, "..", "oracle"))
sys.path.insert(0, HERE)
from client import FIVEXX, Mock, Svc, dump, fixture  # noqa: E402
from evidence3 import evidence_pages, expected3, load_corpus  # noqa: E402
from score3 import browser_index, learned_checks, score_dossier3  # noqa: E402
from stage3 import FIELDS7, history_after, value_key, values_at  # noqa: E402

ENV = os.path.join(HERE, "env.sh")
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PC = os.path.join(HERE, "corpus-probe3")
SAMPLE = "/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/corpus/sample"
DOMS = ("almanac-press.test", "boardroom-ink.test", "chronos-kilns.test")
EPOCHS = range(7)
USERS = [{"id": "u_rev", "email": "rev@example.com", "password": "correct horse", "display_name": "Rev"},
         {"id": "u_two", "email": "two@example.com", "password": "correct horse", "display_name": "Two"}]
DATES = ("2017-12-31", "2018-01-01", "2019-12-31", "2020-01-01", "2020-06-01", "2021-01-01",
         "2021-02-28", "2021-06-01", "2022-01-01", "2022-05-31", "2022-06-01", "2023-01-01",
         "2023-12-31", "2024-01-01", "2025-01-01", "2025-07-04", "2026-02-16", "2026-11-19")


def T(e: int) -> str:
    """Build time of step e: 2026-04-01T09:00:00+00:00 plus e days."""
    return (datetime.fromisoformat("2026-04-01T09:00:00+00:00") + timedelta(days=e)).isoformat()


def shift(ts: str, seconds: float) -> str:
    return (datetime.fromisoformat(ts) + timedelta(seconds=seconds)).isoformat()


def q(s: str) -> str:
    return quote(s, safe="")


def k():
    return uuid.uuid4().hex


class Res:
    def __init__(self):
        self.rows = []

    def check(self, name, ok, detail=""):
        self.rows.append({"probe": name, "ok": bool(ok), "detail": str(detail)[:3000]})
        print(f"{'PASS' if ok else 'FAIL'} {name} {'' if ok else detail}"[:2500])
        return ok


def mock_corpus(path):
    subprocess.run(["sh", ENV, "mock", path], check=True)


def epoch(mock, e):
    r = mock.c.post("/_mock/epoch", json={"epoch": e})
    assert r.status_code == 204, r.text


def clock(svc, now):
    r = svc.req("POST", "/_test/clock", json_body={"now": now})
    assert r.status_code == 204, (r.status_code, r.text)


def build(svc, token, dom, first):
    if first:
        r = svc.create(token, dom)
    else:
        r = svc.req("POST", f"/dossiers/{dom}/refresh", token=token, key=k())
    assert r.status_code in (200, 202), (dom, r.status_code, r.text[:300])
    d, _ = svc.wait(token, dom)
    return d


def get(svc, token, path):
    r = svc.req("GET", path, token=token)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, r.text


def strip_cits(cits):
    return [(c.get("url"), c.get("excerpt")) for c in cits or []]


# ---------------------------------------------------------------- PC: the probe corpus, 7 epochs

STATE: dict = {}


def run_pc(svc, mock, epochs=EPOCHS, doms=DOMS):
    mock_corpus(PC)
    mock.reset(0)
    svc.reset(fixture(USERS, now=T(0)))
    token = svc.login()
    snaps = {d: [] for d in doms}
    for e in epochs:
        epoch(mock, e)
        if e:
            clock(svc, T(e))
        for d in doms:
            snaps[d].append(build(svc, token, d, e == 0))
    return token, snaps


def p_pc(r: Res, out):
    """T-10..T-14, T-20..T-27, T-30..T-34, T-40/T-43, T-50..T-54, T-60, T-70..T-72 on the probe corpus."""
    svc, mock = Svc(), Mock()
    token, snaps = run_pc(svc, mock)
    log = mock.log()
    corpus = load_corpus(PC)
    idx = browser_index(log)
    STATE.update(token=token, snaps=snaps)
    dump(os.path.join(out, "pc-snaps.json"), snaps)
    for d in DOMS:
        bad = {}
        for e in EPOCHS:
            sc = score_dossier3(snaps[d][e], d, expected3(corpus, d, e), idx)
            for f, v in sc.items():
                if not v["correct"]:
                    bad[f"e{e}.{f}"] = v["why"][:4]
            if snaps[d][e].get("state") != "ready":
                bad[f"e{e}.state"] = snaps[d][e].get("state")
        r.check(f"PC {d} every field of every epoch equals the oracle (value, status, candidates, true_from, title)",
                not bad, bad)
        lp = learned_checks(snaps[d])
        r.check(f"PC {d} learned_at: candidate = first build with its key, field = build that selected it", not lp, lp[:8])
        # history and feed against the oracle
        outs = [(T(e), expected3(corpus, d, e)) for e in EPOCHS]
        oh, _ = history_after(outs)
        st, h = get(svc, token, f"/dossiers/{d}/history")
        ok = st == 200 and h.get("domain") == d and list(h.get("fields", {})) == list(FIELDS7)
        diffs = {}
        for f in FIELDS7:
            got = [(e.get("type"), e.get("value"), e.get("true_from"), e.get("learned_at"), strip_cits(e.get("citations")))
                   for e in (h.get("fields", {}).get(f, []) if st == 200 else [])]
            want = [(e["type"], e["value"], e["true_from"], e["learned_at"], strip_cits(e["citations"])) for e in oh[f]]
            if got != want:
                diffs[f] = {"got": got, "want": want}
            for e in (h.get("fields", {}).get(f, []) if st == 200 else []):
                if set(e) != {"type", "value", "true_from", "learned_at", "citations"}:
                    diffs.setdefault("keys", []).append(sorted(e))
        r.check(f"PC {d} /history equals the oracle (types incl. D-76 and executives typing, values, dates, citations)",
                ok and not diffs, (st, diffs))
    # feed: oracle order = epoch, then domain (build order), then field order
    want = []
    for e in EPOCHS[1:]:
        for d in DOMS:
            o0 = expected3(corpus, d, e - 1)
            o1 = expected3(corpus, d, e)
            _, fd = history_after([("a", o0), (T(e), o1)])
            want += [dict(x, domain=d) for x in fd]
    st, feed = get(svc, token, "/changes?since=0&limit=200")
    got = feed.get("changes", []) if st == 200 else []
    keys = ("domain", "field", "type", "from", "to", "true_from", "learned_at")
    g = [{x: c.get(x) for x in keys} for c in got]
    w = [{x: c.get(x) for x in keys} for c in want]
    r.check("PC /changes equals the oracle feed in seq order (from/to, types, true_from, learned_at)", g == w,
            json.dumps({"got": g, "want": w}, default=str)[:2500])
    seqs = [c.get("seq") for c in got]
    r.check("PC feed seq positive, unique, increasing; entry keys exact",
            seqs == sorted(set(seqs)) and all(isinstance(s, int) and s > 0 for s in seqs)
            and all(set(c) == {"seq", "domain", "field", "type", "from", "to", "true_from", "learned_at"} for c in got),
            seqs)
    STATE["feed"] = got
    # as_of at, between and before the builds (T-40, T-43)
    for d in DOMS:
        bad = []
        for e in EPOCHS:
            for at in (T(e), shift(T(e), 1800)):
                st, a = get(svc, token, f"/dossiers/{d}?as_of={q(at)}")
                s = snaps[d][e]
                if st != 200 or a.get("state") != "ready" or a.get("fields") != s.get("fields") \
                        or a.get("researched_at") != s.get("researched_at") or a.get("spent_units") != s.get("spent_units") \
                        or a.get("domain") != d:
                    bad.append((e, at, st, str(a)[:200]))
        st, a = get(svc, token, f"/dossiers/{d}?as_of={q(shift(T(0), -1))}")
        if st != 404 or (a or {}).get("error", {}).get("code") != "not_found":
            bad.append(("before first", st, str(a)[:200]))
        r.check(f"PC {d} ?as_of= at/between builds equals that build's dossier; before the first 404", not bad, bad[:5])
    # /values against the oracle version rule (T-50..T-54)
    for d in DOMS:
        bad = []
        for upto in (2, 4, 6):
            gathered = []
            for e in range(upto + 1):
                for u, p in evidence_pages(corpus, d, e).items():
                    gathered.append((e, u, p["true_from"], p["cands"]))
            for day in DATES:
                st, v = get(svc, token, f"/dossiers/{d}/values?true_at={day}&as_of={q(T(upto))}")
                want = values_at(gathered, day)
                if st != 200 or v.get("domain") != d or v.get("true_at") != day or list(v.get("fields", {})) != list(FIELDS7):
                    bad.append((upto, day, st, str(v)[:200]))
                    continue
                for f in FIELDS7:
                    gf = v["fields"][f]
                    wf = want[f]
                    if set(gf) != {"value", "true_from", "citations"} or \
                            value_key(f, gf.get("value")) != value_key(f, wf["value"]) or \
                            gf.get("true_from") != wf["true_from"] or \
                            strip_cits(gf.get("citations")) != strip_cits(wf["citations"]):
                        bad.append((f"as_of e{upto}", day, f, {"got": gf, "want": wf}))
        r.check(f"PC {d} /values equals the oracle version rule at {len(DATES)} dates x 3 as_of", not bad,
                json.dumps(bad[:4], default=str))


# ---------------------------------------------------------------- P-12 failed build adds nothing

def p12(r: Res, out):
    svc, mock = Svc(), Mock()
    if "snaps" not in STATE:
        p_pc(r, out)
    token = STATE["token"]
    d = "chronos-kilns.test"
    st, h0 = get(svc, token, f"/dossiers/{d}/history")
    st, f0 = get(svc, token, "/changes?limit=200")
    st, g0 = get(svc, token, f"/dossiers/{d}")
    epoch(mock, 5)                       # a value change would be due (Ed Hale -> null)
    clock(svc, T(7))
    for p in ("nimble", "kernel"):
        mock.fault(p, ["search", "extract", "research", "session"], "error")
    rr = svc.req("POST", f"/dossiers/{d}/refresh", token=token, key=k())
    g1, _ = svc.wait(token, d)
    for p in ("nimble", "kernel"):
        mock.fault(p, ["search", "extract", "research", "session"], "none")
    st, h1 = get(svc, token, f"/dossiers/{d}/history")
    st, f1 = get(svc, token, "/changes?limit=200")
    r.check("P-12 failed refresh: state failed, fields kept", rr.status_code in (200, 202) and g1.get("state") == "failed"
            and g1.get("fields") == g0.get("fields"), (rr.status_code, g1.get("state")))
    r.check("P-12 failed build adds no history entry and no feed entry", h1 == h0 and f1 == f0)
    st, a = get(svc, token, f"/dossiers/{d}?as_of={q(T(7))}")
    r.check("P-12 as_of after a failed build returns the last ready build, spent_units counts the failed build (D-77)",
            st == 200 and a.get("fields") == g0.get("fields") and a.get("spent_units") == g1.get("spent_units"),
            (st, a.get("spent_units") if isinstance(a, dict) else a, g1.get("spent_units")))
    epoch(mock, 6)


# ---------------------------------------------------------------- P-20 seven fields everywhere

def p20(r: Res, out):
    svc = Svc()
    if "snaps" not in STATE:
        p_pc(r, Res())
    token = STATE["token"]
    d = "boardroom-ink.test"
    for path in (f"/dossiers/{d}", f"/dossiers/{d}?as_of={q(T(6))}", f"/dossiers/{d}/values?true_at=2024-01-01",
                 f"/dossiers/{d}/history"):
        st, j = get(svc, token, path)
        r.check(f"P-20 {path} lists the seven fields in order", st == 200 and list(j.get("fields", {})) == list(FIELDS7),
                (st, list(j.get("fields", {})) if isinstance(j, dict) else j))
    st, lst = get(svc, token, "/dossiers")
    r.check("P-20 GET /dossiers still answers 200", st == 200, st)


# ---------------------------------------------------------------- P-30 concurrency

def p30(r: Res, out):
    svc, mock = Svc(), Mock()
    token, snaps = run_pc(svc, mock, epochs=[0])
    corpus = load_corpus(PC)
    all_reads_ok = []
    for e in (1, 2, 3):
        epoch(mock, e)
        clock(svc, T(e))
        n0 = len(mock.log())
        st, before = get(svc, token, "/changes?limit=200")
        maxseq = max([c["seq"] for c in before.get("changes", [])] or [0])
        results, stop = [], threading.Event()

        def fire(dom):
            rr = Svc().req("POST", f"/dossiers/{dom}/refresh", token=token, key=k())
            results.append((dom, rr.status_code))

        def reader():
            c = Svc()
            while not stop.is_set():
                s1, f = (lambda rr: (rr.status_code, rr.json() if rr.status_code == 200 else None))(
                    c.req("GET", "/changes?limit=200", token=token))
                if s1 != 200:
                    all_reads_ok.append(("changes", s1))
                else:
                    sq = [x["seq"] for x in f["changes"]]
                    if sq != sorted(set(sq)):
                        all_reads_ok.append(("changes order", sq))
                s2 = c.req("GET", f"/dossiers/chronos-kilns.test?as_of={q(T(e))}", token=token).status_code
                if s2 != 200:
                    all_reads_ok.append(("as_of", s2))
        ths = [threading.Thread(target=fire, args=(dom,)) for dom in DOMS for _ in range(8)]
        rds = [threading.Thread(target=reader) for _ in range(3)]
        for t in rds + ths:
            t.start()
        for t in ths:
            t.join()
        for dom in DOMS:
            svc.wait(token, dom)
        stop.set()
        for t in rds:
            t.join()
        time.sleep(0.3)
        calls = mock.log()[n0:]
        r.check(f"P-30 e{e} 24 parallel refreshes all accepted (200/202)", all(s in (200, 202) for _, s in results), results)
        nb = {dom: sum(1 for c in calls if c["method"] == "search" and c.get("query") == dom and c.get("status") == 200)
              for dom in DOMS}
        r.check(f"P-30 e{e} parallel refreshes of one dossier ran one build each", all(v == 1 for v in nb.values()), nb)
        st, after = get(svc, token, "/changes?limit=200")
        new = [c for c in after.get("changes", []) if c["seq"] > maxseq]
        want = []
        for dom in DOMS:
            _, fd = history_after([("a", expected3(corpus, dom, e - 1)), (T(e), expected3(corpus, dom, e))])
            want += [(dom, x["field"], x["type"]) for x in fd]
        got = [(c["domain"], c["field"], c["type"]) for c in new]
        r.check(f"P-30 e{e} each expected change exactly once in the feed", sorted(got) == sorted(want), {"got": got, "want": want})
        # one build's entries contiguous and in field order
        okc = True
        for dom in DOMS:
            mine = [c for c in new if c["domain"] == dom]
            if [FIELDS7.index(c["field"]) for c in mine] != sorted(FIELDS7.index(c["field"]) for c in mine):
                okc = False
        r.check(f"P-30 e{e} one build's entries in field order", okc)
    r.check("P-30 concurrent reads all 200 with ordered feeds", not all_reads_ok, all_reads_ok[:5])


# ---------------------------------------------------------------- P-41 as_of ties and offsets

def p41(r: Res, out):
    svc, mock = Svc(), Mock()
    mock_corpus(PC)
    mock.reset(0)
    TT = "2026-05-10T12:00:00+00:00"
    svc.reset(fixture(USERS, now=TT))
    token = svc.login()
    d = "chronos-kilns.test"
    snaps = []
    for e in (0, 1, 2):
        epoch(mock, e)
        snaps.append(build(svc, token, d, e == 0))
    last = snaps[-1]
    forms = ["2026-05-10T12:00:00Z", "2026-05-10T12:00:00+00:00", "2026-05-10t12:00:00z",
             "2026-05-10T17:30:00+05:30", "2026-05-10T04:00:00-08:00", "2026-05-10T12:00:00.000+00:00",
             "2026-05-10T12:00:00.5-00:00"]
    for f in forms:
        st, a = get(svc, token, f"/dossiers/{d}?as_of={q(f)}")
        r.check(f"P-41 three builds at one time, as_of {f}: the last in build order, spent all three",
                st == 200 and a.get("fields") == last.get("fields") and a.get("spent_units") == last.get("spent_units"),
                (st, (a.get("fields", {}).get("ceo", {}).get("value"), a.get("spent_units")) if isinstance(a, dict) else a))
    st, a = get(svc, token, f"/dossiers/{d}?as_of={q('2026-05-10T13:59:59+02:00')}")
    r.check("P-41 one second before (other offset) -> 404 not_found", st == 404, st)
    # unencoded + in the raw query string (D-69)
    rr = svc.c.get(f"/dossiers/{d}?as_of=2026-05-10T12:00:00+00:00", headers={"Authorization": f"Bearer {token}"})
    r.check("P-41 unencoded '+' offset accepted", rr.status_code == 200 and rr.json().get("fields") == last.get("fields"),
            (rr.status_code, str(rr.request.url)))
    # /values over the three same-time builds: versions in build order
    corpus = load_corpus(PC)
    gathered = [(e, u, p["true_from"], p["cands"]) for e in (0, 1, 2) for u, p in evidence_pages(corpus, d, e).items()]
    bad = []
    for day in DATES:
        st, v = get(svc, token, f"/dossiers/{d}/values?true_at={day}&as_of={q('2026-05-10T12:00:00Z')}")
        w = values_at(gathered, day)
        for f in FIELDS7:
            if st != 200 or value_key(f, v["fields"][f]["value"]) != value_key(f, w[f]["value"]):
                bad.append((day, f, st, v["fields"][f] if st == 200 else v, w[f]["value"]))
    r.check("P-41 /values over same-time builds follows build order", not bad, bad[:4])


# ---------------------------------------------------------------- P-42 as_of errors, 404s, D-77

def p42(r: Res, out):
    svc, mock = Svc(), Mock()
    if "snaps" not in STATE:
        p_pc(r, Res())
    token = STATE["token"]
    d = "chronos-kilns.test"
    bad_forms = ["2026-04-01T09:00:00", "2026-04-01", "2026-04-01 09:00:00+00:00", "2026-04-01T09:00:00+0000",
                 "2026-02-30T09:00:00+00:00", "", "2026-04-01T09:00:00 00:00", "2026-04-01T24:00:00+00:00",
                 "2026-04-01T09:00+00:00", "now", "1775034000"]
    for f in bad_forms:
        st, a = get(svc, token, f"/dossiers/{d}?as_of={q(f)}")
        r.check(f"P-42 as_of {f!r} -> 422 validation_failed", st == 422 and a.get("error", {}).get("code") == "validation_failed", (st, a))
        st, a = get(svc, token, f"/dossiers/{d}/values?true_at=2025-01-01&as_of={q(f)}")
        r.check(f"P-42 /values as_of {f!r} -> 422", st == 422 and a.get("error", {}).get("code") == "validation_failed", (st, a))
    st, a = get(svc, token, f"/dossiers/nobody-here.test?as_of={q(T(3))}")
    r.check("P-42 as_of on unknown dossier -> 404 not_found", st == 404 and a.get("error", {}).get("code") == "not_found", (st, a))
    rr = svc.req("GET", f"/dossiers/{d}?as_of={q(T(3))}")
    r.check("P-42 as_of without a token -> 401", rr.status_code == 401, rr.status_code)
    st, a = get(svc, token, f"/dossiers/WWW.Chronos-Kilns.TEST.?as_of={q(T(3))}")
    r.check("P-42 as_of with a domain to normalise", st == 200 and a.get("domain") == d, st)
    st, a = get(svc, token, f"/dossiers/{d}?as_of={q(T(3))}&as_of=garbage&foo=1")
    r.check("P-42 first occurrence counts, unknown parameter ignored", st == 200, st)
    # a dossier whose only build failed; a dossier still building its first build; D-77 running build
    for p in ("nimble", "kernel"):
        mock.fault(p, ["search", "extract", "research", "session"], "error")
    rr = svc.create(token, "almanac-press-two.test")
    svc.wait(token, "almanac-press-two.test")
    for p in ("nimble", "kernel"):
        mock.fault(p, ["search", "extract", "research", "session"], "none")
    st, a = get(svc, token, f"/dossiers/almanac-press-two.test?as_of={q(T(9))}")
    r.check("P-42 only a failed build -> as_of 404", st == 404, (st, a))
    st, a = get(svc, token, f"/dossiers/almanac-press-two.test/values?true_at=2025-01-01")
    r.check("P-42 only a failed build -> /values 404", st == 404, (st, a))
    st, g0 = get(svc, token, f"/dossiers/{d}")
    mock.fault("nimble", ["search"], "delay", 4)
    mock.fault("kernel", ["session"], "delay", 4)
    clock(svc, T(10))
    svc.req("POST", f"/dossiers/{d}/refresh", token=token, key=k())
    svc.create(token, "brand-new-dossier.test")
    time.sleep(0.5)
    st, a = get(svc, token, f"/dossiers/{d}?as_of={q(T(10))}")
    r.check("P-42 as_of during a running build: last ready build, running build's units not counted (D-77)",
            st == 200 and a.get("spent_units") == g0.get("spent_units") and a.get("fields") == g0.get("fields"),
            (st, a.get("spent_units") if isinstance(a, dict) else a, g0.get("spent_units")))
    st, a = get(svc, token, f"/dossiers/brand-new-dossier.test?as_of={q(T(10))}")
    r.check("P-42 first build still running -> as_of 404", st == 404, (st, a))
    mock.fault("nimble", ["search"], "none")
    mock.fault("kernel", ["session"], "none")
    svc.wait(token, d)
    svc.wait(token, "brand-new-dossier.test")


# ---------------------------------------------------------------- P-50 /values errors and defaults

def p50(r: Res, out):
    svc = Svc()
    if "snaps" not in STATE:
        p_pc(r, Res())
    token = STATE["token"]
    d = "chronos-kilns.test"
    for ta in ("", "2025-6-1", "2025-02-30", "20250601", "2025-06-01T00:00:00Z", "2025/06/01", " 2025-06-01"):
        st, a = get(svc, token, f"/dossiers/{d}/values?true_at={q(ta)}")
        r.check(f"P-50 true_at {ta!r} -> 422", st == 422 and a.get("error", {}).get("code") == "validation_failed", (st, a))
    st, a = get(svc, token, f"/dossiers/{d}/values")
    r.check("P-50 true_at missing -> 422", st == 422, (st, a))
    st, a = get(svc, token, "/dossiers/nobody-here.test/values?true_at=2025-01-01")
    r.check("P-50 unknown dossier -> 404", st == 404 and a.get("error", {}).get("code") == "not_found", (st, a))
    rr = svc.req("GET", f"/dossiers/{d}/values?true_at=2025-01-01")
    r.check("P-50 /values without a token -> 401", rr.status_code == 401, rr.status_code)
    st, a = get(svc, token, f"/dossiers/{d}/values?true_at=2025-01-01&as_of={q('2026-01-01T00:00:00+00:00')}")
    r.check("P-50 as_of before the first build -> 404", st == 404, (st, a))
    # default as_of = the service clock (it stands still): equal to an explicit as_of at that instant
    st, a = get(svc, token, f"/dossiers/{d}/values?true_at=2022-07-01")
    now = a.get("as_of") if isinstance(a, dict) else None
    st2, b = get(svc, token, f"/dossiers/{d}/values?true_at=2022-07-01&as_of={q(now or '')}")
    r.check("P-50 default as_of is the clock time, echoed, same answer as explicit", st == 200 and st2 == 200 and a == b,
            (st, now, st2))
    st, a = get(svc, token, f"/dossiers/www.CHRONOS-kilns.test./values?true_at=2022-07-01")
    r.check("P-50 /values normalises the domain", st == 200 and a.get("domain") == d, st)


# ---------------------------------------------------------------- P-60 /history errors

def p60(r: Res, out):
    svc = Svc()
    if "snaps" not in STATE:
        p_pc(r, Res())
    token = STATE["token"]
    st, a = get(svc, token, "/dossiers/nobody-here.test/history")
    r.check("P-60 /history unknown dossier -> 404", st == 404 and a.get("error", {}).get("code") == "not_found", (st, a))
    rr = svc.req("GET", "/dossiers/chronos-kilns.test/history")
    r.check("P-60 /history without a token -> 401", rr.status_code == 401, rr.status_code)
    st, a = get(svc, token, "/dossiers/bad_domain/history")
    r.check("P-60 /history invalid domain -> 422 or 404", st in (404, 422), st)
    st, a = get(svc, token, "/dossiers/WWW.BOARDROOM-INK.TEST/history")
    r.check("P-60 /history normalises the domain", st == 200 and a.get("domain") == "boardroom-ink.test", st)


# ---------------------------------------------------------------- P-70 feed paging and 422

def p70(r: Res, out):
    svc, mock = Svc(), Mock()
    if "snaps" not in STATE:
        p_pc(r, Res())
    token = STATE["token"]
    st, f = get(svc, token, "/changes?limit=200")
    n = len(f.get("changes", []))
    e, t = 5, 20
    while n <= 55:
        epoch(mock, e)
        clock(svc, T(t))
        build(svc, token, "chronos-kilns.test", False)
        e = 11 - e
        t += 1
        n = len(get(svc, token, "/changes?limit=200")[1]["changes"])
    st, full = get(svc, token, "/changes?limit=200")
    allc = full["changes"]
    st, dflt = get(svc, token, "/changes")
    r.check("P-70 defaults: since 0, limit 50, has_more true", st == 200 and dflt["changes"] == allc[:50] and dflt["has_more"] is True,
            (st, len(dflt.get("changes", [])), dflt.get("has_more")))
    for lim in (1, 7, 200):
        got, since, pages = [], 0, 0
        while True:
            st, p = get(svc, token, f"/changes?since={since}&limit={lim}")
            pages += 1
            got += p["changes"]
            if not p["changes"]:
                break
            more = any(c["seq"] > p["changes"][-1]["seq"] for c in allc)
            if p["has_more"] is not more:
                break
            since = p["changes"][-1]["seq"]
            if not p["has_more"] or pages > 200:
                break
        r.check(f"P-70 paging by {lim} returns every entry once, has_more exact", got == allc, (len(got), len(allc)))
    mid = allc[len(allc) // 2]["seq"]
    st, p = get(svc, token, f"/changes?since={mid}&limit=200")
    r.check("P-70 since lists only seq > since", st == 200 and p["changes"] == [c for c in allc if c["seq"] > mid])
    st, p = get(svc, token, f"/changes?since={allc[-1]['seq']}")
    r.check("P-70 since at the end -> empty, has_more false", st == 200 and p["changes"] == [] and p["has_more"] is False, p)
    st, p = get(svc, token, f"/changes?since={allc[-1]['seq'] + 1000}")
    r.check("P-70 since beyond the end -> empty", st == 200 and p["changes"] == [], p)
    for qs in ("since=-1", "since=1.5", "since=abc", "since=", "since=%2B1", "since=%201", "limit=0", "limit=201",
               "limit=-1", "limit=abc", "limit=", "limit=1e2", "limit=500&limit=1"):
        st, p = get(svc, token, f"/changes?{qs}")
        r.check(f"P-71 /changes?{qs} -> 422 validation_failed", st == 422 and p.get("error", {}).get("code") == "validation_failed", (st, p))
    st, p = get(svc, token, "/changes?limit=1&limit=500&foo=bar")
    r.check("P-71 first occurrence counts; unknown parameter ignored", st == 200 and len(p["changes"]) == 1, st)
    st, p = get(svc, token, "/changes?limit=200&since=0007")
    r.check("P-71 since with leading zeros is an integer", st == 200, st)
    rr = svc.req("GET", "/changes")
    r.check("P-75 /changes without a token -> 401", rr.status_code == 401, rr.status_code)


# ---------------------------------------------------------------- X: upgrades

def _export(s):
    rr = s.req("GET", "/_test/export")
    assert rr.status_code == 200, rr.text[:300]
    return rr.json()


def _upgrade(r: Res, out, label, which, folder, port):
    subprocess.run(["sh", ENV, which, folder], check=True)
    old, s3, mock = Svc(f"http://127.0.0.1:{port}"), Svc(), Mock()
    mock_corpus(SAMPLE)
    mock.reset(0)
    T0 = "2026-03-01T09:00:00+00:00"
    old.reset(fixture(USERS, now=T0))
    t_old = old.login()
    doms = sorted(load_corpus(SAMPLE))[:2]
    keys = {}
    for dmn in doms:
        kk = k()
        rr = old.create(t_old, dmn, key=kk)
        keys[dmn] = (kk, rr.status_code, rr.json())
        old.wait(t_old, dmn)
    # a dossier whose only build failed: researched_at null
    mock.fault("nimble", ["search", "extract", "research"], "error")
    old.create(t_old, "never-ready.test")
    old.wait(t_old, "never-ready.test")
    mock.fault("nimble", ["search", "extract", "research"], "none")
    olds = {dmn: old.req("GET", f"/dossiers/{dmn}", token=t_old).json() for dmn in doms + ["never-ready.test"]}
    exp = _export(old)
    dump(os.path.join(out, f"{label}-export.json"), exp)
    s3.reset(fixture(USERS, now="2026-03-05T09:00:00+00:00"))
    t_new = s3.login("two@example.com")
    rr = s3.req("POST", "/_test/import", json_body=exp)
    r.check(f"{label} real export imports (204)", rr.status_code == 204, (rr.status_code, rr.text[:300]))
    for name, tok in (("old service token", t_old), ("token issued before the import", t_new)):
        r.check(f"{label} {name} still valid", s3.req("GET", "/dossiers", token=tok).status_code == 200)
    for dmn in doms:
        o = olds[dmn]
        st, n = get(s3, t_old, f"/dossiers/{dmn}")
        ra = o.get("researched_at")
        why = []
        if st != 200 or list(n.get("fields", {})) != list(FIELDS7):
            why.append(("shape", st))
        else:
            for f in FIELDS7[:-1]:
                of, nf = o["fields"][f], n["fields"][f]
                if nf.get("value") != of.get("value"):
                    why.append((f, "value", nf.get("value"), of.get("value")))
                if nf.get("value") is not None and (nf.get("learned_at") != ra or nf.get("true_from") is not None):
                    why.append((f, "learned_at/true_from", nf.get("learned_at"), nf.get("true_from")))
                for c in nf.get("candidates") or []:
                    if c.get("learned_at") != c.get("retrieved_at") or c.get("true_from") is not None:
                        why.append((f, "candidate learned_at/true_from", c.get("learned_at"), c.get("retrieved_at"), c.get("true_from")))
            ex = n["fields"]["executives"]
            if ex.get("value") is not None or ex.get("status") != "unknown" or ex.get("candidates"):
                why.append(("executives not unknown", ex))
            if n.get("spent_units") != o.get("spent_units"):
                why.append(("spent_units", n.get("spent_units"), o.get("spent_units")))
        r.check(f"{label} {dmn} imported fields, learned_at = researched_at, true_from null, executives unknown", not why, why[:5])
        st, h = get(s3, t_old, f"/dossiers/{dmn}/history")
        want = {f: ([("initial", o["fields"][f]["value"], None, ra)] if o["fields"][f].get("value") is not None else [])
                for f in FIELDS7[:-1]}
        want["executives"] = []
        got = {f: [(e.get("type"), e.get("value"), e.get("true_from"), e.get("learned_at")) for e in h.get("fields", {}).get(f, [])]
               for f in FIELDS7} if st == 200 else None
        r.check(f"{label} {dmn} history: one initial entry per valued field, executives none", got == want, {"got": got, "want": want})
        for at, code in ((ra, 200), (shift(ra, -1), 404)):
            st, a = get(s3, t_old, f"/dossiers/{dmn}?as_of={q(at)}")
            ok = st == code and (code != 200 or all(a["fields"][f]["value"] == o["fields"][f]["value"] for f in FIELDS7[:-1]))
            r.check(f"{label} {dmn} as_of {'at' if code == 200 else 'before'} researched_at -> {code}", ok, (st, str(a)[:200]))
        st, v = get(s3, t_old, f"/dossiers/{dmn}/values?true_at=2026-01-01&as_of={q(ra)}")
        r.check(f"{label} {dmn} /values after import: versions with null true_from hold on no date (all null)",
                st == 200 and all(v["fields"][f]["value"] is None for f in FIELDS7), (st, str(v)[:300]))
        kk, code, body = keys[dmn]
        n0 = len(mock.log())
        rr = s3.req("POST", "/dossiers", token=t_old, key=kk, json_body={"domain": dmn})
        time.sleep(0.4)
        r.check(f"{label} {dmn} completed idempotent request replays the original response",
                rr.status_code == code and rr.json() == body and len(mock.log()) == n0, (rr.status_code, rr.text[:200]))
    nr_ra = olds["never-ready.test"].get("researched_at")
    if nr_ra is None:
        st, a = get(s3, t_old, f"/dossiers/never-ready.test?as_of={q('2027-01-01T00:00:00+00:00')}")
        r.check(f"{label} dossier with researched_at null: as_of 404", st == 404, (st, a))
    else:
        r.check(f"{label} note: the old service's failed-only dossier has researched_at {nr_ra}", True)
    st, f = get(s3, t_old, "/changes")
    r.check(f"{label} feed empty after the import", st == 200 and f.get("changes") == [], (st, f))
    # first build after the import compares with the imported values; executives' first value is a change
    corpus = load_corpus(SAMPLE)
    epoch(mock, 1)
    clock(s3, "2026-03-06T09:00:00+00:00")
    dmn = doms[0]
    nd = build(s3, t_old, dmn, False)
    st, f = get(s3, t_old, "/changes")
    mine = [(c["field"], c["type"], c["from"]) for c in f.get("changes", []) if c["domain"] == dmn]
    o = olds[dmn]
    want = []
    for fl in FIELDS7:
        ov = None if fl == "executives" else o["fields"][fl]["value"]
        nv = nd["fields"][fl]["value"]
        if value_key(fl, ov) != value_key(fl, nv):
            # imported true_from is null, so every difference is a change
            want.append((fl, "change", ov))
    r.check(f"{label} first build after import: every differing field a change (imported true_from null), "
            "executives first value a change", mine == want, {"got": mine, "want": want})
    nr = build(s3, t_old, "never-ready.test", False)
    st, h = get(s3, t_old, "/dossiers/never-ready.test/history")
    types = {fl: [e["type"] for e in h["fields"][fl]] for fl in FIELDS7} if st == 200 else st
    first = "initial" if nr_ra is None else "change"
    want = {fl: ([first] if nr["fields"][fl]["value"] is not None else []) for fl in FIELDS7}
    r.check(f"{label} failed-only dossier's first ready build after import gives {first} entries", types == want, (types, want))
    sc = score_dossier3(nd, dmn, expected3(corpus, dmn, 1), browser_index(mock.log()))
    r.check(f"{label} next build after import is oracle-correct", all(v["correct"] for v in sc.values()),
            {f: v["why"][:2] for f, v in sc.items() if not v["correct"]})
    subprocess.run(["docker", "rm", "-f", f"dossier-dark-factory-reviewer-{which}"], check=False, stdout=subprocess.DEVNULL)


def x01(r: Res, out):
    _upgrade(r, out, "X-01 stage-1", "svc1", os.path.join(REPO, "stage-1"), 28001)


def x02(r: Res, out):
    _upgrade(r, out, "X-02 stage-2", "svc2", os.path.join(REPO, "stage-2"), 28002)


def _reads(svc, token, doms, times):
    res = {"list": get(svc, token, "/dossiers"), "feed": get(svc, token, "/changes?limit=200")}
    for d in doms:
        res[d] = get(svc, token, f"/dossiers/{d}")
        res[d + "/history"] = get(svc, token, f"/dossiers/{d}/history")
        for t in times:
            res[f"{d}@{t}"] = get(svc, token, f"/dossiers/{d}?as_of={q(t)}")
            for day in ("2019-12-31", "2021-06-01", "2022-06-01", "2024-06-01", "2025-06-01"):
                res[f"{d}/values@{t}/{day}"] = get(svc, token, f"/dossiers/{d}/values?true_at={day}&as_of={q(t)}")
    return res


def x03(r: Res, out):
    svc, mock = Svc(), Mock()
    if "snaps" not in STATE:
        p_pc(r, Res())
    token = STATE["token"]
    times = [T(e) for e in EPOCHS]
    before = _reads(svc, token, DOMS, times)
    exp = _export(svc)
    dump(os.path.join(out, "x03-export.json"), exp)
    r.check("X-03 export format_version 1, state schema 3", exp.get("format_version") == 1
            and (exp.get("state") or {}).get("schema") == 3, (exp.get("format_version"), (exp.get("state") or {}).get("schema")))
    svc.reset(fixture(USERS, now="2026-01-01T00:00:00+00:00"))
    rr = svc.req("POST", "/_test/import", json_body=exp)
    r.check("X-03 stage-3 export imports into a reset service (204)", rr.status_code == 204, (rr.status_code, rr.text[:300]))
    after = _reads(svc, token, DOMS, times)
    diff = [kk for kk in before if before[kk] != after[kk]]
    r.check("X-03 round trip: GET, as_of at every build, /values, /history, /changes, list identical", not diff,
            {kk: (str(before[kk])[:200], str(after[kk])[:200]) for kk in diff[:4]})
    maxseq = max(c["seq"] for c in before["feed"][1]["changes"])
    clock(svc, T(30))
    epoch(mock, 0)
    build(svc, token, "chronos-kilns.test", False)
    st, f = get(svc, token, f"/changes?since={maxseq}")
    r.check("X-03 entries after the import continue above the imported seq", st == 200 and f["changes"]
            and all(c["seq"] > maxseq for c in f["changes"]), (st, f))
    STATE["x03_export"] = exp


def x04(r: Res, out):
    svc = Svc()
    if "x03_export" not in STATE:
        x03(r, out)
    token = STATE["token"]
    exp = STATE["x03_export"]
    base = _reads(svc, token, ("chronos-kilns.test",), [T(3)])
    for label, mut in (("schema 99", lambda e: e["state"].__setitem__("schema", 99)),
                       ("format_version 2", lambda e: e.__setitem__("format_version", 2)),
                       ("state not an object", lambda e: e.__setitem__("state", [])),
                       ("history entry with a bad type", lambda e: _corrupt_history(e))):
        e = json.loads(json.dumps(exp))
        try:
            mut(e)
        except Exception as ex:  # noqa: BLE001
            r.check(f"X-04 could not build mutation {label}", False, repr(ex))
            continue
        rr = svc.req("POST", "/_test/import", json_body=e)
        now = _reads(svc, token, ("chronos-kilns.test",), [T(3)])
        r.check(f"X-04 invalid import ({label}) -> 422, state unchanged", rr.status_code == 422 and now == base,
                (rr.status_code, rr.text[:200]))


def _corrupt_history(e):
    """Set the first history entry's type found anywhere in the state to 'bogus'."""
    def walk(o):
        if isinstance(o, dict):
            if o.get("type") in ("initial", "change", "correction") and "learned_at" in o:
                o["type"] = "bogus"
                return True
            return any(walk(v) for v in o.values())
        if isinstance(o, list):
            return any(walk(v) for v in o)
        return False
    if not walk(e["state"]):
        raise ValueError("no history entry found in the export")


# order matters: the first group shares the PC state; P-41, P-30 and the X-01/X-02 upgrades reset
PROBES = {"PC": p_pc, "P-12": p12, "P-20": p20, "P-42": p42, "P-50": p50, "P-60": p60, "P-70": p70,
          "X-03": x03, "X-04": x04, "P-41": p41, "P-30": p30, "X-01": x01, "X-02": x02}


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    names = sys.argv[2:] or list(PROBES)
    r = Res()
    for n in names:
        print(f"== {n}")
        try:
            PROBES[n](r, out)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            r.check(f"{n} crashed", False, repr(e))
    dump(os.path.join(out, "probes3.json"), r.rows)
    fails = [x for x in r.rows if not x["ok"]]
    print(f"{len(r.rows) - len(fails)} pass, {len(fails)} fail; 5xx seen: {len(FIVEXX)} {FIVEXX[:5]}")


if __name__ == "__main__":
    main()
