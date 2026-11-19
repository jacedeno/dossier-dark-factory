"""Rescore a saved workload.json with the current oracle (no service or mock needed).
Usage: rescore.py <workload.json> [--corpus DIR] [--epoch 0]"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from client import dump  # noqa: E402
from evidence import expected, load_corpus  # noqa: E402
from score import score_dossier, served_index  # noqa: E402
from workload import DEFAULT_CORPUS  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("path")
ap.add_argument("--corpus", default=DEFAULT_CORPUS)
ap.add_argument("--epoch", type=int, default=0)
a = ap.parse_args()
w = json.load(open(a.path))
corpus = load_corpus(a.corpus)
idx = served_index(w["log"])
correct = 0
for p in w["per_domain"]:
    sc = score_dossier(p["dossier"], p["domain"], expected(corpus, p["domain"], a.epoch), idx)
    p["fields"], p["correct"] = sc, sum(v["correct"] for v in sc.values())
    correct += p["correct"]
    print(f"{p['domain']:28} {p['log_cost']:>3} units {p['correct']} correct")
    for f, v in sc.items():
        if not v["correct"]:
            print(f"    - {f}: {'; '.join(v['why'])}")
w["correct"], w["units_per_correct"] = correct, w["total_units"] / correct if correct else None
print(f"total units {w['total_units']}; correct {correct} of {len(w['per_domain']) * 6}; "
      f"units per correct field {w['units_per_correct']:.3f}")
dump(a.path, w)
