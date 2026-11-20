"""Stage-4 scoring of one dossier against the reviewer oracle and the mock call log (brief §4: the
stage-3 correct-field definition extended with each candidate's `origin` and D-81 kind, the
field's `origins`, `corroborated` and `corroborated_since`, and the investors field by
D-84/D-85), self-consistency of `learned_at`, history and feed, per-build log checks, and an
oracle built from what one build actually read (for budget- or fault-limited builds)."""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(HERE, "..", "oracle"), os.path.join(HERE, "..", "..", "stage-3", "probes"),
           os.path.join(HERE, "..", "..", "stage-3", "oracle"), os.path.join(HERE, "..", "..", "stage-2", "probes"),
           os.path.join(HERE, "..", "..", "stage-2", "oracle"), os.path.join(HERE, "..", "..", "stage-1", "probes")):
    sys.path.insert(0, _p)
import score2  # noqa: E402
import score3  # noqa: E402  (sets score2.CAND_KEYS to the stage-3 keys)
from score2 import browser_index, is_render_extract  # noqa: E402,F401
from stage2 import instant_of, split_header  # noqa: E402
import stage4 as O  # noqa: E402
from stage4 import FIELDS8, SIX, _vkey, collapse  # noqa: E402
from stage2 import rank_key  # noqa: E402

score2.CAND_KEYS = score3.CAND3 | {"origin"}
score3.CAND_EXEC = score3.CAND3 | {"title", "origin"}
FIELD_KEYS4 = {"value", "status", "true_from", "learned_at", "citations", "candidates", "origins",
               "corroborated", "corroborated_since"}
score3.FIELD_KEYS = FIELD_KEYS4
CAND_INV = score3.CAND3 | {"origin"}


def _corr(fd, e, why):
    if fd.get("origins") != e["origins"]:
        why.append(f"origins {fd.get('origins')} != oracle {e['origins']}")
    if fd.get("corroborated") is not e["corroborated"]:
        why.append(f"corroborated {fd.get('corroborated')!r} != oracle {e['corroborated']}")
    if "corroborated_since" in e and fd.get("corroborated_since") != e["corroborated_since"]:
        why.append(f"corroborated_since {fd.get('corroborated_since')!r} != oracle {e['corroborated_since']!r}")
    if fd.get("value") is None and (fd.get("origins") != [] or fd.get("corroborated") is not False
                                    or fd.get("corroborated_since") is not None):
        why.append("unknown field with origins/corroborated/corroborated_since")


def _cand_origins(fd, e, why, key):
    want = {}
    for c in e["candidates"]:
        want.setdefault(key(c), set()).add(c["origin"])
    for c in fd.get("candidates") or []:
        k = key(c)
        if k in want and c.get("origin") not in want[k]:
            why.append(f"candidate {c.get('url')} {c.get('value')!r} origin {c.get('origin')!r} != oracle {sorted(want[k])}")


def _inv_tuple(c):
    pa = c.get("published_at")
    return (c.get("url"), c.get("value"), c.get("kind"),
            None if pa is None else instant_of(pa) or ("BAD", pa), c.get("true_from"), c.get("origin"))


def score_inv(fd, domain, e, idx, researched_at):
    why = []
    if fd is None:
        return ["missing field investors"]
    if set(fd) != FIELD_KEYS4:
        why.append(f"field keys {sorted(fd)}")
    v, st, cands, cits = fd.get("value"), fd.get("status"), fd.get("candidates") or [], fd.get("citations") or []
    if st != e["status"]:
        why.append(f"status {st} != oracle {e['status']}")
    if v != e["value"]:
        why.append(f"value {v!r} != oracle {e['value']!r}")
    if st not in ("known", "unknown") or (v is None) != (st == "unknown"):
        why.append(f"status {st} with value {v!r}")
    if v is not None and (not isinstance(v, list) or v != sorted(v) or len(set(v)) != len(v)):
        why.append(f"value not a sorted list of distinct names: {v!r}")
    if fd.get("true_from") != e["true_from"]:
        why.append(f"true_from {fd.get('true_from')!r} != oracle {e['true_from']!r}")
    if v is None and (fd.get("true_from") is not None or fd.get("learned_at") is not None or cits):
        why.append("unknown investors with true_from/learned_at/citations")
    for i, c in enumerate(cands):
        if set(c) != CAND_INV:
            why.append(f"candidate {i} keys {sorted(c)}")
        if c.get("retrieved_at") != researched_at:
            why.append(f"candidate {i} retrieved_at != researched_at")
    got = sorted(map(_inv_tuple, cands), key=repr)
    want = sorted(map(_inv_tuple, e["candidates"]), key=repr)
    if got != want:
        why.append(f"candidate set differs: missing {[t for t in want if t not in got]} "
                   f"extra {[t for t in got if t not in want]}")
    if [rank_key(c) for c in cands] != sorted(rank_key(c) for c in cands):
        why.append("candidates not in rule order")
    for c in cands:
        ex = collapse(c.get("excerpt") or "").strip()
        if not any(ex in s for s in idx.get((c.get("provider"), c.get("url")), [])):
            why.append(f"excerpt not a prose sentence of the browser text of {c.get('url')}: {ex[:80]!r}")
        if c.get("value") not in O.investors_supported(c.get("excerpt") or "", domain):
            why.append(f"excerpt does not support investor {c.get('value')!r}: {ex[:80]!r}")
    # self-consistency from the service's own candidates
    members = O.inv_members(cands) if all("origin" in c and "kind" in c for c in cands) else None
    if members is not None:
        if (members or None) != v:
            why.append(f"value {v!r} is not the members of its own candidates {members}")
        for c in cands:
            if c.get("selected") is not (c.get("value") in members):
                why.append(f"selected={c.get('selected')} on {c.get('value')!r}")
        want_cits = [{"url": c["url"], "excerpt": c["excerpt"], "provider": c["provider"]}
                     for m in members for c in cands if c.get("value") == m]
        if cits != want_cits:
            why.append("citations are not, per member in value order, its candidates in rank order")
    _corr(fd, e, why)
    return why


def score_dossier4(d, domain, exp, idx):
    """{field: {"correct", "why"}} for all eight fields; exp = evidence4.expected4(...) (with
    `corroborated_since` set per field when known, e.g. by expected_rounds4)."""
    out = score2.score_dossier(d, domain, exp, idx)       # six fields, stage-2 definition, D-81 kinds
    fields = d.get("fields") or {}
    if list(fields) != list(FIELDS8):
        for f in out:
            out[f]["why"].append(f"field order {list(fields)}")
            out[f]["correct"] = False
    for f in SIX:
        fd = fields.get(f)
        if fd is None:
            continue
        extra = score3._six_true_from(fd, exp[f])
        if set(fd) != FIELD_KEYS4:
            extra.append(f"field keys {sorted(fd)}")
        if fd.get("value") is None and (fd.get("true_from") is not None or fd.get("learned_at") is not None):
            extra.append("unknown field with true_from/learned_at")
        _cand_origins(fd, exp[f], extra, lambda c: (c.get("url"), _vkey(c.get("value"))))
        _corr(fd, exp[f], extra)
        if extra:
            out[f]["why"] += extra
            out[f]["correct"] = False
    ex = fields.get("executives")
    why = score3.score_exec(ex, domain, exp["executives"], idx, d.get("researched_at"))
    if ex is not None:
        _cand_origins(ex, exp["executives"], why, lambda c: (c.get("title"), c.get("url"), _vkey(c.get("value"))))
        _corr(ex, exp["executives"], why)
    out["executives"] = {"correct": not why, "why": why}
    why = score_inv(fields.get("investors"), domain, exp["investors"], idx, d.get("researched_at"))
    out["investors"] = {"correct": not why, "why": why}
    return out


# ---------------------------------------------------------------- self-consistency over builds

def learned_checks4(snapshots):
    probs, first, prev = [], {}, None
    for i, d in enumerate(snapshots):
        t = d.get("researched_at")
        for f in FIELDS8:
            fd = d["fields"].get(f) or {}
            for c in fd.get("candidates") or []:
                k = score3.cand_key(f, c)
                first.setdefault(k, t)
                if c.get("learned_at") != first[k]:
                    probs.append(f"build {i + 1} {f} candidate {c.get('value')!r} {c.get('url')}: "
                                 f"learned_at {c.get('learned_at')} != first {first[k]}")
            if fd.get("value") is None:
                want = None
            elif prev is not None and O.value_key(f, (prev["fields"].get(f) or {}).get("value")) == O.value_key(f, fd.get("value")):
                want = (prev["fields"].get(f) or {}).get("learned_at")
            else:
                want = t
            if fd.get("learned_at") != want:
                probs.append(f"build {i + 1} {f}: field learned_at {fd.get('learned_at')} != {want}")
        prev = d
    return probs


def _as_outcome(f, fd):
    o = {"value": fd.get("value"), "true_from": fd.get("true_from")}
    cands = fd.get("candidates") or []
    if f == "executives":
        o["member_true_from"] = {c.get("title"): c.get("true_from") for c in cands if c.get("selected")}
    if f == "investors":
        mtf = {}
        for m in fd.get("value") or []:
            tfs = [c.get("true_from") for c in cands if c.get("value") == m and c.get("true_from") is not None]
            mtf[m] = min(tfs) if tfs else None
        o["member_true_from"] = mtf
    return o


def own_history4(snapshots, start=None):
    """History and feed implied by the service's own successive values (spec typing)."""
    hist = {f: [] for f in FIELDS8}
    feed = []
    prev = start
    for d in snapshots:
        t = d.get("researched_at")
        for f in FIELDS8:
            nf = _as_outcome(f, d["fields"].get(f) or {})
            of = None if prev is None else _as_outcome(f, prev["fields"].get(f) or {})
            ty = O.entry_type4(f, of, nf)
            if ty is None:
                continue
            hist[f].append({"type": ty, "value": nf["value"], "true_from": nf["true_from"], "learned_at": t,
                            "citations": (d["fields"].get(f) or {}).get("citations") or []})
            if ty != "initial":
                feed.append({"field": f, "type": ty, "from": None if of is None else of["value"],
                             "to": nf["value"], "true_from": nf["true_from"], "learned_at": t})
        prev = d
    return hist, feed


def own_corroborated_since(snapshots):
    """corroborated_since implied by the service's own candidates over its ready builds."""
    builds = []
    for d in snapshots:
        outs = {}
        for f in FIELDS8:
            fd = d["fields"].get(f) or {}
            cands = [dict(c, field=f) for c in fd.get("candidates") or []]
            o = {"value": fd.get("value"), "true_from": fd.get("true_from"), "candidates": cands}
            if f == "investors":
                o["member_true_from"] = _as_outcome(f, fd)["member_true_from"]
            if f == "executives":
                o["member_true_from"] = _as_outcome(f, fd)["member_true_from"]
            outs[f] = o
        builds.append((d.get("researched_at"), outs))
    return O.corroborated_since_series(builds)


# ---------------------------------------------------------------- per-build log checks

def build_checks4(calls, domain, budget=80, path=None):
    """Stage-2/3 checks with D-83 (plain Nimble extracts of originals allowed) and D-93
    (Tavily search only as failover after refused Nimble searches)."""
    issues = []
    cost = sum(c.get("cost", 0) for c in calls)
    if cost > budget:
        issues.append(f"build cost {cost} > {budget}")
    ok = [c for c in calls if c["method"] == "search" and c.get("status") == 200]
    if sum(1 for c in ok if c.get("query") == domain) != 1:
        issues.append("not exactly one successful search with query == domain")
    if path == "render" and any(c["provider"] == "kernel" for c in calls):
        issues.append("kernel calls with KERNEL_* unset")
    loaded, plain, late = {}, {}, []   # late: original fetched after the URL was already read (D-82)
    refused_nimble_search = any(c["provider"] == "nimble" and c["method"] == "search" and c.get("status") in (429, 500)
                                for c in calls)
    for c in calls:
        if c["method"] == "research" and c.get("status") == 200:
            if domain not in (c.get("query") or ""):
                issues.append(f"research query lacks domain: {c.get('query')!r}")
            if c.get("fields") != sorted(SIX):
                issues.append(f"research fields {c.get('fields')} (D-84: the six field names)")
        if c["method"] in ("load",) or is_render_extract(c):
            for u in c.get("urls") or []:
                loaded[u] = loaded.get(u, 0) + 1
        elif c["provider"] == "nimble" and c["method"] == "extract" and c.get("status") == 200:
            for u in c.get("urls") or []:
                plain[u] = plain.get(u, 0) + 1
                if u in loaded:
                    late.append(u)
        if c["provider"] == "browserbase":
            issues.append(f"browserbase {c['method']} used")
        if c["provider"] == "tavily" and not (c["method"] == "search" and refused_nimble_search):
            issues.append(f"tavily {c['method']} used without a refused nimble search (D-93)")
    twice = [u for u, n in loaded.items() if n > 1]
    if twice:
        issues.append(f"URL loaded more than once in a build (D-73): {twice}")
    twice = [u for u, n in plain.items() if n > 1]
    if twice:
        issues.append(f"original fetched more than once in a build (D-82): {twice}")
    # D-98: a plain lineage fetch followed by a browser-text read of the same URL is allowed (not a
    # D-73 double read); a fetch after the URL was already read in browser text is not (D-82).
    if late:
        issues.append(f"original fetched after its URL was already read in this build (D-82): {late}")
    return cost, issues


def originals_fetched(calls):
    return [u for c in calls if c["provider"] in ("nimble", "tavily") and c["method"] == "extract"
            and not is_render_extract(c) for u in (c.get("urls") or [])]


# ---------------------------------------------------------------- oracle from one build's reads

def expected_from_log(calls, domain):
    """Expected outcomes from the pages one build read in browser text (load / render extract)
    and the originals it obtained (any 200 extract or load), per D-82: an original not obtained
    takes its URL's host."""
    served, browser = {}, {}
    for c in calls:
        if c.get("status") != 200 or c["method"] not in ("extract", "load"):
            continue
        for s in c.get("served") or []:
            if s.get("url") and s.get("text") is not None:
                served.setdefault(s["url"], s["text"])
                if c["method"] == "load" or is_render_extract(c):
                    browser.setdefault(s["url"], (c["provider"], s["text"]))

    def fetch(url):
        for u, t in served.items():
            if O.same_url(u, url):
                return t
        return None
    cands = []
    for u, (prov, t) in browser.items():
        cands += O.page_candidates4(t, u, domain, fetch, provider=prov)
    # D-39: a research claim whose cited page was not read in browser text becomes a candidate when its
    # excerpt by itself supports one value (kind by the D-36 host fallback, published_at null, origin = host)
    import appendix_a as A
    seen = set()
    for c in calls:
        if c.get("status") != 200 or c["method"] != "research":
            continue
        for s in c.get("served") or []:
            u, ex = s.get("url"), s.get("text") or ""
            if not u or any(O.same_url(u, b) for b in browser):
                continue
            for f in SIX:
                v = A.supported_value(ex, f, domain)
                if v is None or (f, u, _vkey(v)) in seen:
                    continue
                seen.add((f, u, _vkey(v)))
                kind = "own" if O.host_of(u) == O.norm_host(domain) else "aggregator"
                cands.append({"field": f, "value": v, "url": u, "excerpt": collapse(ex).strip(), "provider": "nimble",
                              "kind": kind, "published_at": None, "true_from": None, "origin": O.host_of(u)})
    return O.outcomes4(cands)
