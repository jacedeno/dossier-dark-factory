"""D-29 check: classify each citation by the served texts it occurs in.
Usage: snippet_citations.py <workload.json>"""
import json
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "oracle"))
from appendix_a import collapse, prose_of  # noqa: E402

w = json.load(open(sys.argv[1]))
src = {}
for c in w["log"]:
    if c.get("status") != 200:
        continue
    for s in c.get("served") or []:
        t = s.get("text") or ""
        if c["method"] == "search":
            kind = f"search-{c['depth']}-{'whole' if len(t) < 300 else 'cut'}"
        else:
            kind = c["method"]
        src.setdefault(s["url"], []).append((kind, collapse(prose_of(t))))
counts = {}
only_cut = []
for p in w["per_domain"]:
    for f, fd in p["dossier"]["fields"].items():
        for cit in fd["citations"]:
            kinds = sorted({k for k, t in src.get(cit["url"], []) if collapse(cit["excerpt"]) in t})
            key = "+".join(kinds)
            counts[key] = counts.get(key, 0) + 1
            if kinds and all(k.endswith("-cut") for k in kinds):
                only_cut.append((p["domain"], f, cit["url"], cit["excerpt"]))
print("citations by the served texts that contain them:")
for k, v in sorted(counts.items()):
    print(f"  {v:3}  {k}")
print(f"citations found only in possibly truncated snippets: {len(only_cut)}")
for x in only_cut:
    print("   ", x)
