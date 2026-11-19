"""Brief §4: the fixed two-round stage-3 cost workload.

Round 1: mock reset to epoch 0, service reset (one-user fixture), one POST /dossiers per sample
company in domain order, each waited to a terminal state. Round 2: POST /_mock/epoch 1, one refresh
per company in the same order, each waited. Scored per round with the stage-3 correct-field
definition (7 fields x 12 companies x 2 rounds = 168), plus (correctness, not the metric):
learned_at self-consistency, history and feed against the service's own values and against the
oracle, `?as_of=` between the rounds equals round 1.

Preconditions: env.sh up <stage-3 dir> (SVC_PATH=render for the primary figure).
Usage: workload3.py <out-dir> [--path render|kernel] [--corpus DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "oracle"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-1", "probes"))
from client import Mock, Svc, dump  # noqa: E402
from evidence3 import expected3, load_corpus  # noqa: E402
from score3 import (browser_index, build_checks3, learned_checks, own_history,  # noqa: E402
                    score_dossier3)
from stage3 import FIELDS7, history_after, value_key  # noqa: E402

DEFAULT_CORPUS = "/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/corpus/sample"
ROUND1_NOW = "2026-03-01T09:00:00+00:00"   # D-78
ROUND2_NOW = "2026-03-02T09:00:00+00:00"   # D-78: fixture now + 1 day
BETWEEN = "2026-03-01T21:00:00+00:00"      # D-78: as_of between the rounds


def _round(svc, mock, token, domains, refresh, path, seen):
    per = []
    for dom in domains:
        t0 = time.monotonic()
        if refresh:
            r = svc.req("POST", f"/dossiers/{dom}/refresh", token=token, key=uuid.uuid4().hex)
        else:
            r = svc.create(token, dom)
        if r.status_code not in (200, 202):
            print(f"{dom}: {r.request.method} {r.status_code} {r.text[:200]}")
        d, _ = svc.wait(token, dom)
        wall = time.monotonic() - t0
        time.sleep(0.3)
        log = mock.log()
        calls = log[seen:]
        seen = len(log)
        cost, issues = build_checks3(calls, dom, path=path)
        per.append({"domain": dom, "state": d["state"], "spent_units": d.get("spent_units"),
                    "log_cost": cost, "wall_s": round(wall, 2), "calls": len(calls),
                    "searches": sum(1 for c in calls if c["method"] == "search" and c.get("status") == 200),
                    "search_queries": [c.get("query") for c in calls if c["method"] == "search"],
                    "build_issues": issues, "dossier": d})
    return per, seen


def _cmp_entries(got, want, keys):
    g = [{k: e.get(k) for k in keys} for e in got]
    w = [{k: e.get(k) for k in keys} for e in want]
    return g == w, g, w


def run(out, corpus_dir=DEFAULT_CORPUS, path=None, quiet=False):
    os.makedirs(out, exist_ok=True)
    corpus = load_corpus(corpus_dir)
    domains = sorted(corpus)
    svc, mock = Svc(), Mock()
    mock.reset(0)
    svc.reset()
    rc = svc.req("POST", "/_test/clock", json_body={"now": ROUND1_NOW})
    assert rc.status_code == 204, (rc.status_code, rc.text)
    token = svc.login()
    seen = 0
    r1, seen = _round(svc, mock, token, domains, False, path, seen)
    log1 = mock.log()
    # snapshot for as_of between the rounds: the clock stands still, so as_of = round-1 time
    t1 = {p["domain"]: p["dossier"].get("researched_at") for p in r1}
    mock.c.post("/_mock/epoch", json={"epoch": 1})
    # the clock stands still between calls (stage-1 §3.4): move it one day so the rounds have
    # distinct build times and as_of can fall between them
    rc = svc.req("POST", "/_test/clock", json_body={"now": ROUND2_NOW})
    assert rc.status_code == 204, (rc.status_code, rc.text)
    r2, seen = _round(svc, mock, token, domains, True, path, seen)
    log = mock.log()
    dump(os.path.join(out, "raw.json"), {"r1": r1, "r2": r2, "log": log})
    idx = browser_index(log)
    res = {"rounds": []}
    for rn, (per, epoch) in enumerate(((r1, 0), (r2, 1)), 1):
        units = sum(p["log_cost"] for p in per)
        correct = 0
        for p in per:
            exp = expected3(corpus, p["domain"], epoch)
            p["fields"] = score_dossier3(p["dossier"], p["domain"], exp, idx)
            p["correct"] = sum(1 for v in p["fields"].values() if v["correct"])
            correct += p["correct"]
        res["rounds"].append({"round": rn, "units": units, "correct": correct, "of": 7 * len(per),
                              "spent_units_sum": sum(p["spent_units"] or 0 for p in per) if rn == 1 else None})
    # spent_units after round 2 is cumulative per dossier
    spent_total = sum(p["spent_units"] or 0 for p in r2)
    total = sum(r["units"] for r in res["rounds"])
    correct = sum(r["correct"] for r in res["rounds"])
    res.update(total_units=total, log_total=sum(c.get("cost", 0) for c in log), spent_total=spent_total,
               correct=correct, of=168, units_per_correct=(total / correct if correct else None),
               max_build=max(p["log_cost"] for p in r1 + r2))
    # correctness checks beyond the metric
    checks = []
    feed_all = svc.req("GET", "/changes?since=0&limit=200", token=token).json()
    feed = feed_all.get("changes", [])
    seqs = [e["seq"] for e in feed]
    checks.append(("feed seq positive, unique, increasing", all(isinstance(s, int) and s > 0 for s in seqs)
                   and seqs == sorted(set(seqs)), seqs))
    own_feed, oracle_feed = [], []
    for i, dom in enumerate(domains):
        snaps = [r1[i]["dossier"], r2[i]["dossier"]]
        lp = learned_checks(snaps)
        checks.append((f"{dom} learned_at (candidates first build, field when selected)", not lp, lp[:6]))
        h = svc.req("GET", f"/dossiers/{dom}/history", token=token)
        hj = h.json() if h.status_code == 200 else {}
        oh, of = own_history(snaps)
        keys = ("type", "value", "true_from", "learned_at", "citations")
        ok = h.status_code == 200 and list(hj.get("fields", {})) == list(FIELDS7) and all(
            _cmp_entries(hj["fields"][f], oh[f], keys)[0] for f in FIELDS7)
        checks.append((f"{dom} /history equals the entries its own values imply", ok,
                       {f: _cmp_entries(hj.get("fields", {}).get(f, []), oh[f], keys)[1:] for f in FIELDS7
                        if not _cmp_entries(hj.get("fields", {}).get(f, []), oh[f], keys)[0]}))
        own_feed += [dict(x, domain=dom) for x in of]
        exps = [expected3(corpus, dom, 0), expected3(corpus, dom, 1)]
        ohist, ofeed = history_after([(t1[dom], exps[0]), (r2[i]["dossier"].get("researched_at"), exps[1])])
        oracle_feed += [dict(x, domain=dom) for x in ofeed]
        diff = {f: ([(e["type"], e["value"], e["true_from"]) for e in hj.get("fields", {}).get(f, [])],
                    [(e["type"], e["value"], e["true_from"]) for e in ohist[f]]) for f in FIELDS7}
        diff = {f: v for f, v in diff.items() if v[0] != v[1]}
        res.setdefault("history_vs_oracle", {})[dom] = diff
        # as_of between the rounds returns round 1
        a = svc.req("GET", f"/dossiers/{dom}?as_of={quote(BETWEEN, safe='')}", token=token)
        aj = a.json() if a.status_code == 200 else {}
        r1d = r1[i]["dossier"]
        ok = (a.status_code == 200 and aj.get("fields") == r1d.get("fields")
              and aj.get("researched_at") == r1d.get("researched_at") and aj.get("state") == "ready"
              and aj.get("spent_units") == r1d.get("spent_units"))
        checks.append((f"{dom} ?as_of=<between the rounds> returns round 1 (D-78)", ok, (a.status_code, a.text[:300]) if not ok else ""))
    fk = ("domain", "field", "type", "from", "to", "true_from", "learned_at")
    ok, g, w = _cmp_entries(feed, own_feed, fk)
    checks.append(("feed equals the changes the services' own values imply, in seq order", ok, {"got": g, "want": w} if not ok else ""))
    ok_o, g, w = _cmp_entries(feed, oracle_feed, ("domain", "field", "type", "from", "to", "true_from"))
    res["feed_vs_oracle"] = {"equal": ok_o, "got": g, "want": w}
    res["checks"] = [{"check": c, "ok": bool(o), "detail": d} for c, o, d in checks]
    res["per_domain"] = [{k: v for k, v in p.items()} for p in r1 + r2]
    res["log"] = log
    if not quiet:
        for rn, per in ((1, r1), (2, r2)):
            print(f"== round {rn}")
            for p in per:
                print(f"{p['domain']:26} {p['state']:6} spent={p['spent_units']!s:>4} log={p['log_cost']:>3} "
                      f"ok={p['correct']} searches={p['searches']} {' | '.join(p['build_issues'])}")
                for f, v in p["fields"].items():
                    if not v["correct"]:
                        print(f"    - {f}: {'; '.join(v['why'])[:500]}")
        for r in res["rounds"]:
            print(f"round {r['round']}: units {r['units']}, correct {r['correct']}/{r['of']}")
        print(f"TOTAL units {total} (log {res['log_total']}, sum spent_units {spent_total}); correct {correct}/168; "
              f"units per correct field {res['units_per_correct']}; max build {res['max_build']}")
        for c in res["checks"]:
            print(f"{'PASS' if c['ok'] else 'FAIL'} {c['check']} {'' if c['ok'] else json.dumps(c['detail'], default=str)[:800]}")
        print("history differing from the oracle:", {d: list(v) for d, v in res["history_vs_oracle"].items() if v})
        print("feed equals oracle feed:", ok_o)
    dump(os.path.join(out, "workload3.json"), res)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--path", choices=("render", "kernel"), default=os.environ.get("SVC_PATH", "kernel"))
    a = ap.parse_args()
    run(a.out, a.corpus, a.path)


if __name__ == "__main__":
    main()
