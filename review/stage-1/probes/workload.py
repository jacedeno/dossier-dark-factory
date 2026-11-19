"""Brief section 4: the fixed cost workload.

Preconditions: env.sh up <stage-1 dir> (fresh service container, mock with the sample corpus).
Usage: workload.py <out-dir> [--corpus DIR] [--epoch 0]
Writes <out-dir>/workload.json and prints a summary table.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from client import Mock, Svc, dump  # noqa: E402
from evidence import expected, load_corpus  # noqa: E402
from score import build_checks, score_dossier, served_index  # noqa: E402

DEFAULT_CORPUS = "/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/corpus/sample"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--epoch", type=int, default=0)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    corpus = load_corpus(a.corpus)
    domains = sorted(corpus)
    svc, mock = Svc(), Mock()
    mock.reset(a.epoch)
    svc.reset()
    token = svc.login()

    per = []
    seen = 0
    for dom in domains:
        t0 = time.monotonic()
        r = svc.create(token, dom)
        if r.status_code != 202:
            print(f"{dom}: POST {r.status_code} {r.text[:200]}")
        d, _ = svc.wait(token, dom)
        wall = time.monotonic() - t0
        time.sleep(0.3)  # let any trailing call land in the log
        log = mock.log()
        calls = log[seen:]
        seen = len(log)
        cost, issues = build_checks(calls, dom)
        per.append({"domain": dom, "state": d["state"], "spent_units": d.get("spent_units"),
                    "log_cost": cost, "wall_s": round(wall, 2), "calls": len(calls),
                    "build_issues": issues, "dossier": d})

    log = mock.log()
    idx = served_index(log)
    total = sum(c.get("cost", 0) for c in log)
    correct = 0
    nfields = 0
    for p in per:
        exp = expected(corpus, p["domain"], a.epoch)
        sc = score_dossier(p["dossier"], p["domain"], exp, idx)
        p["fields"] = sc
        p["correct"] = sum(1 for v in sc.values() if v["correct"])
        correct += p["correct"]
        nfields += len(sc)

    print(f"{'domain':28} {'state':6} {'units':>5} {'log':>4} {'wall':>6} {'ok':>3}  issues")
    for p in per:
        bad = [f"{f}: {'; '.join(v['why'])}" for f, v in p["fields"].items() if not v["correct"]]
        iss = p["build_issues"] + ([] if p["spent_units"] == p["log_cost"] else
                                   [f"spent_units {p['spent_units']} != log {p['log_cost']}"])
        print(f"{p['domain']:28} {p['state']:6} {str(p['spent_units']):>5} {p['log_cost']:>4} "
              f"{p['wall_s']:>6} {p['correct']:>3}  {' | '.join(iss)}")
        for b in bad:
            print(f"    - {b}")
    upc = total / correct if correct else float("inf")
    tav = sum(1 for c in log if c["provider"] == "tavily")
    print(f"total units {total}; sum spent_units {sum(p['spent_units'] or 0 for p in per)}; "
          f"correct fields {correct} of {nfields}; units per correct field {upc:.3f}; "
          f"tavily calls {tav}; max build {max(p['log_cost'] for p in per)}")
    dump(os.path.join(a.out, "workload.json"),
         {"total_units": total, "correct": correct, "fields": nfields, "units_per_correct": upc,
          "per_domain": per, "log": log})


if __name__ == "__main__":
    main()
