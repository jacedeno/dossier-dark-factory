"""Stage-3 expected outcomes per company and epoch from a mock corpus set: the stage-2 evidence
(every searchable page of the epoch plus the company's research-cited pages, read as browser
text) through the stage-3 oracle (seven fields, true_from), and the expected history and feed
after a sequence of ready builds at given epochs.

The corpus company files are read for this purpose only. key.json is never opened.

Usage: evidence3.py <corpus-dir> [--epochs 0,1] [--domain D] [--json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-2", "oracle"))
from evidence2 import browser_text, epoch_pages, evidence_urls, load_corpus  # noqa: E402,F401
from stage3 import FIELDS7, history_after, outcomes, page_candidates3, page_true_from  # noqa: E402


def evidence_pages(corpus: dict, domain: str, epoch: int) -> dict[str, dict]:
    """{url: {"true_from", "cands"}} for every evidence URL of the company in the epoch."""
    pages = epoch_pages(corpus, epoch)
    searchable, cited = evidence_urls(corpus, domain, epoch)
    out = {}
    for u in sorted(set(searchable) | set(cited)):
        bt = browser_text(pages[u])
        out[u] = {"true_from": page_true_from(bt), "cands": page_candidates3(bt, u, domain)}
    return out


def expected3(corpus: dict, domain: str, epoch: int) -> dict:
    ev = evidence_pages(corpus, domain, epoch)
    cands = [c for p in ev.values() for c in p["cands"]]
    out = outcomes(cands)
    out["_meta"] = {"yielding_urls": sorted(u for u, p in ev.items() if p["cands"])}
    return out


def expected_rounds(corpus: dict, domain: str, epochs: list[int], times: list[str]):
    outs = [expected3(corpus, domain, e) for e in epochs]
    hist, feed = history_after(list(zip(times, outs)))
    return outs, hist, feed


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("--epochs", default="0,1")
    ap.add_argument("--domain")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    corpus = load_corpus(a.corpus)
    epochs = [int(x) for x in a.epochs.split(",")]
    doms = [a.domain] if a.domain else sorted(corpus)
    res = {}
    for d in doms:
        outs, hist, feed = expected_rounds(corpus, d, epochs, [f"r{i + 1}" for i in range(len(epochs))])
        res[d] = {"rounds": outs, "history": hist, "feed": feed}
    if a.json:
        json.dump(res, sys.stdout, indent=1, ensure_ascii=False, default=str)
        return
    for d, r in res.items():
        print(d)
        for f in FIELDS7:
            vals = " | ".join(f"{o[f]['status'][:4]} {o[f]['value']!r} tf={o[f]['true_from']}"
                              for o in r["rounds"])
            print(f"  {f:16} {vals}")
        for x in r["feed"]:
            print(f"    feed {x['field']}: {x['type']} {x['from']!r} -> {x['to']!r} tf={x['true_from']}")


if __name__ == "__main__":
    main()
