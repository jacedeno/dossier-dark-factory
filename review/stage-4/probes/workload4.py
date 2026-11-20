"""Brief §4: the fixed two-round stage-4 cost workload, plus the batch check.

Round 1: mock reset to epoch 0, service reset (one-user fixture, D-78 clock), one POST /dossiers per
sample company in domain order, each waited. Round 2: POST /_mock/epoch 1, clock + 1 day, one refresh
per company in the same order. Scored per round with the stage-4 correct-field definition (8 fields
x 12 companies x 2 rounds = 192), with corroborated_since over the two rounds. Also: per-build
search count and original-fetch count, history/feed vs the oracle, ?as_of= between the rounds.

Batch check (--batch, correctness, not the metric): fresh service, one POST /batches with the 12
domains and budget 960: same fields (oracle) and units as round 1; second fresh run with budget 100:
never exceeded, every build's fields what its obtained evidence supports (single-build attribution
is not possible with concurrent builds, so: accounting, terminal states, self-consistency).

Preconditions: env.sh up <stage-4 dir> (SVC_PATH=render for the primary figure).
Usage: workload4.py <out-dir> [--path render|kernel] [--batch]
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
import score4 as S  # noqa: E402
from client import Mock, Svc, dump  # noqa: E402
from evidence4 import expected4, expected_rounds4, load_corpus  # noqa: E402
from stage4 import FIELDS8  # noqa: E402
import probes4 as P  # noqa: E402

DEFAULT_CORPUS = "/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/corpus/sample"
ROUND1_NOW = "2026-03-01T09:00:00+00:00"   # D-78
ROUND2_NOW = "2026-03-02T09:00:00+00:00"
BETWEEN = "2026-03-01T21:00:00+00:00"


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
        cost, issues = S.build_checks4(calls, dom, path=path)
        per.append({"domain": dom, "state": d["state"], "spent_units": d.get("spent_units"), "log_cost": cost,
                    "wall_s": round(wall, 2), "calls": len(calls),
                    "searches": sum(1 for c in calls if c["method"] == "search" and c.get("status") == 200),
                    "originals": len(S.originals_fetched(calls)),
                    "reads": sum(len(c.get("urls") or []) for c in calls if c.get("status") == 200
                                 and (c["method"] == "load" or S.is_render_extract(c))),
                    "build_issues": issues, "dossier": d})
    return per, seen


def run(out, corpus_dir=DEFAULT_CORPUS, path=None, quiet=False):
    os.makedirs(out, exist_ok=True)
    corpus = load_corpus(corpus_dir)
    domains = sorted(corpus)
    svc, mock = Svc(), Mock()
    mock.reset(0)
    svc.reset()
    P.clock(svc, ROUND1_NOW)
    token = svc.login()
    r1, seen = _round(svc, mock, token, domains, False, path, 0)
    mock.c.post("/_mock/epoch", json={"epoch": 1})
    P.clock(svc, ROUND2_NOW)
    r2, seen = _round(svc, mock, token, domains, True, path, seen)
    log = mock.log()
    idx = S.browser_index(log)
    res = {"rounds": []}
    exps = {}
    for i, dom in enumerate(domains):
        outs, hist, feed = expected_rounds4(corpus, dom, [0, 1], [r1[i]["dossier"]["researched_at"],
                                                                 r2[i]["dossier"]["researched_at"]])
        exps[dom] = (outs, hist, feed)
    for rn, per in ((1, r1), (2, r2)):
        correct = 0
        for p in per:
            p["fields"] = S.score_dossier4(p["dossier"], p["domain"], exps[p["domain"]][0][rn - 1], idx)
            p["correct"] = sum(1 for v in p["fields"].values() if v["correct"])
            correct += p["correct"]
        res["rounds"].append({"round": rn, "units": sum(p["log_cost"] for p in per), "correct": correct,
                              "of": 8 * len(per)})
    total = sum(x["units"] for x in res["rounds"])
    correct = sum(x["correct"] for x in res["rounds"])
    spent_total = sum(p["spent_units"] or 0 for p in r2)
    res.update(total_units=total, log_total=sum(c.get("cost", 0) for c in log), spent_total=spent_total,
               correct=correct, of=192, units_per_correct=(total / correct if correct else None),
               max_build=max(p["log_cost"] for p in r1 + r2))
    checks = []
    feed_all = svc.req("GET", "/changes?since=0&limit=200", token=token).json().get("changes", [])
    for i, dom in enumerate(domains):
        snaps = [r1[i]["dossier"], r2[i]["dossier"]]
        lp = S.learned_checks4(snaps)
        checks.append((f"{dom} learned_at self-consistent", not lp, lp[:4]))
        h = svc.req("GET", f"/dossiers/{dom}/history", token=token).json()
        got = {f: [(e["type"], e["value"], e["true_from"]) for e in h.get("fields", {}).get(f, [])] for f in FIELDS8}
        want = {f: [(e["type"], e["value"], e["true_from"]) for e in exps[dom][1][f]] for f in FIELDS8}
        checks.append((f"{dom} /history equals the oracle", got == want, {f: (got[f], want[f]) for f in FIELDS8 if got[f] != want[f]}))
        mine = [(c["field"], c["type"], c["from"], c["to"], c["true_from"]) for c in feed_all if c["domain"] == dom]
        wantf = [(c["field"], c["type"], c["from"], c["to"], c["true_from"]) for c in exps[dom][2]]
        checks.append((f"{dom} feed equals the oracle (order incl. investors last)", mine == wantf, {"got": mine, "want": wantf}))
        a = svc.req("GET", f"/dossiers/{dom}?as_of={quote(BETWEEN, safe='')}", token=token)
        ok = a.status_code == 200 and a.json().get("fields") == r1[i]["dossier"].get("fields")
        checks.append((f"{dom} ?as_of=<between the rounds> returns round 1", ok, a.status_code))
    checks.append(("log total = sum of spent_units", res["log_total"] == spent_total, (res["log_total"], spent_total)))
    res["checks"] = [{"check": c, "ok": bool(o), "detail": d} for c, o, d in checks]
    res["per_build"] = [{kk: v for kk, v in p.items() if kk != "dossier"} for p in r1 + r2]
    dump(os.path.join(out, "raw.json"), {"r1": r1, "r2": r2, "log": log})
    if not quiet:
        for rn, per in ((1, r1), (2, r2)):
            print(f"== round {rn}")
            for p in per:
                print(f"{p['domain']:26} {p['state']:6} spent={p['spent_units']!s:>4} log={p['log_cost']:>3} ok={p['correct']} "
                      f"searches={p['searches']} reads={p['reads']} originals={p['originals']} {' | '.join(p['build_issues'])}")
                for f, v in p["fields"].items():
                    if not v["correct"]:
                        print(f"    - {f}: {'; '.join(v['why'])[:500]}")
        for x in res["rounds"]:
            print(f"round {x['round']}: units {x['units']}, correct {x['correct']}/{x['of']}")
        print(f"TOTAL units {total} (log {res['log_total']}, sum spent_units {spent_total}); correct {correct}/192; "
              f"units per correct field {res['units_per_correct']}; max build {res['max_build']}")
        for c in res["checks"]:
            print(f"{'PASS' if c['ok'] else 'FAIL'} {c['check']} {'' if c['ok'] else json.dumps(c['detail'], default=str)[:800]}")
    dump(os.path.join(out, "workload4.json"), res)
    return res


def batch_check(out, corpus_dir=DEFAULT_CORPUS, round1=None):
    corpus = load_corpus(corpus_dir)
    domains = sorted(corpus)
    svc, mock = Svc(), Mock()
    res = {}
    for budget in (960, 100):
        mock.reset(0)
        svc.reset()
        P.clock(svc, ROUND1_NOW)
        token = svc.login()
        rr = P.post_batch(svc, token, {"domains": domains, "budget_units": budget})
        b = P.wait_batch(svc, token, rr.json()["batch_id"], timeout=600)
        time.sleep(0.3)
        log = mock.log()
        cost = sum(c.get("cost", 0) for c in log)
        ds = {d: svc.req("GET", f"/dossiers/{d}", token=token).json() for d in domains}
        row = {"budget": budget, "spent": b["spent_units"], "log": cost,
               "sum_dossiers": sum(x["spent_units"] for x in ds.values()),
               "max_dossier": max(x["spent_units"] for x in ds.values()),
               "states": sorted({x["state"] for x in ds.values()})}
        row["accounting_ok"] = row["spent"] == cost == row["sum_dossiers"] and cost <= budget and row["max_dossier"] <= 80
        if budget == 960:
            idx = S.browser_index(log)
            correct, bad = 0, {}
            for d in domains:
                e = P.cs_first(expected4(corpus, d, 0), ds[d]["researched_at"])
                sc = S.score_dossier4(ds[d], d, e, idx)
                correct += sum(1 for v in sc.values() if v["correct"])
                bad.update({f"{d}/{f}": v["why"][:2] for f, v in sc.items() if not v["correct"]})
            row.update(correct=correct, of=96, wrong=bad)
            if round1:
                row["round1_units"] = round1["rounds"][0]["units"]
                row["round1_correct"] = round1["rounds"][0]["correct"]
        else:
            incons = {}
            for d, x in ds.items():
                for f in FIELDS8:
                    fd = x["fields"][f]
                    if f != "investors" and fd["candidates"] and fd["status"] == "unknown":
                        incons[f"{d}/{f}"] = "candidates but unknown"
                    if fd["value"] is not None and not fd["candidates"]:
                        incons[f"{d}/{f}"] = "value without candidates"
            row["inconsistent"] = incons
        res[budget] = row
        print(json.dumps(row, default=str)[:1500])
    dump(os.path.join(out, "batch-check.json"), res)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--path", choices=("render", "kernel"), default=os.environ.get("SVC_PATH", "kernel"))
    ap.add_argument("--batch", action="store_true", help="also run the batch check after the workload")
    a = ap.parse_args()
    P.mock_corpus(a.corpus)
    res = run(a.out, a.corpus, a.path)
    if a.batch:
        batch_check(a.out, a.corpus, res)


if __name__ == "__main__":
    main()
