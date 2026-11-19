"""Reviewer's stage-2 API probes (ledger rows S-xx). Preconditions: env.sh up <stage-2 dir>
[corpus]; probes that need another corpus restart the mock themselves through env.sh.

Usage: probes2.py <out-dir> [Q-names ...]     (default: all)
Each probe prints PASS/FAIL lines; results go to <out-dir>/probes2.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
# stage-2 modules first: review/stage-1/probes also has a workload.py
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-1", "probes"))
sys.path.insert(0, os.path.join(HERE, "..", "oracle"))
sys.path.insert(0, HERE)
import httpx  # noqa: E402
from client import FIVEXX, MOCK, Mock, Svc, dump, fixture  # noqa: E402
from evidence2 import expected, load_corpus  # noqa: E402
from score2 import browser_index, score_dossier  # noqa: E402
import workload  # noqa: E402

PROBE_CORPUS = os.path.join(HERE, "corpus-probe")
SAMPLE = workload.DEFAULT_CORPUS
ENV = os.path.join(HERE, "env.sh")
STAGE1 = os.path.join(HERE, "..", "..", "..", "stage-1")
FIELDS = ("legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total")


class Res:
    def __init__(self):
        self.rows = []

    def check(self, name, ok, detail=""):
        self.rows.append({"probe": name, "ok": bool(ok), "detail": str(detail)[:2000]})
        print(f"{'PASS' if ok else 'FAIL'} {name} {detail if not ok or detail else ''}"[:2500])
        return ok


def k():
    return uuid.uuid4().hex


def mock_corpus(path):
    subprocess.run(["sh", ENV, "mock", path], check=True)


def strip_times(fields):
    return json.dumps(fields, sort_keys=True)


# ---------------------------------------------------------------- Q-01..Q-05, Q-07: probe corpus

def q_corpus(r: Res, out):
    """Header edges, rule ties, browser-only text, research-cited pages, > 10 pages (epoch 0),
    then transitions in epochs 1 and 2 by refresh."""
    mock_corpus(PROBE_CORPUS)
    try:
        _q_corpus(r, out)
    finally:
        mock_corpus(SAMPLE)


def _q_corpus(r: Res, out):
    svc, mock = Svc(), Mock()
    corpus = load_corpus(PROBE_CORPUS)
    doms = sorted(corpus)
    res = workload.run(os.path.join(out, "corpus-e0"), PROBE_CORPUS, 0, quiet=True)
    _report_fields(r, "Q-01..05 epoch 0", res)
    token = svc.login()
    for ep in (1, 2):
        mock.c.post("/_mock/epoch", json={"epoch": ep}).raise_for_status()
        before = len(mock.log())
        per = []
        for d in doms:
            rr = svc.req("POST", f"/dossiers/{d}/refresh", token=token, key=k())
            r.check(f"Q-07 refresh {d} e{ep} 202", rr.status_code == 202, rr.status_code)
            dd, _ = svc.wait(token, d)
            per.append((d, dd))
        idx = browser_index(mock.log()[before:])
        for d, dd in per:
            sc = score_dossier(dd, d, expected(corpus, d, ep), idx)
            bad = {f: v["why"] for f, v in sc.items() if not v["correct"]}
            r.check(f"Q-07 epoch {ep} {d} fields equal oracle", not bad, bad)
    dump(os.path.join(out, "corpus-epochs.json"), per)


def _report_fields(r, label, res):
    for p in res["per_domain"]:
        bad = {f: v["why"] for f, v in p["fields"].items() if not v["correct"]}
        r.check(f"{label} {p['domain']} {p['correct']}/6", not bad and not p["build_issues"],
                {"fields": bad, "build": p["build_issues"]})


# ---------------------------------------------------------------- Q-06 determinism, Q-08 list

def q06(r: Res, out):
    svc, mock = Svc(), Mock()
    mock.reset(0)
    svc.reset()
    t = svc.login()
    d = sorted(load_corpus(SAMPLE))[0]
    svc.create(t, d)
    first, _ = svc.wait(t, d)
    for i in range(2):
        svc.req("POST", f"/dossiers/{d}/refresh", token=t, key=k())
        again, _ = svc.wait(t, d)
        r.check(f"Q-06 refresh {i + 1} same fields", strip_times(again["fields"]) == strip_times(first["fields"]))


def q08(r: Res, out):
    """GET /dossiers legal_name is the selected value, also when contested."""
    svc = Svc()
    t = svc.login()
    lst = svc.req("GET", "/dossiers?limit=200", token=t).json()
    for item in lst.get("dossiers") or lst.get("items") or []:
        dd = svc.req("GET", f"/dossiers/{item['domain']}", token=t).json()
        r.check(f"Q-08 list legal_name {item['domain']}",
                item.get("legal_name") == dd["fields"]["legal_name"]["value"],
                (item.get("legal_name"), dd["fields"]["legal_name"]["value"]))


# ---------------------------------------------------------------- Q-10/11 sessions

def q10(r: Res, out):
    """Hold 4 Kernel sessions open on the mock (the provider cap), then build: must end ready,
    fields correct via the fallback, within the time bound."""
    svc, mock = Svc(), Mock()
    mock.reset(0)
    svc.reset()
    t = svc.login()
    corpus = load_corpus(SAMPLE)
    held = []
    for _ in range(4):
        rr = httpx.post(f"{MOCK}/kernel/browsers", json={}, headers={"Authorization": "Bearer x"}, timeout=30)
        held.append(rr.json().get("session_id") if rr.status_code == 200 else None)
    r.check("Q-10 reviewer holds 4 kernel sessions", all(held), held)
    d = sorted(corpus)[1]
    t0 = time.monotonic()
    svc.create(t, d)
    dd, _ = svc.wait(t, d)
    wall = time.monotonic() - t0
    log = mock.log()
    sc = score_dossier(dd, d, expected(corpus, d, 0), browser_index(log))
    bad = {f: v["why"] for f, v in sc.items() if not v["correct"]}
    opens429 = sum(1 for c in log if c["method"] == "session" and c.get("status") == 429)
    r.check("Q-10 build at session cap ready and correct", dd["state"] == "ready" and not bad,
            {"state": dd["state"], "bad": bad, "wall": round(wall, 2), "session_429": opens429})
    r.check("Q-10 wall <= 10 s + 429 waits", wall <= 10 + 1.1 * opens429, round(wall, 2))
    for s in held:
        if s:
            httpx.delete(f"{MOCK}/kernel/browsers/{s}", timeout=10)
    # Q-11: mock reset ends every session the service's pool holds; next build must still work
    mock.reset(0)
    d2 = sorted(corpus)[2]
    svc.create(t, d2)
    dd2, wall2 = svc.wait(t, d2)
    sc = score_dossier(dd2, d2, expected(corpus, d2, 0), browser_index(mock.log()))
    bad = {f: v["why"] for f, v in sc.items() if not v["correct"]}
    r.check("Q-11 build after sessions vanished ready and correct", dd2["state"] == "ready" and not bad,
            {"bad": bad, "wall": round(wall2, 2)})
    # more than 4 concurrent builds must never exceed the cap or fail
    mock.reset(0)
    rest = sorted(corpus)[3:9]
    ths = [threading.Thread(target=svc.create, args=(t, d)) for d in rest]
    [x.start() for x in ths]
    [x.join() for x in ths]
    states = [svc.wait(t, d)[0]["state"] for d in rest]
    opens = [c for c in mock.log() if c["provider"] == "kernel" and c["method"] == "session"]
    r.check("Q-11b 6 concurrent builds ready", all(s == "ready" for s in states), states)
    r.check("Q-11b no kernel open answered 429/500 (pool <= cap)",
            all(c.get("status") == 200 for c in opens), [c.get("status") for c in opens])


# ---------------------------------------------------------------- Q-12/13 rate limits, delays

def _fault_build(r, label, faults, domain_idx, bound_extra_per_429=1.1, weather=False):
    svc, mock = Svc(), Mock()
    mock.reset(0)
    svc.reset()
    t = svc.login()
    corpus = load_corpus(SAMPLE)
    for prov, methods, mode, secs in faults:
        mock.fault(prov, methods, mode, secs)
    if weather:
        mock.weather(True)
    d = sorted(corpus)[domain_idx]
    t0 = time.monotonic()
    rr = svc.create(t, d)
    dd, _ = svc.wait(t, d)
    wall = time.monotonic() - t0
    log = mock.log()
    n429 = sum(1 for c in log if c.get("status") == 429)
    cost = sum(c.get("cost", 0) for c in log)
    sc = score_dossier(dd, d, expected(corpus, d, 0), browser_index(log))
    bad = {f: v["why"] for f, v in sc.items() if not v["correct"]}
    r.check(f"{label} ready, fields equal fault-free oracle", rr.status_code == 202 and dd["state"] == "ready" and not bad,
            {"state": dd["state"], "bad": bad})
    r.check(f"{label} spent_units == log", dd["spent_units"] == cost, (dd["spent_units"], cost))
    r.check(f"{label} no 5xx to the client", not FIVEXX, FIVEXX[-3:])
    return wall, n429, log


def q12(r: Res, out):
    faults = [("nimble", ["search", "extract", "research"], "rate_limit", None),
              ("kernel", ["session"], "rate_limit", None)]
    wall, n429, log = _fault_build(r, "Q-12 permanent rate_limit", faults, 3)
    # retries are at least 1 s apart per call; serial chains of three 429s add >= 3 s each
    r.check("Q-12 wall time (report)", True, {"wall": round(wall, 2), "n429": n429})
    r.check("Q-12 wall minus 429 waits <= 10 s", wall - 1.1 * _max_chains(log) <= 10.5,
            {"wall": round(wall, 2), "chains": _max_chains(log)})
    wall, n429, _ = _fault_build(r, "Q-12b throttle", [("nimble", ["search", "extract", "research"], "throttle", None)], 4)
    r.check("Q-12b wall (report)", True, {"wall": round(wall, 2), "n429": n429})
    wall, n429, _ = _fault_build(r, "Q-12c weather", [], 5, weather=True)
    r.check("Q-12c wall (report)", wall < 20, {"wall": round(wall, 2), "n429": n429})


def _max_chains(log):
    """Upper bound of the 429 waiting a build had to do: per method, the longest run of 429s
    for one call (same provider, method, query, urls), summed over methods (phases may be
    sequential)."""
    per = {}
    for c in log:
        if c.get("status") == 429:
            key = (c["provider"], c["method"], c.get("query"), tuple(c.get("urls") or []))
            per[key] = per.get(key, 0) + 1
    by_method = {}
    for (prov, meth, _, _), n in per.items():
        by_method[(prov, meth)] = max(by_method.get((prov, meth), 0), n)
    return sum(by_method.values())


def q13(r: Res, out):
    faults = [("nimble", ["search", "extract", "research"], "delay", 2),
              ("kernel", ["session"], "delay", 2)]
    wall, _, _ = _fault_build(r, "Q-13 delay 2 s", faults, 6)
    r.check("Q-13 build ends within 10 s under a 2 s delay", wall <= 10.5, round(wall, 2))


# ---------------------------------------------------------------- Q-15 dead Kernel (D-58 (1))

def q15(r: Res, out):
    """Kernel vars set, every Kernel open fails: builds hand over to render without losing time,
    and the process does not re-probe Kernel more than once a minute."""
    svc, mock = Svc(), Mock()
    mock.reset(0)
    svc.reset()
    t = svc.login()
    mock.fault("kernel", ["session"], "error")
    corpus = load_corpus(SAMPLE)
    doms = sorted(corpus)[:4]
    walls = []
    for d in doms:
        t0 = time.monotonic()
        svc.create(t, d)
        dd, _ = svc.wait(t, d)
        walls.append(round(time.monotonic() - t0, 2))
        r.check(f"Q-15 {d} ready with Kernel dead", dd["state"] == "ready", dd["state"])
    log = mock.log()
    opens = [c for c in log if c["provider"] == "kernel" and c["method"] == "session"]
    sc_bad = {}
    for d in doms:
        dd = svc.req("GET", f"/dossiers/{d}", token=t).json()
        sc = score_dossier(dd, d, expected(corpus, d, 0), browser_index(log))
        sc_bad.update({f"{d}.{f}": v["why"] for f, v in sc.items() if not v["correct"]})
    r.check("Q-15 fields correct via render fallback", not sc_bad, sc_bad)
    r.check("Q-15 Kernel opens over 4 builds (<= 2 expected: first probe + at most one re-probe/min)",
            len(opens) <= 2, {"opens": len(opens), "walls": walls})
    r.check("Q-15 builds not slowed (each <= 10 s)", max(walls) <= 10, walls)
    mock.fault("kernel", ["session"], "none")


# ---------------------------------------------------------------- Q-14 failed build keeps candidates

def q14(r: Res, out):
    svc, mock = Svc(), Mock()
    mock.reset(0)
    svc.reset()
    t = svc.login()
    d = sorted(load_corpus(SAMPLE))[7]
    svc.create(t, d)
    first, _ = svc.wait(t, d)
    for prov, ms in (("nimble", ["search", "extract", "research"]), ("kernel", ["session"]),
                     ("tavily", ["search", "extract"]), ("browserbase", ["session", "browse"])):
        mock.fault(prov, ms, "error")
    svc.req("POST", f"/dossiers/{d}/refresh", token=t, key=k())
    after, _ = svc.wait(t, d)
    r.check("Q-14 all-error refresh ends failed", after["state"] == "failed", after["state"])
    r.check("Q-14 failed build keeps fields and candidates",
            strip_times(after["fields"]) == strip_times(first["fields"])
            and after["researched_at"] == first["researched_at"])
    for prov in ("nimble", "kernel", "tavily", "browserbase"):
        mock.fault(prov, ["search", "extract", "research", "session", "browse"], "none")


# ---------------------------------------------------------------- Q-31 content negotiation

def q31(r: Res, out):
    svc, mock = Svc(), Mock()
    t = svc.login()
    lst = svc.req("GET", "/dossiers", token=t).json()
    items = lst.get("dossiers") or lst.get("items") or []
    d = items[0]["domain"] if items else "nosuch.test"
    for acc in ("text/html", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"):
        for tok in (t, None):
            rr = svc.req("GET", f"/dossiers/{d}", token=tok, headers={"Accept": acc})
            r.check(f"Q-31 Accept {acc[:20]} token={bool(tok)} -> HTML",
                    rr.status_code == 200 and "text/html" in rr.headers.get("content-type", ""),
                    (rr.status_code, rr.headers.get("content-type")))
    for acc in (None, "application/json", "*/*"):
        rr = svc.req("GET", f"/dossiers/{d}", token=t, headers={"Accept": acc} if acc else {})
        r.check(f"Q-31 Accept {acc} -> JSON",
                rr.status_code == 200 and rr.headers.get("content-type", "").startswith("application/json"),
                (rr.status_code, rr.headers.get("content-type")))
    rr = svc.req("GET", f"/dossiers/{d}", headers={"Accept": "application/json"})
    r.check("Q-31 API without token still 401 JSON", rr.status_code == 401, rr.status_code)
    for path in ("/", "/contested", "/signup", "/login", f"/dossiers/{d}/evidence",
                 "/dossiers/WWW.Example.TEST./evidence"):
        rr = svc.req("GET", path, headers={"Accept": "text/html"})
        r.check(f"Q-31 {path} HTML", rr.status_code == 200 and "text/html" in rr.headers.get("content-type", ""),
                (rr.status_code, rr.headers.get("content-type")))
    rr = svc.req("GET", "/health")
    r.check("Q-31 /health unchanged JSON", rr.status_code == 200 and rr.json() == {"status": "ok"}, rr.text[:100])


# ---------------------------------------------------------------- Q-50..Q-53 upgrade

def q50(r: Res, out):
    """Stage-1 export -> stage-2 import: tokens (stage-1 issued and stage-2 issued before the
    import), candidates derived per D-47, lost response replay, next build replaces candidates."""
    subprocess.run(["sh", ENV, "svc1", STAGE1], check=True)
    s1, s2, mock = Svc("http://127.0.0.1:28001"), Svc(), Mock()
    mock.reset(0)
    users = [{"id": "u_rev", "email": "rev@example.com", "password": "correct horse", "display_name": "Rev"},
             {"id": "u_two", "email": "two@example.com", "password": "correct horse", "display_name": "Two"}]
    s1.reset(fixture(users))
    t1 = s1.login()
    doms = sorted(load_corpus(SAMPLE))[:3]
    keys = {}
    for d in doms:
        keys[d] = k()
        rr = s1.create(t1, d, key=keys[d])
        keys[d] = (keys[d], rr.json())  # the "lost" response; the client only kept the key
        s1.wait(t1, d)
    s1log = mock.log()
    exp1 = s1.req("GET", "/_test/export").json()
    dump(os.path.join(out, "stage1-export.json"), exp1)
    # stage-2 service: the same user signed in before the upgrade (token issued by stage 2)
    s2.reset(fixture(users))
    t2 = s2.login()
    t2b = s2.login("two@example.com")
    rr = s2.req("POST", "/_test/import", json_body=exp1)
    r.check("Q-50 stage-1 export imports into stage 2 (204)", rr.status_code == 204, (rr.status_code, rr.text[:300]))
    for name, tok in (("stage-1 token", t1), ("stage-2 token issued before import", t2), ("second user stage-2 token", t2b)):
        rr = s2.req("GET", "/dossiers", token=tok)
        r.check(f"Q-51 {name} still signed in", rr.status_code == 200, rr.status_code)
    served = {}
    for c in s1log:
        for s in c.get("served") or []:
            served.setdefault((c["provider"], s["url"]), []).append(s["text"])
    for d in doms:
        old = next(x for x in exp1["state"]["dossiers"] if x["domain"] == d) if isinstance(exp1["state"].get("dossiers"), list) else None
        new = s2.req("GET", f"/dossiers/{d}", token=t1).json()
        r.check(f"Q-50 {d} imported, ready", new.get("state") == "ready", new.get("state"))
        for f in FIELDS:
            fd = new["fields"][f]
            of = (old or {}).get("fields", {}).get(f) if old else None
            cands = fd.get("candidates")
            ok = isinstance(cands, list)
            why = []
            if of is not None and of.get("value") is not None:
                urls = list(dict.fromkeys(c["url"] for c in of["citations"]))
                if sorted(c["url"] for c in cands) != sorted(urls):
                    why.append(f"candidate urls {[c['url'] for c in cands]} != citation urls {urls}")
                for c in cands:
                    if c.get("kind") is not None or c.get("published_at") is not None:
                        why.append(f"imported kind/published not null: {c.get('kind')}, {c.get('published_at')}")
                    if c.get("retrieved_at") != new.get("researched_at"):
                        why.append("retrieved_at != researched_at")
                    if not any(c["excerpt"] in " ".join(t.split()) or c["excerpt"] in t
                               for t in served.get((c["provider"], c["url"]), [])):
                        why.append(f"excerpt not in stage-1 served text for {c['url']}")
                if fd["status"] != "known":
                    why.append(f"imported v1 field status {fd['status']} (D-57: known or unknown)")
                if fd["value"] != of["value"]:
                    why.append(f"value {fd['value']!r} != stage-1 {of['value']!r}")
            elif of is not None:
                if cands:
                    why.append("unknown field gained candidates")
            ok = ok and not why
            r.check(f"Q-50 {d} {f} candidates per D-47", ok, why)
    # lost research response before export: same key and body after import -> original response
    for d in doms:
        key, original = keys[d]
        before = len(mock.log())
        rr = s2.req("POST", "/dossiers", token=t1, key=key, json_body={"domain": d})
        time.sleep(0.5)
        r.check(f"Q-52 {d} lost response replays after import", rr.status_code == 200 and rr.json() == original
                and len(mock.log()) == before, (rr.status_code, rr.text[:200]))
    # next build replaces imported candidates
    d = doms[0]
    s2.req("POST", f"/dossiers/{d}/refresh", token=t1, key=k())
    nd, _ = s2.wait(t1, d)
    sc = score_dossier(nd, d, expected(load_corpus(SAMPLE), d, 0), browser_index(mock.log()))
    bad = {f: v["why"] for f, v in sc.items() if not v["correct"]}
    r.check("Q-50 next build replaces imported candidates (oracle-correct)", not bad, bad)
    # v2 round trip
    e2 = s2.req("GET", "/_test/export").json()
    # stage-1.md section 10 fixes format_version 1 (it overrides brief D-47's "version 2"); the state
    # carries this service's own schema with every field's candidates
    r.check("Q-53 export format_version 1 (stage-1.md section 10)", e2.get("format_version") == 1, e2.get("format_version"))
    r.check("Q-53 exported state records candidates",
            all("candidates" in f for dd in e2["state"].get("dossiers", []) for f in (dd.get("fields") or {}).values())
            and any(f.get("candidates") for dd in e2["state"].get("dossiers", []) for f in (dd.get("fields") or {}).values()),
            str(e2["state"].keys()))
    rr = s2.req("POST", "/_test/import", json_body=e2)
    again = s2.req("GET", f"/dossiers/{d}", token=t1).json()
    r.check("Q-53 round trip keeps candidates", rr.status_code == 204 and strip_times(again["fields"]) == strip_times(nd["fields"]))
    bad_doc = json.loads(json.dumps(e2))
    bad_doc["format_version"] = 3
    rr = s2.req("POST", "/_test/import", json_body=bad_doc)
    r.check("Q-53 format_version 3 rejected 422", rr.status_code == 422, rr.status_code)
    subprocess.run(["docker", "rm", "-f", "dossier-dark-factory-reviewer-svc1"], check=False,
                   stdout=subprocess.DEVNULL)


PROBES = {"corpus": q_corpus, "Q-06": q06, "Q-08": q08, "Q-10": q10, "Q-12": q12, "Q-13": q13,
          "Q-14": q14, "Q-15": q15, "Q-31": q31, "Q-50": q50}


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
            r.check(f"{n} crashed", False, repr(e))
    dump(os.path.join(out, "probes2.json"), r.rows)
    fails = [x for x in r.rows if not x["ok"]]
    print(f"{len(r.rows) - len(fails)} pass, {len(fails)} fail; 5xx seen: {len(FIVEXX)}")


if __name__ == "__main__":
    main()
