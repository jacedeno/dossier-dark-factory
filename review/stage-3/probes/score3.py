"""Stage-3 scoring of one dossier against the reviewer oracle and the mock call log (brief §4:
the stage-2 correct-field definition, extended with `title` for executives candidates and the
field's `true_from`), plus self-consistency checks of `learned_at` and of history/feed."""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "oracle"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-2", "probes"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-2", "oracle"))
import score2  # noqa: E402
from score2 import browser_index, build_checks as build_checks2  # noqa: E402,F401
from stage3 import FIELDS7, SIX, TITLES, _vkey, collapse, rank_key, title_supported, value_key  # noqa: E402
from stage2 import instant_of  # noqa: E402

CAND3 = score2.CAND_KEYS | {"true_from", "learned_at"}
score2.CAND_KEYS = CAND3            # the stage-2 shape check now expects the stage-3 keys
CAND_EXEC = CAND3 | {"title"}
FIELD_KEYS = {"value", "status", "true_from", "learned_at", "citations", "candidates"}


def _six_true_from(fd, e):
    why = []
    if fd.get("true_from") != e["true_from"]:
        why.append(f"field true_from {fd.get('true_from')!r} != oracle {e['true_from']!r}")
    want = {(c["url"], _vkey(c["value"])): c["true_from"] for c in e["candidates"]}
    for c in fd.get("candidates") or []:
        k = (c.get("url"), _vkey(c.get("value")))
        if k in want and c.get("true_from") != want[k]:
            why.append(f"candidate {c.get('url')} true_from {c.get('true_from')!r} != {want[k]!r}")
    return why


def _exec_tuple(c):
    pa = c.get("published_at")
    return (c.get("title"), c.get("url"), _vkey(c.get("value")), c.get("kind"),
            None if pa is None else instant_of(pa) or ("BAD", pa), c.get("true_from"))


def score_exec(fd, domain, e, idx, researched_at):
    why = []
    if fd is None:
        return ["missing field executives"]
    if set(fd) != FIELD_KEYS:
        why.append(f"field keys {sorted(fd)}")
    v, st, cands, cits = fd.get("value"), fd.get("status"), fd.get("candidates") or [], fd.get("citations") or []
    if st != e["status"]:
        why.append(f"status {st} != oracle {e['status']}")
    if value_key("executives", v) != value_key("executives", e["value"]):
        why.append(f"value {v!r} != oracle {e['value']!r}")
    if v is not None and (not isinstance(v, list) or any(set(m) != {"title", "name"} for m in v)):
        why.append(f"value shape {v!r}")
    if (v is None) != (st == "unknown"):
        why.append(f"status {st} with value {v!r}")
    if fd.get("true_from") != e["true_from"]:
        why.append(f"true_from {fd.get('true_from')!r} != oracle {e['true_from']!r}")
    if v is None and (fd.get("true_from") is not None or fd.get("learned_at") is not None or cits or cands):
        why.append("unknown executives with true_from/learned_at/citations/candidates")
    for i, c in enumerate(cands):
        if set(c) != CAND_EXEC:
            why.append(f"candidate {i} keys {sorted(c)}")
        if c.get("title") not in TITLES:
            why.append(f"candidate {i} title {c.get('title')!r}")
        if c.get("retrieved_at") != researched_at:
            why.append(f"candidate {i} retrieved_at != researched_at")
    got = sorted(map(_exec_tuple, cands), key=repr)
    want = sorted(map(_exec_tuple, e["candidates"]), key=repr)
    if got != want:
        why.append(f"candidate set differs: missing {[t for t in want if t not in got]} "
                   f"extra {[t for t in got if t not in want]}")
    # order: by title, then rule order; selected on the first of each title
    keys = [(TITLES.index(c["title"]) if c.get("title") in TITLES else 9, rank_key(c)) for c in cands]
    if keys != sorted(keys):
        why.append("candidates not in title order then rule order")
    seen = set()
    for c in cands:
        first = c.get("title") not in seen
        seen.add(c.get("title"))
        if c.get("selected") is not first:
            why.append(f"selected={c.get('selected')} on {c.get('title')} {c.get('value')!r}")
    for c in cands:
        ex = collapse(c.get("excerpt") or "").strip()
        if not any(ex in s for s in idx.get((c.get("provider"), c.get("url")), [])):
            why.append(f"excerpt not a prose sentence of the browser text of {c.get('url')}: {ex[:80]!r}")
        if c.get("title") in TITLES and title_supported(c.get("excerpt") or "", c["title"], domain) != c.get("value"):
            why.append(f"excerpt does not support {c.get('title')} {c.get('value')!r}: {ex[:80]!r}")
    # value, citations and status from the service's own candidates
    members, want_cits, contested = [], [], False
    for t in TITLES:
        r = [c for c in cands if c.get("title") == t]
        if r:
            members.append({"title": t, "name": r[0]["value"]})
            contested |= len({_vkey(c["value"]) for c in r}) > 1
    for m in members:
        want_cits += [{"url": c["url"], "excerpt": c["excerpt"], "provider": c["provider"]}
                      for c in cands if c.get("title") == m["title"] and _vkey(c["value"]) == _vkey(m["name"])]
    if cands and v != members:
        why.append("value is not the selected candidates' members")
    if cits != want_cits:
        why.append("citations are not, per member in order, its candidates in rank order")
    if cands and st != ("contested" if contested else "known"):
        why.append("status inconsistent with own candidates")
    return why


def score_dossier3(d, domain, exp, idx):
    """{field: {"correct", "why"}} for all seven fields; exp is evidence3.expected3(...)."""
    out = score2.score_dossier(d, domain, exp, idx)    # six fields, stage-2 definition
    fields = d.get("fields") or {}
    if list(fields) != list(FIELDS7):
        for f in out:
            out[f]["why"].append(f"field order {list(fields)}")
    for f in SIX:
        fd = fields.get(f)
        if fd is None:
            continue
        extra = _six_true_from(fd, exp[f])
        if set(fd) != FIELD_KEYS:
            extra.append(f"field keys {sorted(fd)}")
        if fd.get("value") is None and (fd.get("true_from") is not None or fd.get("learned_at") is not None):
            extra.append("unknown field with true_from/learned_at")
        if extra:
            out[f]["why"] += extra
            out[f]["correct"] = False
    why = score_exec(fields.get("executives"), domain, exp["executives"], idx, d.get("researched_at"))
    out["executives"] = {"correct": not why, "why": why}
    return out


# ---------------------------------------------------------------- learned_at self-consistency

def cand_key(f, c):
    return (f, c.get("title"), _vkey(c.get("value")), c.get("url"), c.get("provider"))


def learned_checks(snapshots):
    """snapshots: one dossier's GET /dossiers/{d} after each ready build, in build order.
    Candidate learned_at = time of the first snapshot holding its key; field learned_at = time of
    the build that made the value selected (unchanged value keeps it). Returns [problem]."""
    probs, first, prev = [], {}, None
    for i, d in enumerate(snapshots):
        t = d.get("researched_at")
        for f in FIELDS7:
            fd = d["fields"].get(f) or {}
            for c in fd.get("candidates") or []:
                k = cand_key(f, c)
                first.setdefault(k, t)
                if c.get("learned_at") != first[k]:
                    probs.append(f"build {i + 1} {f} candidate {c.get('title') or ''} {c.get('value')!r} "
                                 f"{c.get('url')}: learned_at {c.get('learned_at')} != first {first[k]}")
            if fd.get("value") is None:
                want = None
            elif prev is not None and value_key(f, (prev["fields"].get(f) or {}).get("value")) == value_key(f, fd.get("value")):
                want = (prev["fields"].get(f) or {}).get("learned_at")
            else:
                want = t
            if fd.get("learned_at") != want:
                probs.append(f"build {i + 1} {f}: field learned_at {fd.get('learned_at')} != {want}")
            if fd.get("candidates") and fd.get("true_from") != fd["candidates"][0].get("true_from") and f != "executives":
                probs.append(f"build {i + 1} {f}: field true_from != selected candidate's")
        prev = d
    return probs


def own_history(snapshots):
    """History and feed implied by the service's own successive selected values (spec typing),
    for the self-consistency check: [(field, type, from, to, true_from, learned_at)]."""
    from stage3 import entry_type
    hist = {f: [] for f in FIELDS7}
    feed = []
    prev = None
    for d in snapshots:
        t = d.get("researched_at")
        for f in FIELDS7:
            nf = _as_outcome(f, d["fields"].get(f) or {})
            of = None if prev is None else _as_outcome(f, prev["fields"].get(f) or {})
            ty = entry_type(f, of, nf)
            if ty is None:
                continue
            hist[f].append({"type": ty, "value": nf["value"], "true_from": nf["true_from"],
                            "learned_at": t, "citations": (d["fields"].get(f) or {}).get("citations") or []})
            if ty != "initial":
                feed.append({"field": f, "type": ty, "from": None if of is None else of["value"],
                             "to": nf["value"], "true_from": nf["true_from"], "learned_at": t})
        prev = d
    return hist, feed


def _as_outcome(f, fd):
    o = {"value": fd.get("value"), "true_from": fd.get("true_from")}
    if f == "executives":
        mtf = {}
        for c in fd.get("candidates") or []:
            if c.get("selected"):
                mtf[c.get("title")] = c.get("true_from")
        o["member_true_from"] = mtf
    return o


def build_checks3(calls, domain, budget=80, path=None):
    """Stage-2 build checks, with the render-path search cap left to D-73 measurement (reported,
    not judged) and the research field list still the six of §4."""
    cost, issues = build_checks2(calls, domain, budget=budget, path=None)
    if path == "render" and any(c["provider"] == "kernel" for c in calls):
        issues.append("kernel calls with KERNEL_* unset")
    return cost, issues
