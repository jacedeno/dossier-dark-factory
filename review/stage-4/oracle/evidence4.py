"""Stage-4 expected outcomes per company and epoch from a mock corpus set: the stage-3 evidence
(every searchable page of the epoch plus the company's research-cited pages, read as browser
text) through the stage-4 oracle (eight fields, D-81 kinds, origins with originals fetched from
the pages served in that epoch), and the expected history, feed and `corroborated_since` after a
sequence of ready builds.

The corpus company files are read for this purpose only. key.json is never opened.

Usage: evidence4.py <corpus-dir> [--epochs 0,1] [--domain D] [--json]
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
from stage4 import (FIELDS8, corroborated_since_series, history_after4, outcomes4,  # noqa: E402
                    page_candidates4, same_url)
import stage3 as S3  # noqa: E402


def served_fetcher(corpus: dict, epoch: int):
    pages = epoch_pages(corpus, epoch)

    def fetch(url):
        for u, p in pages.items():
            if same_url(u, url):
                return browser_text(p)
        return None
    return fetch


def evidence_pages4(corpus: dict, domain: str, epoch: int) -> dict:
    pages = epoch_pages(corpus, epoch)
    searchable, cited = evidence_urls(corpus, domain, epoch)
    fetch = served_fetcher(corpus, epoch)
    out = {}
    for u in sorted(set(searchable) | set(cited)):
        bt = browser_text(pages[u])
        tr = []
        cands = page_candidates4(bt, u, domain, fetch, trace=tr)
        out[u] = {"true_from": S3.page_true_from(bt), "cands": cands, "originals": tr}
    return out


def expected4(corpus: dict, domain: str, epoch: int) -> dict:
    ev = evidence_pages4(corpus, domain, epoch)
    cands = [c for p in ev.values() for c in p["cands"]]
    out = outcomes4(cands)
    out["_meta"] = {"yielding_urls": sorted(u for u, p in ev.items() if p["cands"]),
                    "originals": {u: p["originals"] for u, p in ev.items() if p["originals"]},
                    "gathered": [(u, p["true_from"], p["cands"]) for u, p in ev.items() if p["cands"]]}
    return out


def expected_rounds4(corpus: dict, domain: str, epochs: list[int], times: list[str]):
    outs = [expected4(corpus, domain, e) for e in epochs]
    builds = list(zip(times, outs))
    hist, feed = history_after4(builds)
    cs = corroborated_since_series(builds)
    for o, row in zip(outs, cs):
        for f in FIELDS8:
            o[f]["corroborated_since"] = row[f]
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
        outs, hist, feed = expected_rounds4(corpus, d, epochs, [f"r{i + 1}" for i in range(len(epochs))])
        res[d] = {"rounds": outs, "history": hist, "feed": feed}
    if a.json:
        json.dump(res, sys.stdout, indent=1, ensure_ascii=False, default=str)
        return
    for d, r in res.items():
        print(d)
        for f in FIELDS8:
            vals = " | ".join(f"{o[f]['status'][:4]} {o[f]['value']!r} org={o[f]['origins']} "
                              f"cs={o[f]['corroborated_since']}" for o in r["rounds"])
            print(f"  {f:16} {vals}")
        for i, o in enumerate(r["rounds"]):
            if o["_meta"]["originals"]:
                print(f"    round {i + 1} originals: {o['_meta']['originals']}")
            inv = o["investors"]["candidates"]
            if inv:
                print(f"    round {i + 1} investors cands: " + "; ".join(
                    f"{c['value']}/{c['kind']}/{c['origin']}/{'S' if c['selected'] else '-'}" for c in inv))
        for x in r["feed"]:
            print(f"    feed {x['field']}: {x['type']} {x['from']!r} -> {x['to']!r} tf={x['true_from']}")


if __name__ == "__main__":
    main()
