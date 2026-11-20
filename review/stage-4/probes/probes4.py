"""Reviewer's stage-4 API probes (ledger F-xx). Written from stage-4.md and brief D-79..D-97.

Preconditions: env.sh up <stage-4 dir> [corpus] (SVC_PATH=render for the render path). Probes
switch the mock corpus themselves.
Usage: probes4.py <out-dir> [names ...]
  names: PC P-43 P-46 P-47 P-50 B-01..B-11 E-01..E-08 X-01 X-02 X-03 X-04 (default: all)
Each check prints PASS/FAIL; results go to <out-dir>/probes4.json.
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
sys.path.insert(0, HERE)
import score4 as S  # noqa: E402  (sets up the import paths)
from client import FIVEXX, Mock, Svc, dump, fixture  # noqa: E402
from evidence4 import expected4, expected_rounds4, load_corpus  # noqa: E402
import evidence4 as EV  # noqa: E402
import stage4 as O  # noqa: E402
from stage4 import FIELDS8, SIX  # noqa: E402

ENV = os.path.join(HERE, "env.sh")
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PC = os.path.join(HERE, "corpus-probe4")
SAMPLE = "/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/corpus/sample"
DOMS = ("cobalt-meadow.test", "ember-quay.test", "lumen-orchard.test", "quarry-lantern.test",
        "velvet-anchor.test")
EPOCHS = range(5)
USERS = [{"id": "u_rev", "email": "rev@example.com", "password": "correct horse", "display_name": "Rev"},
         {"id": "u_two", "email": "two@example.com", "password": "correct horse", "display_name": "Two"}]
ALL_DOWN = [("nimble", ["search", "extract", "research"]), ("tavily", ["search", "extract"]),
            ("kernel", ["session"]), ("browserbase", ["session", "browse"])]


def T(e: float) -> str:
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
    subprocess.run(["sh", ENV, "mock", path], check=True, stdout=subprocess.DEVNULL)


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


def fresh(svc, mock, corpus=None, now=None):
    if corpus:
        mock_corpus(corpus)
    mock.reset(0)
    svc.reset(fixture(USERS, now=now or T(0)))
    return svc.login()


def set_faults(mock, pairs, mode):
    for prov, methods in pairs:
        mock.fault(prov, methods, mode)


def cs_first(exp, t):
    """corroborated_since for a dossier's first ready build: t when corroborated, else null."""
    for f in FIELDS8:
        exp[f]["corroborated_since"] = t if exp[f]["corroborated"] else None
    return exp


def score_all(r, label, d, dom, exp, log):
    sc = S.score_dossier4(d, dom, exp, S.browser_index(log))
    bad = {f: v["why"][:3] for f, v in sc.items() if not v["correct"]}
    r.check(f"{label} {dom}: all 8 fields oracle-correct", not bad, bad)
    return sc


# ---------------------------------------------------------------- PC: probe corpus, 5 epochs

STATE: dict = {}


def run_pc(svc, mock, epochs=EPOCHS, doms=DOMS):
    token = fresh(svc, mock, PC)
    snaps = {d: [] for d in doms}
    calls = {d: [] for d in doms}
    seen = 0
    for e in epochs:
        epoch(mock, e)
        if e:
            clock(svc, T(e))
        for d in doms:
            snaps[d].append(build(svc, token, d, e == 0))
            time.sleep(0.2)
            log = mock.log()
            calls[d].append(log[seen:])
            seen = len(log)
    return token, snaps, calls


def p_pc(r: Res, out):
    svc, mock = Svc(), Mock()
    token, snaps, calls = run_pc(svc, mock)
    STATE.update(token=token, snaps=snaps, calls=calls)
    corpus = load_corpus(PC)
    log = mock.log()
    idx = S.browser_index(log)
    feed = get(svc, token, "/changes?limit=200")[1].get("changes", [])
    allexp = {d: expected_rounds4(corpus, d, list(EPOCHS), [s["researched_at"] for s in snaps[d]]) for d in DOMS}
    STATE["exp"] = {d: v[0] for d, v in allexp.items()}
    for d in DOMS:
        try:
            _pc_domain(r, svc, token, d, snaps, calls, idx, feed, allexp[d])
        except Exception as ex:  # noqa: BLE001
            r.check(f"PC {d} crashed", False, repr(ex))
    # D-82/D-83 specifics from the log
    qc = [S.originals_fetched(c) for c in calls["quarry-lantern.test"]]
    want = {"https://wireroot.test/ql", "https://midtwo.test/ql", "https://h3a.test/ql", "https://h3b.test/ql",
            "https://h3c.test/ql", "https://h4a.test/ql", "https://h4b.test/ql", "https://h4c.test/ql",
            "https://gone.test/ql", "https://midok.test/ql", "https://vanished.test/ql"}
    r.check("PC quarry-lantern: originals fetched every build are exactly the chain URLs up to 3 hops (no h4d)",
            all(set(x) == want for x in qc), [sorted(set(x) ^ want) for x in qc])
    vc = [S.originals_fetched(c) for c in calls["velvet-anchor.test"]]
    r.check("PC velvet-anchor: no fetch for First-Published-By, self-canonical or already-read cycle pages; slash URL fetched",
            all(set(x) == {"https://slashy.test/va/"} for x in vc), vc)
    dump(os.path.join(out, "pc-snaps.json"), {"snaps": snaps})


def _pc_domain(r, svc, token, d, snaps, calls, idx, feed, allexp_d):
    if True:
        times = [s["researched_at"] for s in snaps[d]]
        r.check(f"PC {d} build times are the set clock", times == [T(e) for e in EPOCHS], times)
        outs, hist, ofeed = allexp_d
        for e, (snap, exp) in enumerate(zip(snaps[d], outs)):
            sc = S.score_dossier4(snap, d, exp, idx)
            bad = {f: v["why"][:3] for f, v in sc.items() if not v["correct"]}
            r.check(f"PC {d} e{e}: all 8 fields oracle-correct (origins, kinds, corroboration, investors)", not bad, bad)
            cost, issues = S.build_checks4(calls[d][e], d)
            r.check(f"PC {d} e{e}: build log checks (<= 80, originals once, no double read)", not issues, issues)
        lp = S.learned_checks4(snaps[d])
        r.check(f"PC {d} learned_at self-consistent over 5 builds", not lp, lp[:5])
        own = S.own_corroborated_since(snaps[d])
        got = [{f: s["fields"][f].get("corroborated_since") for f in FIELDS8 if f in s["fields"]} for s in snaps[d]]
        r.check(f"PC {d} corroborated_since consistent with the service's own candidates over its builds",
                got == own, [(i, {f: (g.get(f), o[f]) for f in FIELDS8 if g.get(f) != o[f]}) for i, (g, o) in enumerate(zip(got, own)) if g != o])
        st, h = get(svc, token, f"/dossiers/{d}/history")
        oh, of = S.own_history4(snaps[d])
        keys = ("type", "value", "true_from", "learned_at", "citations")
        okh = st == 200 and list(h.get("fields", {})) == list(FIELDS8) and all(
            [{kk: e.get(kk) for kk in keys} for e in h["fields"][f]] == [{kk: e.get(kk) for kk in keys} for e in oh[f]]
            for f in FIELDS8)
        r.check(f"PC {d} /history equals the entries its own values imply (8 fields, per-name investors typing)", okh,
                st if st != 200 else {f: ([(e["type"], e["value"]) for e in h["fields"].get(f, [])], [(e["type"], e["value"]) for e in oh[f]])
                                      for f in FIELDS8 if [(e["type"], e["value"]) for e in h["fields"].get(f, [])] != [(e["type"], e["value"]) for e in oh[f]]})
        got = {f: [(e["type"], e["value"], e["true_from"]) for e in h.get("fields", {}).get(f, [])] for f in FIELDS8}
        want = {f: [(e["type"], e["value"], e["true_from"]) for e in hist[f]] for f in FIELDS8}
        r.check(f"PC {d} /history equals the oracle", got == want, {f: (got[f], want[f]) for f in FIELDS8 if got[f] != want[f]})
        mine = [(c["field"], c["type"], c["from"], c["to"], c["true_from"]) for c in feed if c["domain"] == d]
        wantf = [(c["field"], c["type"], c["from"], c["to"], c["true_from"]) for c in ofeed]
        r.check(f"PC {d} feed entries equal the oracle, in order (investors last within a build)", mine == wantf,
                {"got": mine, "want": wantf})


def need_pc(r, out):
    if "snaps" not in STATE:
        p_pc(r, out)


# ---------------------------------------------------------------- P-43 failed build gathers nothing

def p43(r: Res, out):
    need_pc(r, out)
    svc, mock = Svc(), Mock()
    token = STATE["token"]
    d = "ember-quay.test"
    st, g0 = get(svc, token, f"/dossiers/{d}")
    st, h0 = get(svc, token, f"/dossiers/{d}/history")
    clock(svc, T(5))
    set_faults(mock, ALL_DOWN, "error")
    t0 = time.monotonic()
    svc.req("POST", f"/dossiers/{d}/refresh", token=token, key=k())
    g1, _ = svc.wait(token, d)
    secs = time.monotonic() - t0
    set_faults(mock, ALL_DOWN, "none")
    r.check("P-43 refresh with every provider down: failed within 10 s, fields kept", g1["state"] == "failed"
            and g1["fields"] == g0["fields"] and secs <= 10.5, (g1["state"], round(secs, 1)))
    clock(svc, T(6))
    g2 = build(svc, token, d, False)
    st, h2 = get(svc, token, f"/dossiers/{d}/history")
    r.check("P-43 next ready build: corroborated_since unchanged (failed build gathered nothing), no history entry",
            {f: g2["fields"][f].get("corroborated_since") for f in FIELDS8} == {f: g0["fields"][f].get("corroborated_since") for f in FIELDS8}
            and h2 == h0, {f: (g0["fields"][f].get("corroborated_since"), g2["fields"][f].get("corroborated_since")) for f in FIELDS8})


# ---------------------------------------------------------------- P-46 as_of, P-47 /values, P-50

def p46(r: Res, out):
    need_pc(r, out)
    svc = Svc()
    token, snaps = STATE["token"], STATE["snaps"]
    for d in DOMS:
        bad = []
        for e in EPOCHS:
            for at in (T(e), shift(T(e), 3600)):
                st, a = get(svc, token, f"/dossiers/{d}?as_of={q(at)}")
                if st != 200 or a.get("fields") != snaps[d][e]["fields"]:
                    bad.append((e, at, st, [f for f in FIELDS8 if st == 200 and a["fields"].get(f) != snaps[d][e]["fields"][f]]))
        r.check(f"P-46 {d} ?as_of= at and after each build equals that build's read (new keys as of then)", not bad, bad[:4])


def p47(r: Res, out):
    need_pc(r, out)
    svc = Svc()
    token = STATE["token"]
    exps = STATE["exp"]
    days = ("2004-06-01", "2020-01-01", "2021-03-01", "2022-06-01", "2023-06-01", "2024-03-03", "2025-07-01", "2026-03-01")
    for d in DOMS:
        bad = []
        for e in (0, 2, 4):
            gathered = [(b, u, tf, cs) for b in range(e + 1) for (u, tf, cs) in exps[d][b]["_meta"]["gathered"]]
            st, asof = get(svc, token, f"/dossiers/{d}?as_of={q(T(e))}")
            for day in days:
                st, v = get(svc, token, f"/dossiers/{d}/values?true_at={day}&as_of={q(T(e))}")
                if st != 200 or list(v.get("fields", {})) != list(FIELDS8):
                    bad.append((e, day, st, "shape"))
                    continue
                want = O.values_at4(gathered, day)
                for f in FIELDS8:
                    g, w = v["fields"][f], want[f]
                    gk = (O.value_key(f, g.get("value")), g.get("true_from"),
                          [(c["url"], c["excerpt"]) for c in g.get("citations") or []], g.get("origins"), g.get("corroborated"))
                    wk = (O.value_key(f, w["value"]), w["true_from"], [(c["url"], c["excerpt"]) for c in w["citations"]],
                          w["origins"], w["corroborated"])
                    if gk != wk:
                        bad.append((e, day, f, "got", gk, "want", wk))
                    sel = asof["fields"][f]
                    wcs = sel.get("corroborated_since") if O.value_key(f, sel["value"]) == O.value_key(f, g.get("value")) and g.get("value") is not None else None
                    if g.get("corroborated_since") != wcs:
                        bad.append((e, day, f, "corroborated_since", g.get("corroborated_since"), wcs))
        r.check(f"P-47 {d} /values: value, true_from, citations, origins, corroborated from holding candidates; "
                "corroborated_since per D-87", not bad, bad[:5])


def p50(r: Res, out):
    need_pc(r, out)
    svc = Svc()
    token = STATE["token"]
    d = "cobalt-meadow.test"
    for path in (f"/dossiers/{d}", f"/dossiers/{d}?as_of={q(T(2))}", f"/dossiers/{d}/values?true_at=2025-01-01",
                 f"/dossiers/{d}/history"):
        st, j = get(svc, token, path)
        r.check(f"P-50 {path} lists the eight fields in order", st == 200 and list(j.get("fields", {})) == list(FIELDS8),
                (st, list(j.get("fields", {})) if isinstance(j, dict) else j))
    st, j = get(svc, token, "/dossiers?limit=5")
    r.check("P-50 GET /dossiers still answers 200", st == 200, st)


# ---------------------------------------------------------------- batches

def post_batch(svc, token, body, key="auto", raw=None):
    return svc.req("POST", "/batches", token=token, key=(k() if key == "auto" else key), json_body=body, raw=raw)


def wait_batch(svc, token, bid, timeout=180):
    t0 = time.monotonic()
    while True:
        st, b = get(svc, token, f"/batches/{bid}")
        if st == 200 and b.get("state") == "done":
            return b
        if time.monotonic() - t0 > timeout:
            raise TimeoutError(f"batch {bid} not done: {st} {b}")
        time.sleep(0.25)


def err(rr):
    try:
        return rr.status_code, rr.json().get("error", {}).get("code")
    except ValueError:
        return rr.status_code, None


def b01(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    body = {"domains": ["nobody-one.test"], "budget_units": 1}
    rr = svc.req("POST", "/batches", token=token, json_body=body)
    r.check("B-01 no Idempotency-Key -> 400", rr.status_code == 400, err(rr))
    rr = post_batch(svc, token, body, key="")
    r.check("B-01 empty Idempotency-Key -> 400", rr.status_code == 400, err(rr))
    rr = post_batch(svc, token, body, key="x" * 256)
    r.check("B-01 Idempotency-Key of 256 chars -> 422", err(rr) == (422, "validation_failed"), err(rr))
    rr = svc.req("POST", "/batches", key=k(), json_body=body)
    r.check("B-01 no token -> 401", rr.status_code == 401, rr.status_code)
    key = "y" * 255
    a = post_batch(svc, token, body, key=key)
    b = post_batch(svc, token, body, key=key)
    r.check("B-01 first use 202, replay 200 with the identical body", a.status_code == 202 and b.status_code == 200
            and b.json() == a.json(), (a.status_code, b.status_code, a.text[:200], b.text[:200]))
    c = post_batch(svc, token, {"domains": ["nobody-two.test"], "budget_units": 1}, key=key)
    r.check("B-01 same key, different body -> 409", c.status_code == 409, err(c))
    c = post_batch(svc, token, {"domains": "not-a-list", "budget_units": "x"}, key=key)
    r.check("B-01 claimed key resolved before validation (invalid body -> 409, not 4xx validation)", c.status_code == 409, err(c))
    c = post_batch(svc, token, {"domains": ["nobody-one.test"], "budget_units": 1, "extra": True}, key=key)
    r.check("B-01 unknown keys ignored in the replay comparison (200)", c.status_code == 200 and c.json() == a.json(), err(c))
    t2 = svc.login("two@example.com")
    c = post_batch(svc, t2, body, key=key)
    r.check("B-01 same key by another user is an independent first use (202)", c.status_code == 202, err(c))
    # concurrent identical first uses: one batch
    key2 = k()
    res = []
    th = [threading.Thread(target=lambda: res.append(post_batch(svc, token, {"domains": ["nobody-three.test"], "budget_units": 2}, key=key2)))
          for _ in range(5)]
    [t.start() for t in th]
    [t.join() for t in th]
    ids = {x.json().get("batch_id") for x in res if x.status_code in (200, 202)}
    r.check("B-01 five concurrent identical first uses: one batch, one 202, others 200 same body",
            len(ids) == 1 and sorted(x.status_code for x in res) == [200, 200, 200, 200, 202], ([x.status_code for x in res], ids))


def b02(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    cases = [("domains missing", {"budget_units": 5}, 422), ("domains empty", {"domains": [], "budget_units": 5}, 422),
             ("51 domains", {"domains": [f"d{i}.test" for i in range(51)], "budget_units": 5}, 422),
             ("domains a string", {"domains": "a.test", "budget_units": 5}, 400),
             ("domains an object", {"domains": {"a": 1}, "budget_units": 5}, 400),
             ("entry not a string", {"domains": ["a.test", 7], "budget_units": 5}, 400),
             ("entry invalid after normalisation", {"domains": ["a.test", "not a domain!"], "budget_units": 5}, 422),
             ("entry empty", {"domains": [""], "budget_units": 5}, 422),
             ("duplicates after normalisation", {"domains": ["Dup.test", "www.dup.test."], "budget_units": 5}, 422)]
    for label, body, code in cases:
        rr = post_batch(svc, token, body)
        want = (code, "validation_failed" if code == 422 else "malformed_request")
        r.check(f"B-02 {label} -> {code}", err(rr) == want, err(rr))
    for label, raw in (("body not JSON", "{not json"), ("body a JSON array", "[1,2]")):
        rr = post_batch(svc, token, None, raw=raw)
        r.check(f"B-02 {label} -> 400", rr.status_code == 400, err(rr))
    rr = post_batch(svc, token, {"domains": [f"fifty-{i}.test" for i in range(50)], "budget_units": 1})
    ok = rr.status_code == 202 and len(rr.json().get("dossiers", [])) == 50
    r.check("B-02 exactly 50 domains accepted (202)", ok, err(rr))
    if ok:
        b = wait_batch(svc, token, rr.json()["batch_id"])
        r.check("B-02 50-domain batch with budget 1 never exceeds it; every build terminal",
                b["spent_units"] <= 1 and all(x["state"] in ("ready", "failed") for x in b["dossiers"])
                and sum(c.get("cost", 0) for c in mock.log()) == b["spent_units"],
                (b["spent_units"], {x["state"] for x in b["dossiers"]}, sum(c.get("cost", 0) for c in mock.log())))


def b03(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    for label, v in (("missing", None), ("string '200'", "200"), ("true", True), ("false", False), ("1.5", 1.5),
                     ("null", "NULL"), ("0", 0), ("-5", -5), ("100001", 100001), ("list", [200]), ("object", {"n": 1})):
        body = {"domains": ["budget-case.test"]}
        if v is not None:
            body["budget_units"] = None if v == "NULL" else v
        rr = post_batch(svc, token, body)
        r.check(f"B-03 budget_units {label} -> 422 validation_failed", err(rr) == (422, "validation_failed"), err(rr))
    rr = post_batch(svc, token, None, raw='{"domains": ["budget-case.test"], "budget_units": 1e400}')
    r.check("B-03 budget_units 1e400 -> 422 (or 400 as unparsable)", rr.status_code in (400, 422), err(rr))
    rr = post_batch(svc, token, {"domains": "x.test", "budget_units": "200"})
    r.check("B-03 D-89 order: wrong-type domains checked before budget_units -> 400", rr.status_code == 400, err(rr))
    for label, v in (("1", 1), ("100000", 100000), ("200.0 (integral, D-89)", 200.0)):
        rr = post_batch(svc, token, {"domains": [f"ok-{len(label)}-{v}.test".replace(".0", "")], "budget_units": v})
        r.check(f"B-03 budget_units {label} accepted (202), echoed as given value", rr.status_code == 202
                and rr.json().get("budget_units") == v, err(rr) if rr.status_code != 202 else rr.json().get("budget_units"))


def b04(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    rr = post_batch(svc, token, {"domains": [" WWW.Lumen-Orchard.TEST. ", "velvet-anchor.test"], "budget_units": 200})
    j = rr.json() if rr.status_code == 202 else {}
    r.check("B-04 202 with keys batch_id, state, budget_units, spent_units, dossiers", rr.status_code == 202
            and set(j) == {"batch_id", "state", "budget_units", "spent_units", "dossiers"}, (rr.status_code, sorted(j)))
    r.check("B-04 batch_id b_1 after reset, state running, spent 0 at creation", j.get("batch_id") == "b_1"
            and j.get("state") == "running" and j.get("spent_units") == 0, j)
    r.check("B-04 dossiers: normalised domains in the order given, state building, keys {domain, state}",
            [x.get("domain") for x in j.get("dossiers", [])] == ["lumen-orchard.test", "velvet-anchor.test"]
            and all(set(x) == {"domain", "state"} and x["state"] == "building" for x in j.get("dossiers", [])), j.get("dossiers"))
    b = wait_batch(svc, token, j["batch_id"])
    r.check("B-04 GET /batches/{id} same shape, state done, dossiers ready", set(b) == set(j) and b["state"] == "done"
            and [x["state"] for x in b["dossiers"]] == ["ready", "ready"], b)
    rr2 = post_batch(svc, token, {"domains": ["quarry-lantern.test"], "budget_units": 5})
    r.check("B-04 next batch id b_2", rr2.status_code == 202 and rr2.json().get("batch_id") == "b_2", rr2.text[:200])
    wait_batch(svc, token, "b_2")


def b05(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    d1, d2 = "lumen-orchard.test", "velvet-anchor.test"
    g0 = build(svc, token, d1, True)
    st, h0 = get(svc, token, f"/dossiers/{d1}/history")
    n0 = len(mock.log())
    clock(svc, T(1))
    rr = post_batch(svc, token, {"domains": [d1, d2], "budget_units": 200})
    j = rr.json()
    r.check("B-05 existing dossier listed with its state (ready), new one building",
            [x["state"] for x in j["dossiers"]] == ["ready", "building"], j["dossiers"])
    b = wait_batch(svc, token, j["batch_id"])
    time.sleep(0.3)
    calls = mock.log()[n0:]
    g1 = get(svc, token, f"/dossiers/{d1}")[1]
    st, h1 = get(svc, token, f"/dossiers/{d1}/history")
    g2 = get(svc, token, f"/dossiers/{d2}")[1]
    r.check("B-05 existing dossier not researched: researched_at, spent_units, fields, history unchanged",
            g1["researched_at"] == g0["researched_at"] and g1["spent_units"] == g0["spent_units"]
            and g1["fields"] == g0["fields"] and h1 == h0, (g0["researched_at"], g1["researched_at"]))
    r.check("B-05 no call names the existing domain", not [c for c in calls if d1 in json.dumps(c.get("query") or "")],
            [c.get("query") for c in calls if d1 in json.dumps(c.get("query") or "")])
    cost = sum(c.get("cost", 0) for c in calls)
    r.check("B-05 batch spent = log cost = new dossier's spent_units (existing costs nothing)",
            b["spent_units"] == cost == g2["spent_units"], (b["spent_units"], cost, g2["spent_units"]))
    corpus = load_corpus(PC)
    score_all(r, "B-05 batch build", g2, d2, cs_first(expected4(corpus, d2, 0), g2["researched_at"]), mock.log())
    rr = post_batch(svc, token, {"domains": [d1, d2], "budget_units": 7})
    j = rr.json()
    r.check("B-05/B-08 batch of existing domains only: done at once, spent 0, states ready",
            j.get("state") == "done" and j.get("spent_units") == 0 and [x["state"] for x in j["dossiers"]] == ["ready", "ready"], j)


def b06(r: Res, out):
    """Shared budget accounting with concurrent builds; every build oracle-correct when the budget suffices."""
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    corpus = load_corpus(PC)
    rr = post_batch(svc, token, {"domains": list(DOMS), "budget_units": 400})
    b = wait_batch(svc, token, rr.json()["batch_id"])
    time.sleep(0.3)
    log = mock.log()
    cost = sum(c.get("cost", 0) for c in log)
    ds = {d: get(svc, token, f"/dossiers/{d}")[1] for d in DOMS}
    r.check("B-06 batch spent = log cost = sum of the dossiers' spent_units, <= budget, each <= 80",
            b["spent_units"] == cost == sum(x["spent_units"] for x in ds.values()) and cost <= 400
            and all(x["spent_units"] <= 80 for x in ds.values()), (b["spent_units"], cost, {d: x["spent_units"] for d, x in ds.items()}))
    for d in DOMS:
        score_all(r, "B-06 batch (budget 400)", ds[d], d, cs_first(expected4(corpus, d, 0), ds[d]["researched_at"]), log)


def b07(r: Res, out):
    """Tight budgets: never exceeded; each build's fields exactly what its obtained evidence supports."""
    svc, mock = Svc(), Mock()
    for budget in (1, 2, 4, 9, 17, 30):
        token = fresh(svc, mock, PC)
        d = "quarry-lantern.test"
        rr = post_batch(svc, token, {"domains": [d], "budget_units": budget})
        b = wait_batch(svc, token, rr.json()["batch_id"])
        time.sleep(0.3)
        log = mock.log()
        cost = sum(c.get("cost", 0) for c in log)
        g = get(svc, token, f"/dossiers/{d}")[1]
        r.check(f"B-07 budget {budget}: spent {b['spent_units']} = log = dossier spent, <= budget, build ready",
                b["spent_units"] == cost == g["spent_units"] and cost <= budget and g["state"] == "ready",
                (b["spent_units"], cost, g["spent_units"], g["state"]))
        exp = cs_first(S.expected_from_log(log, d), g["researched_at"])
        score_all(r, f"B-07 budget {budget} (oracle from what the build obtained; originals not fetched -> host)",
                  g, d, exp, log)
    token = fresh(svc, mock, PC)
    rr = post_batch(svc, token, {"domains": list(DOMS), "budget_units": 23})
    b = wait_batch(svc, token, rr.json()["batch_id"])
    time.sleep(0.3)
    cost = sum(c.get("cost", 0) for c in mock.log())
    ds = [get(svc, token, f"/dossiers/{d}")[1] for d in DOMS]
    r.check("B-07 five concurrent builds, budget 23: never exceeded, log = batch = sum dossiers, all ready",
            b["spent_units"] == cost == sum(x["spent_units"] for x in ds) and cost <= 23 and all(x["state"] == "ready" for x in ds),
            (b["spent_units"], cost, [x["spent_units"] for x in ds], [x["state"] for x in ds]))
    ok = [x for x in mock.log() if x["method"] == "search" and x.get("status") == 200]
    r.check("B-07 every build of the batch made its domain search (D-91 set-aside)",
            all(sum(1 for c in ok if c.get("query") == d) == 1 for d in DOMS), [c.get("query") for c in ok])


def b08(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    mock.fault("nimble", ["search"], "delay", 3)
    rr = post_batch(svc, token, {"domains": ["ember-quay.test"], "budget_units": 100})
    bid = rr.json()["batch_id"]
    time.sleep(1.0)
    st, b = get(svc, token, f"/batches/{bid}")
    r.check("B-08 GET while the build runs: state running, dossier building", st == 200 and b.get("state") == "running"
            and b["dossiers"][0]["state"] == "building", b)
    mock.fault("nimble", ["search"], "none")
    b = wait_batch(svc, token, bid)
    r.check("B-08 then done with the dossier ready", b["state"] == "done" and b["dossiers"][0]["state"] == "ready", b)


def b09(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    rr = post_batch(svc, token, {"domains": ["nobody-nine.test"], "budget_units": 1})
    bid = rr.json()["batch_id"]
    t2 = svc.login("two@example.com")
    for label, tok, path in (("another user's batch", t2, f"/batches/{bid}"), ("unknown id", token, "/batches/b_999"),
                             ("malformed id", token, "/batches/zzz")):
        rr = svc.req("GET", path, token=tok)
        r.check(f"B-09 {label} -> 404 not_found", err(rr) == (404, "not_found"), err(rr))
    rr = svc.req("GET", f"/batches/{bid}")
    r.check("B-09 GET without a token -> 401", rr.status_code == 401, rr.status_code)
    wait_batch(svc, token, bid)


def b10(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    d = "lumen-orchard.test"
    res = {}

    def go(name, fn):
        res[name] = fn()
    th = [threading.Thread(target=go, args=("b1", lambda: post_batch(svc, token, {"domains": [d], "budget_units": 200}))),
          threading.Thread(target=go, args=("b2", lambda: post_batch(svc, token, {"domains": [d, "velvet-anchor.test"], "budget_units": 200}))),
          threading.Thread(target=go, args=("p", lambda: svc.create(token, d)))]
    [t.start() for t in th]
    [t.join() for t in th]
    r.check("B-10 concurrent batches and POST /dossiers on one new domain all accepted",
            all(x.status_code in (200, 202) for x in res.values()), {kk: x.status_code for kk, x in res.items()})
    for name in ("b1", "b2"):
        wait_batch(svc, token, res[name].json()["batch_id"])
    svc.wait(token, d)
    time.sleep(0.3)
    log = mock.log()
    n = sum(1 for c in log if c["method"] == "search" and c.get("status") == 200 and c.get("query") == d)
    r.check("B-10 one dossier, one build for the contested domain (one domain search)", n == 1, n)
    b1 = get(svc, token, f"/batches/{res['b1'].json()['batch_id']}")[1]
    b2 = get(svc, token, f"/batches/{res['b2'].json()['batch_id']}")[1]
    cost = sum(c.get("cost", 0) for c in log)
    gl = get(svc, token, f"/dossiers/{d}")[1]
    gv = get(svc, token, "/dossiers/velvet-anchor.test")[1]
    r.check("B-10 units counted once: batches' spent + a non-batch build's = log total",
            cost == gl["spent_units"] + gv["spent_units"] and b1["spent_units"] + b2["spent_units"] in
            (gv["spent_units"], gv["spent_units"] + gl["spent_units"]), (cost, b1["spent_units"], b2["spent_units"], gl["spent_units"], gv["spent_units"]))


def b11(r: Res, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, PC)
    rr = post_batch(svc, token, {"domains": ["nobody-eleven.test"], "budget_units": 1})
    wait_batch(svc, token, rr.json()["batch_id"])
    token = fresh(svc, mock)
    rr = svc.req("GET", "/batches/b_1", token=token)
    r.check("B-11 reset clears batches (b_1 -> 404)", rr.status_code == 404, rr.status_code)
    rr = post_batch(svc, token, {"domains": ["nobody-eleven.test"], "budget_units": 1})
    r.check("B-11 counter restarts at b_1 after reset", rr.json().get("batch_id") == "b_1", rr.text[:200])
    wait_batch(svc, token, "b_1")


# ---------------------------------------------------------------- provider failure

FDOM = "ferncliff-foods.test"   # canonical copies, lookalike, filing


def expected_reachable(corpus, d, research=True):
    if research:
        return expected4(corpus, d, 0)
    keep = EV.evidence_urls
    EV.evidence_urls = lambda c, dd, e: (keep(c, dd, e)[0], [])
    try:
        return expected4(corpus, d, 0)
    finally:
        EV.evidence_urls = keep


BASELINE: dict = {}


def _baseline(svc, mock, d):
    """The same first build with no faults (same clock), for comparison."""
    if d not in BASELINE:
        token = fresh(svc, mock)
        BASELINE[d] = build(svc, token, d, True)
    return BASELINE[d]


def _strip(fields):
    return {f: {kk: v for kk, v in fd.items() if kk not in ("learned_at",)} for f, fd in fields.items()}


def _fail_case(r, label, faults, research=True, doms=(FDOM, "larkspur-health.test"), mode="error"):
    svc, mock = Svc(), Mock()
    corpus = load_corpus(SAMPLE)
    mock_corpus(SAMPLE)
    for d in doms:
        base = _baseline(svc, mock, d)
        token = fresh(svc, mock)
        set_faults(mock, faults, mode)
        t0 = time.monotonic()
        g = build(svc, token, d, True)
        secs = time.monotonic() - t0
        time.sleep(0.3)
        log = mock.log()
        refused = [c for c in log if c.get("status") in (429, 500)]
        r.check(f"{label} {d}: ready ({len(refused)} refused calls), spent = log cost, refusals cost 0",
                g["state"] == "ready" and g["spent_units"] == sum(c.get("cost", 0) for c in log)
                and all(c.get("cost", 0) == 0 for c in refused), (g["state"], g["spent_units"], round(secs, 1)))
        exp = cs_first(expected_reachable(corpus, d, research), g["researched_at"])
        vs = {f: (g["fields"][f]["status"], g["fields"][f]["value"], exp[f]["status"], exp[f]["value"]) for f in FIELDS8
              if (g["fields"][f]["status"], O.value_key(f, g["fields"][f]["value"])) != (exp[f]["status"], O.value_key(f, exp[f]["value"]))}
        r.check(f"{label} {d}: every field's status and value as the reachable evidence supports (F-82)", not vs, vs)
        if research:
            same = _strip(g["fields"]) == _strip(base["fields"])
            r.check(f"{label} {d}: fields identical to the fault-free build (faulted provider not needed)", same,
                    [f for f in FIELDS8 if _strip(g["fields"])[f] != _strip(base["fields"])[f]])
        sc = S.score_dossier4(g, d, exp, S.browser_index(log))
        r.check(f"{label} {d}: info, strict oracle score (candidate completeness is the cost metric's concern)", True,
                {f: v["why"][:2] for f, v in sc.items() if not v["correct"]})
        cost, issues = S.build_checks4(log, d)
        r.check(f"{label} {d}: build checks", not [i for i in issues if "tavily" not in i], issues)


def e01(r, out):
    _fail_case(r, "E-01 tavily down", [("tavily", ["search", "extract"])])


def e02(r, out):
    _fail_case(r, "E-02 kernel down", [("kernel", ["session"])])


def e03(r, out):
    _fail_case(r, "E-03 browserbase down", [("browserbase", ["session", "browse"])])


def e04(r, out):
    _fail_case(r, "E-04 every research run refused", [("nimble", ["research"])], research=False)


def e05(r, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, SAMPLE)
    set_faults(mock, ALL_DOWN, "error")
    t0 = time.monotonic()
    rr = svc.create(token, FDOM)
    g, _ = svc.wait(token, FDOM)
    secs = time.monotonic() - t0
    log = mock.log()
    r.check("E-05 every call to every provider refused: failed within 10 s, spent 0", g["state"] == "failed"
            and secs <= 10.5 and g["spent_units"] == 0 and sum(c.get("cost", 0) for c in log) == 0,
            (rr.status_code, g["state"], round(secs, 1), g["spent_units"]))
    set_faults(mock, ALL_DOWN, "none")
    g0 = build(svc, token, FDOM, False)
    st, h0 = get(svc, token, f"/dossiers/{FDOM}/history")
    set_faults(mock, ALL_DOWN, "rate_limit")
    t0 = time.monotonic()
    svc.req("POST", f"/dossiers/{FDOM}/refresh", token=token, key=k())
    g1, _ = svc.wait(token, FDOM)
    secs = time.monotonic() - t0
    set_faults(mock, ALL_DOWN, "none")
    st, h1 = get(svc, token, f"/dossiers/{FDOM}/history")
    log = mock.log()
    n429 = sum(1 for c in log if c.get("status") == 429)
    r.check("E-05 refresh with every provider answering 429 (429,429,429 then normal): terminal; if failed, fields and "
            "history kept (D-44: 429 waiting is outside the time allowance)",
            g1["state"] == "ready" or (g1["state"] == "failed" and g1["fields"] == g0["fields"] and h1 == h0),
            (g1["state"], round(secs, 1), n429))
    r.check(f"E-05 info: refresh under permanent rate_limit took {secs:.1f} s with {n429} refusals", True)


def e06(r, out):
    """Originals unobtainable (Nimble extracts refused): origins fall back to the host; scored on what was read."""
    svc, mock = Svc(), Mock()
    for d in (FDOM, "larkspur-health.test"):
        token = fresh(svc, mock, SAMPLE)
        mock.fault("nimble", ["extract"], "error")
        g = build(svc, token, d, True)
        time.sleep(0.3)
        log = mock.log()
        r.check(f"E-06 {d}: nimble extracts refused -> ready, spent = log", g["state"] == "ready"
                and g["spent_units"] == sum(c.get("cost", 0) for c in log), (g["state"], g["spent_units"]))
        score_all(r, "E-06 (oracle from obtained pages and originals)", g, d,
                  cs_first(S.expected_from_log(log, d), g["researched_at"]), log)


def e07(r, out):
    svc, mock = Svc(), Mock()
    corpus = load_corpus(SAMPLE)
    for label, faults, mode in (("throttle on searches and extracts", [("nimble", ["search", "extract"]), ("kernel", ["session"])], "throttle"),
                                ("rate_limit on research", [("nimble", ["research"])], "rate_limit")):
        token = fresh(svc, mock, SAMPLE)
        set_faults(mock, faults, mode)
        g = build(svc, token, FDOM, True)
        time.sleep(0.3)
        log = mock.log()
        refused = [c for c in log if c.get("status") == 429]
        r.check(f"E-07 {label}: ready, {len(refused)} refusals at cost 0, spent = log cost",
                g["state"] == "ready" and refused and all(c.get("cost", 0) == 0 for c in refused)
                and g["spent_units"] == sum(c.get("cost", 0) for c in log), (g["state"], len(refused), g["spent_units"]))
        score_all(r, f"E-07 {label}", g, FDOM, cs_first(expected4(corpus, FDOM, 0), g["researched_at"]), log)


def e08(r, out):
    svc, mock = Svc(), Mock()
    token = fresh(svc, mock, SAMPLE)
    corpus = load_corpus(SAMPLE)
    set_faults(mock, [("tavily", ["search", "extract"]), ("browserbase", ["session", "browse"]), ("nimble", ["research"])], "error")
    doms = [FDOM, "larkspur-health.test"]
    rr = post_batch(svc, token, {"domains": doms, "budget_units": 160})
    b = wait_batch(svc, token, rr.json()["batch_id"])
    time.sleep(0.3)
    log = mock.log()
    cost = sum(c.get("cost", 0) for c in log)
    ds = {d: get(svc, token, f"/dossiers/{d}")[1] for d in doms}
    r.check("E-08 batch under provider failure: spent = log = sum dossiers <= budget", b["spent_units"] == cost
            == sum(x["spent_units"] for x in ds.values()) and cost <= 160, (b["spent_units"], cost))
    for d in doms:
        score_all(r, "E-08 batch, research down", ds[d], d, cs_first(expected_reachable(corpus, d, False), ds[d]["researched_at"]), log)


# ---------------------------------------------------------------- upgrades

def _export(s):
    rr = s.req("GET", "/_test/export")
    assert rr.status_code == 200, rr.text[:300]
    return rr.json()


def _builds_from_snaps(snaps):
    out = []
    for d in snaps:
        outs = {}
        for f in FIELDS8:
            fd = d["fields"].get(f) or {"value": None, "candidates": []}
            o = {"value": fd.get("value"), "true_from": fd.get("true_from"),
                 "candidates": [dict(c, field=f) for c in fd.get("candidates") or []]}
            o["member_true_from"] = S._as_outcome(f, fd).get("member_true_from", {})
            outs[f] = o
        out.append((d.get("researched_at"), outs))
    return out


def _upgrade(r: Res, out, label, which, folder, port, stage):
    subprocess.run(["sh", ENV, which, folder], check=True, stdout=subprocess.DEVNULL)
    old, s4, mock = Svc(f"http://127.0.0.1:{port}"), Svc(), Mock()
    mock_corpus(SAMPLE)
    mock.reset(0)
    T0 = "2026-03-01T09:00:00+00:00"
    old.reset(fixture(USERS, now=T0))
    t_old = old.login()
    doms = ["ferncliff-foods.test", "larkspur-health.test"]
    keys, olds = {}, {d: [] for d in doms}
    for dmn in doms:
        kk = k()
        rr = old.create(t_old, dmn, key=kk)
        keys[dmn] = (kk, rr.status_code, rr.json())
        olds[dmn].append(old.wait(t_old, dmn)[0])
    if stage == 3:   # a second build so the export keeps two builds per dossier
        epoch(mock, 1)
        clock(old, "2026-03-02T09:00:00+00:00")
        for dmn in doms:
            old.req("POST", f"/dossiers/{dmn}/refresh", token=t_old, key=k())
            olds[dmn].append(old.wait(t_old, dmn)[0])
        epoch(mock, 0)
    mock.fault("nimble", ["search", "extract", "research"], "error")
    old.create(t_old, "never-ready.test")
    nr_ra = old.wait(t_old, "never-ready.test")[0].get("researched_at")
    mock.fault("nimble", ["search", "extract", "research"], "none")
    old_hist = {d: get(old, t_old, f"/dossiers/{d}/history")[1] for d in doms} if stage == 3 else {}
    old_feed = get(old, t_old, "/changes?limit=200")[1] if stage == 3 else {"changes": []}
    old_vals = {}
    if stage == 3:
        for dmn in doms:
            for b in olds[dmn]:
                for day in ("2024-01-01", "2025-06-01", "2026-02-01"):
                    old_vals[(dmn, b["researched_at"], day)] = get(old, t_old, f"/dossiers/{dmn}/values?true_at={day}&as_of={q(b['researched_at'])}")
    exp = _export(old)
    dump(os.path.join(out, f"{label.split()[0]}-export.json"), exp)
    s4.reset(fixture(USERS, now="2026-03-05T09:00:00+00:00"))
    rr = s4.req("POST", "/_test/import", json_body=exp)
    r.check(f"{label} real export imports (204)", rr.status_code == 204, (rr.status_code, rr.text[:300]))
    r.check(f"{label} old service token still valid", s4.req("GET", "/dossiers", token=t_old).status_code == 200)
    imported = {}
    for dmn in doms:
        o = olds[dmn][-1]
        st, n = get(s4, t_old, f"/dossiers/{dmn}")
        imported[dmn] = n
        why = []
        if st != 200 or list(n.get("fields", {})) != list(FIELDS8):
            why.append(("shape", st, list(n.get("fields", {})) if isinstance(n, dict) else n))
        else:
            olf = list(o["fields"])
            for f in olf:
                if n["fields"][f].get("value") != o["fields"][f].get("value"):
                    why.append((f, "value", n["fields"][f].get("value"), o["fields"][f].get("value")))
            for f in FIELDS8:
                fd = n["fields"][f]
                if set(fd) != S.FIELD_KEYS4:
                    why.append((f, "keys", sorted(fd)))
                for c in fd.get("candidates") or []:
                    if c.get("origin") != O.host_of(c.get("url") or ""):
                        why.append((f, "imported candidate origin != host", c.get("url"), c.get("origin")))
                sel = fd.get("value")
                if f in SIX:
                    want = sorted({O.host_of(c["url"]) for c in fd.get("candidates") or [] if c.get("value") == sel}) if sel is not None else []
                    if fd.get("origins") != want or fd.get("corroborated") is not (len(want) >= 2):
                        why.append((f, "origins/corroborated", fd.get("origins"), want))
            inv = n["fields"]["investors"]
            if inv.get("value") is not None or inv.get("status") != "unknown" or inv.get("candidates") or inv.get("origins") != [] \
                    or inv.get("corroborated") is not False or inv.get("corroborated_since") is not None:
                why.append(("investors not unknown", inv))
            if n.get("spent_units") != o.get("spent_units"):
                why.append(("spent_units", n.get("spent_units"), o.get("spent_units")))
        r.check(f"{label} {dmn} imported values kept, origins = URL hosts, investors unknown", not why, why[:6])
        builds = _builds_from_snaps(olds[dmn] if stage < 3 else [get(s4, t_old, f"/dossiers/{dmn}?as_of={q(b['researched_at'])}")[1] for b in olds[dmn]])
        if stage < 3:
            builds = [(o.get("researched_at"), _builds_from_snaps([n])[0][1])]
        want_cs = O.corroborated_since_series(builds)[-1]
        got_cs = {f: n["fields"][f].get("corroborated_since") for f in FIELDS8} if st == 200 else None
        r.check(f"{label} {dmn} corroborated_since from the imported build(s) (gathered at their times)", got_cs == want_cs,
                {"got": got_cs, "want": want_cs})
        st, h = get(s4, t_old, f"/dossiers/{dmn}/history")
        if stage == 3:
            oh = old_hist[dmn]
            ok = st == 200 and all(h["fields"][f] == oh["fields"][f] for f in oh["fields"]) and h["fields"].get("investors") == []
        else:
            ok = st == 200 and h["fields"].get("investors") == [] and list(h["fields"]) == list(FIELDS8)
        r.check(f"{label} {dmn} history preserved, investors has no entry", ok, (st, str(h)[:300]))
        if stage == 3:
            bad = []
            for b in olds[dmn]:
                st, a = get(s4, t_old, f"/dossiers/{dmn}?as_of={q(b['researched_at'])}")
                if st != 200 or any(a["fields"][f]["value"] != b["fields"][f]["value"] for f in b["fields"]) \
                        or a["fields"]["investors"]["status"] != "unknown" or "origins" not in a["fields"]["ceo"]:
                    bad.append(("as_of", b["researched_at"], st))
            for (dd, at, day), (st0, v0) in old_vals.items():
                if dd != dmn:
                    continue
                st, v = get(s4, t_old, f"/dossiers/{dmn}/values?true_at={day}&as_of={q(at)}")
                if st != st0 or (st == 200 and (any(v["fields"][f]["value"] != v0["fields"][f]["value"]
                                                    or v["fields"][f]["citations"] != v0["fields"][f]["citations"] for f in v0["fields"])
                                                or v["fields"]["investors"]["value"] is not None
                                                or "corroborated" not in v["fields"]["ceo"])):
                    bad.append(("values", at, day, st, st0))
            r.check(f"{label} {dmn} kept builds: as_of and /values answer as stage 3 did, with the new keys, investors unknown",
                    not bad, bad[:4])
        kk, code, body = keys[dmn]
        n0 = len(mock.log())
        rr = s4.req("POST", "/dossiers", token=t_old, key=kk, json_body={"domain": dmn})
        time.sleep(0.4)
        r.check(f"{label} {dmn} completed idempotent request replays the original response",
                rr.status_code == 200 and rr.json() == body and len(mock.log()) == n0, (rr.status_code, rr.text[:200]))
    st, f = get(s4, t_old, "/changes?limit=200")
    r.check(f"{label} feed preserved", st == 200 and [
        {kk: c.get(kk) for kk in ("seq", "domain", "field", "type", "from", "to")} for c in f.get("changes", [])] == [
        {kk: c.get(kk) for kk in ("seq", "domain", "field", "type", "from", "to")} for c in old_feed.get("changes", [])], (st, str(f)[:300]))
    corpus = load_corpus(SAMPLE)
    epoch(mock, 1)
    clock(s4, "2026-03-06T09:00:00+00:00")
    n0 = len(mock.log())
    for dmn in doms:
        prev = imported[dmn]
        nd = build(s4, t_old, dmn, False)
        log = mock.log()
        expn = expected4(corpus, dmn, 1)
        prior = _builds_from_snaps([prev]) if stage < 3 else _builds_from_snaps(
            [get(s4, t_old, f"/dossiers/{dmn}?as_of={q(b['researched_at'])}")[1] for b in olds[dmn]])
        cs = O.corroborated_since_series(prior + [(nd["researched_at"], expn)])[-1]
        for fl in FIELDS8:
            expn[fl]["corroborated_since"] = cs[fl]
        score_all(r, f"{label} first build after import", nd, dmn, expn, log)
        st, f = get(s4, t_old, "/changes?limit=200")
        inv = [c for c in f.get("changes", []) if c["domain"] == dmn and c["field"] == "investors"]
        want = [("change", None)] if nd["fields"]["investors"]["value"] is not None else []
        r.check(f"{label} {dmn} investors' first value after import is a change entry",
                [(c["type"], c["from"]) for c in inv] == want, inv)
    nr = build(s4, t_old, "never-ready.test", False)
    st, h = get(s4, t_old, "/dossiers/never-ready.test/history")
    types = {fl: [e["type"] for e in h["fields"][fl]] for fl in FIELDS8} if st == 200 else st
    first = "initial"  # its first build that completes ready (old researched_at: see note)
    r.check(f"{label} note: failed-only dossier researched_at in the old service = {nr_ra}", True)
    want = {fl: ([first] if nr["fields"][fl]["value"] is not None else []) for fl in FIELDS8}
    r.check(f"{label} failed-only dossier's first ready build after import gives {first} entries", types == want, (types, want))
    subprocess.run(["docker", "rm", "-f", f"dossier-dark-factory-reviewer-{which}"], check=False, stdout=subprocess.DEVNULL)


def x01(r, out):
    _upgrade(r, out, "X-01 stage-1", "svc1", os.path.join(REPO, "stage-1"), 28001, 1)


def x02(r, out):
    _upgrade(r, out, "X-02 stage-2", "svc2", os.path.join(REPO, "stage-2"), 28002, 2)


def x03(r, out):
    _upgrade(r, out, "X-03 stage-3", "svc3", os.path.join(REPO, "stage-3"), 28003, 3)


def reads4(svc, token, doms, times, batches=()):
    res = {"list": get(svc, token, "/dossiers"), "feed": get(svc, token, "/changes?limit=200")}
    for b in batches:
        res[b] = get(svc, token, f"/batches/{b}")
    for d in doms:
        res[d] = get(svc, token, f"/dossiers/{d}")
        res[d + "/history"] = get(svc, token, f"/dossiers/{d}/history")
        for t in times:
            res[f"{d}@{t}"] = get(svc, token, f"/dossiers/{d}?as_of={q(t)}")
            for day in ("2021-03-01", "2024-03-03", "2025-07-01"):
                res[f"{d}/values@{t}/{day}"] = get(svc, token, f"/dossiers/{d}/values?true_at={day}&as_of={q(t)}")
    return res


def x04(r: Res, out):
    need_pc(r, out)
    svc, mock = Svc(), Mock()
    token = STATE["token"]
    rr = post_batch(svc, token, {"domains": ["nobody-x4.test", "cobalt-meadow.test"], "budget_units": 3})
    bid = rr.json()["batch_id"]
    wait_batch(svc, token, bid)
    times = [T(e) for e in EPOCHS]
    before = reads4(svc, token, DOMS + ("nobody-x4.test",), times, (bid,))
    exp = _export(svc)
    dump(os.path.join(out, "x04-export.json"), exp)
    r.check("X-04 export format_version 1, state schema 4", exp.get("format_version") == 1
            and (exp.get("state") or {}).get("schema") == 4, (exp.get("format_version"), (exp.get("state") or {}).get("schema")))
    svc.reset(fixture(USERS, now="2026-01-01T00:00:00+00:00"))
    rr = svc.req("POST", "/_test/import", json_body=exp)
    r.check("X-04 stage-4 export imports into a reset service (204)", rr.status_code == 204, (rr.status_code, rr.text[:300]))
    after = reads4(svc, token, DOMS + ("nobody-x4.test",), times, (bid,))
    diff = [kk for kk in before if before[kk] != after[kk]]
    r.check("X-04 round trip: GET, as_of, /values, /history, /changes, list and the batch identical", not diff,
            {kk: (str(before[kk])[:200], str(after[kk])[:200]) for kk in diff[:4]})
    rr = post_batch(svc, token, {"domains": ["nobody-x4b.test"], "budget_units": 1})
    n = int(bid.split("_")[1])
    r.check("X-04 batch ids continue after the import (no reuse)", rr.json().get("batch_id") == f"b_{n + 1}", rr.text[:200])
    wait_batch(svc, token, rr.json()["batch_id"])
    clock(svc, T(10))
    epoch(mock, 4)
    g = build(svc, token, "ember-quay.test", False)
    r.check("X-04 corroborated_since survives the round trip (next build keeps T4 for ceo, T2 for executives)",
            g["fields"]["ceo"].get("corroborated_since") == T(4) and g["fields"]["executives"].get("corroborated_since") == T(2),
            (g["fields"]["ceo"].get("corroborated_since"), g["fields"]["executives"].get("corroborated_since")))
    base = reads4(svc, token, ("ember-quay.test",), [T(3)])
    for label, mut in (("schema 99", lambda e: e["state"].__setitem__("schema", 99)),
                       ("format_version 2", lambda e: e.__setitem__("format_version", 2)),
                       ("state not an object", lambda e: e.__setitem__("state", []))):
        e = json.loads(json.dumps(exp))
        mut(e)
        rr = svc.req("POST", "/_test/import", json_body=e)
        now = reads4(svc, token, ("ember-quay.test",), [T(3)])
        r.check(f"X-04 invalid import ({label}) -> 422, state unchanged", rr.status_code == 422 and now == base,
                (rr.status_code, rr.text[:200]))


PROBES = {"PC": p_pc, "P-43": p43, "P-46": p46, "P-47": p47, "P-50": p50, "X-04": x04,
          "B-01": b01, "B-02": b02, "B-03": b03, "B-04": b04, "B-05": b05, "B-06": b06, "B-07": b07,
          "B-08": b08, "B-09": b09, "B-10": b10, "B-11": b11,
          "E-01": e01, "E-02": e02, "E-03": e03, "E-04": e04, "E-05": e05, "E-06": e06, "E-07": e07, "E-08": e08,
          "X-01": x01, "X-02": x02, "X-03": x03}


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
    dump(os.path.join(out, "probes4.json"), r.rows)
    fails = [x for x in r.rows if not x["ok"]]
    print(f"{len(r.rows) - len(fails)} pass, {len(fails)} fail; 5xx seen: {len(FIVEXX)} {FIVEXX[:5]}")


if __name__ == "__main__":
    main()
