"""Reconstruct each company's stage-2 evidence from a mock corpus set and compute the expected
fields (value, status, candidates, citations) with the reviewer's oracle.

Evidence for a company in an epoch (stage-2.md, Candidates; brief section 4):
  * every searchable page served in that epoch, from any corpus file (a search naming the
    company can return any page; support then requires naming it);
  * every page that a nimble research entry of the company in that epoch cites, searchable or
    not, whether or not the entry's excerpt supports its claim.
Every page is read as browser text: the header lines the mock README's "Served text" table
lists, one empty line, then the page's `text` (for a page with `static_text`, `text` is what
only a browser shows). Disclosure controls are not supported (none in any graded corpus).

The corpus company files are read for this purpose only. key.json is never opened.

Usage: evidence2.py <corpus-dir> [--epoch N] [--json] [--domain D]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stage2 import FIELDS, field_outcome, page_candidates  # noqa: E402


def load_corpus(corpus_dir: str) -> dict[str, dict]:
    out = {}
    for path in sorted(glob.glob(os.path.join(corpus_dir, "*.json"))):
        if os.path.basename(path) in ("key.json", "traits.json"):
            continue
        with open(path) as fh:
            d = json.load(fh)
        out[d["domain"]] = d
    return out


def browser_text(page: dict) -> str:
    if page.get("disclosures"):
        raise SystemExit(f"disclosure controls not supported by the oracle: {page['url']}")
    lin = page.get("lineage") or {}
    heads = [("Kind", page.get("kind")), ("Published", page.get("published_at")),
             ("Effective", page.get("true_from")), ("Registrant", lin.get("registrant")),
             ("Canonical", lin.get("canonical")),
             ("First-Published-By", lin.get("first_published_by")),
             ("Facts", json.dumps(page["facts"], ensure_ascii=False, separators=(",", ":"))
              if page.get("facts") else None)]
    lines = [f"{k}: {v}" for k, v in heads if v is not None]
    return "\n".join(lines) + "\n\n" + page["text"]


def epoch_pages(corpus: dict, epoch: int) -> dict[str, dict]:
    pages = {}
    for d in corpus.values():
        for p in d["pages"]:
            if epoch in p["epochs"]:
                pages[p["url"]] = p
    return pages


def evidence_urls(corpus: dict, domain: str, epoch: int) -> tuple[list[str], list[str]]:
    """(searchable URLs, research-cited URLs) of the company's evidence."""
    pages = epoch_pages(corpus, epoch)
    searchable = sorted(u for u, p in pages.items() if p.get("searchable", True) is not False)
    cited = []
    for e in corpus[domain].get("research", {}).get("nimble", {}).get(str(epoch), []):
        if e["url"] in pages and e["url"] not in cited:
            cited.append(e["url"])
    return searchable, cited


def expected(corpus: dict, domain: str, epoch: int) -> dict:
    """{field: field_outcome} plus "_meta" with the evidence page URLs that yield candidates."""
    pages = epoch_pages(corpus, epoch)
    searchable, cited = evidence_urls(corpus, domain, epoch)
    urls = sorted(set(searchable) | set(cited))
    per = {f: [] for f in FIELDS}
    yielding = set()
    for u in urls:
        for c in page_candidates(browser_text(pages[u]), u, domain):
            per[c["field"]].append(c)
            yielding.add(u)
    out = {f: field_outcome(per[f]) for f in FIELDS}
    out["_meta"] = {"yielding_urls": sorted(yielding),
                    "cited_only": sorted(set(cited) - set(searchable))}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("corpus")
    ap.add_argument("--epoch", type=int, default=0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--domain")
    a = ap.parse_args()
    corpus = load_corpus(a.corpus)
    doms = [a.domain] if a.domain else sorted(corpus)
    allexp = {d: expected(corpus, d, a.epoch) for d in doms}
    if a.json:
        json.dump(allexp, sys.stdout, indent=1, ensure_ascii=False)
        return
    tally = {"known": 0, "contested": 0, "unknown": 0}
    ncand = 0
    for d, exp in allexp.items():
        print(d, " cited-only pages:", len(exp["_meta"]["cited_only"]))
        for f in FIELDS:
            o = exp[f]
            tally[o["status"]] += 1
            ncand += len(o["candidates"])
            cs = ", ".join(f"{c['value']!r}/{c['kind']}/{(c['published_at'] or '-')[:10]}"
                           for c in o["candidates"])
            print(f"  {f:16} {o['status']:9} {o['value']!r:28} [{cs}]")
    print(tally, "candidates:", ncand)


if __name__ == "__main__":
    main()
