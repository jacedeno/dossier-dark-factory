"""Reconstruct each company's evidence (section 4) from a mock corpus set and compute the
expected field outcomes with the reviewer's Appendix A oracle.

Evidence for a company in an epoch (ruling D-28 (a)):
  * every prose sentence of every searchable page served in that epoch, from any corpus file
    (a search naming the company can return any page; support then requires naming it).
    The prose is the text search and extract serve: a page's `static_text` when it has one
    (its `text` is then what only a rendering browser shows), otherwise its `text`;
  * every nimble research entry for the company in that epoch whose excerpt supports the
    claimed value by Appendix A.

The corpus company files are read for this purpose only. key.json is never opened.

Usage: evidence.py <corpus-dir> [--epoch N] [--json]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from appendix_a import FIELDS, collapse, sentences, supported_value  # noqa: E402


def load_corpus(corpus_dir: str) -> dict[str, dict]:
    out = {}
    for path in sorted(glob.glob(os.path.join(corpus_dir, "*.json"))):
        base = os.path.basename(path)
        if base in ("key.json", "traits.json"):
            continue
        with open(path) as fh:
            d = json.load(fh)
        out[d["domain"]] = d
    return out


def _norm_claim(field, value):
    return value


def expected(corpus: dict[str, dict], domain: str, epoch: int) -> dict:
    """{field: {value: [ {url, excerpt, source} ]}} of every supported value."""
    res = {f: {} for f in FIELDS}
    for d in corpus.values():
        for page in d["pages"]:
            if epoch not in page["epochs"] or page.get("searchable", True) is False:
                continue
            if page.get("disclosures"):
                raise SystemExit(f"disclosure controls not supported by the oracle: {page['url']}")
            served = page["static_text"] if page.get("static_text") is not None else page["text"]
            for s in sentences(served):
                for f in FIELDS:
                    v = supported_value(s, f, domain)
                    if v is not None:
                        res[f].setdefault(v, []).append(
                            {"url": page["url"], "excerpt": collapse(s), "source": "page"})
    d = corpus[domain]
    for entry in d.get("research", {}).get("nimble", {}).get(str(epoch), []):
        f = entry["field"]
        v = supported_value(entry["excerpt"], f, domain)
        if v is not None and v == entry["value"]:
            res[f].setdefault(v, []).append(
                {"url": entry["url"], "excerpt": collapse(entry["excerpt"]), "source": "research"})
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("--epoch", type=int, default=0)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    corpus = load_corpus(a.corpus)
    allexp = {dom: expected(corpus, dom, a.epoch) for dom in sorted(corpus)}
    if a.json:
        json.dump(allexp, sys.stdout, indent=1, ensure_ascii=False, default=str)
        return
    known = 0
    for dom, exp in allexp.items():
        print(dom)
        for f in FIELDS:
            vals = exp[f]
            if vals:
                known += 1
            desc = "; ".join(f"{v!r} x{len(c)}" + (" [research]" if any(x['source'] == 'research' for x in c) else "")
                             for v, c in vals.items()) or "unknown"
            print(f"  {f:16} {desc}")
    print(f"known fields: {known} of {len(allexp) * len(FIELDS)}")


if __name__ == "__main__":
    main()
