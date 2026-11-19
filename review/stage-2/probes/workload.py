"""Brief section 4: the fixed stage-2 cost workload, scored with the stricter correct-field
definition.

Preconditions: env.sh up <stage-2 dir> (fresh service container, mock with the sample corpus).
Usage: workload.py <out-dir> [--corpus DIR] [--epoch 0] [--no-reset-mock]
Writes <out-dir>/workload.json and prints a summary table.
"""
from __future__ import annotations

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "oracle"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-1", "probes"))
from client import Mock, Svc, dump  # noqa: E402
from evidence2 import expected, load_corpus  # noqa: E402
from score2 import browser_index, build_checks, score_dossier  # noqa: E402

DEFAULT_CORPUS = "/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/corpus/sample"


def run(out, corpus_dir=DEFAULT_CORPUS, epoch=0, reset_mock=True, svc=None, mock=None,
        token=None, domains=None, quiet=False, path=None):
    os.makedirs(out, exist_ok=True)
    corpus = load_corpus(corpus_dir)
    domains = domains or sorted(corpus)
    svc, mock = svc or Svc(), mock or Mock()
    if reset_mock:
        mock.reset(epoch)
        svc.reset()
        token = svc.login()
    seen = len(mock.log())
    per = []
    for dom in domains:
        t0 = time.monotonic()
        r = svc.create(token, dom)
        if r.status_code not in (200, 202):
            print(f"{dom}: POST {r.status_code} {r.text[:200]}")
        if r.status_code == 200:
            r = svc.req("POST", f"/dossiers/{dom}/refresh", token=token, key=os.urandom(8).hex())
        d, _ = svc.wait(token, dom)
        wall = time.monotonic() - t0
        time.sleep(0.3)
        log = mock.log()
        calls = log[seen:]
        seen = len(log)
        cost, issues = build_checks(calls, dom, path=path)
        per.append({"domain": dom, "state": d["state"], "spent_units": d.get("spent_units"),
                    "log_cost": cost, "wall_s": round(wall, 2), "calls": len(calls),
                    "searches": sum(1 for c in calls if c["method"] == "search" and c.get("status") == 200),
                    "by_method": _by_method(calls), "build_issues": issues, "dossier": d})
    log = mock.log()
    idx = browser_index(log)
    total = sum(p["log_cost"] for p in per)
    correct = nfields = 0
    for p in per:
        exp = expected(corpus, p["domain"], epoch)
        sc = score_dossier(p["dossier"], p["domain"], exp, idx)
        p["fields"] = sc
        p["correct"] = sum(1 for v in sc.values() if v["correct"])
        correct += p["correct"]
        nfields += len(sc)
    upc = total / correct if correct else float("inf")
    if not quiet:
        print(f"{'domain':26} {'state':6} {'units':>5} {'log':>4} {'wall':>6} {'ok':>3}  calls / issues")
        for p in per:
            iss = p["build_issues"] + ([] if p["spent_units"] == p["log_cost"] else
                                       [f"spent_units {p['spent_units']} != log {p['log_cost']} (fresh dossier)"])
            print(f"{p['domain']:26} {p['state']:6} {str(p['spent_units']):>5} {p['log_cost']:>4} "
                  f"{p['wall_s']:>6} {p['correct']:>3}  searches={p['searches']} {p['by_method']} {' | '.join(iss)}")
            for f, v in p["fields"].items():
                if not v["correct"]:
                    print(f"    - {f}: {'; '.join(v['why'])[:600]}")
        byf = {}
        for p in per:
            for f, v in p["fields"].items():
                byf[f] = byf.get(f, 0) + (1 if v["correct"] else 0)
        print("correct per field:", byf)
        print(f"total units {total}; correct fields {correct} of {nfields}; "
              f"units per correct field {upc:.3f}; max build {max(p['log_cost'] for p in per)}")
    res = {"total_units": total, "correct": correct, "fields": nfields,
           "units_per_correct": upc, "per_domain": per, "log": log}
    dump(os.path.join(out, "workload.json"), res)
    return res


def _by_method(calls):
    m = {}
    for c in calls:
        k = f"{c['provider']}.{c['method']}" + ("" if c.get("status") == 200 or c.get("status") == 204
                                                 else f"!{c.get('status')}")
        m[k] = m.get(k, 0) + 1
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--corpus", default=DEFAULT_CORPUS)
    ap.add_argument("--epoch", type=int, default=0)
    ap.add_argument("--path", choices=("render", "kernel"), default=os.environ.get("SVC_PATH", "kernel"),
                    help="render: service started with KERNEL_* unset (primary figure, D-58 (4); cap of 4 stays, D-59 (2))")
    a = ap.parse_args()
    run(a.out, a.corpus, a.epoch, path=a.path)


if __name__ == "__main__":
    main()
