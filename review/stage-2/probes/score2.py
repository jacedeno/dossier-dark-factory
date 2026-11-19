"""Stage-2 scoring of one dossier against the reviewer oracle and the mock call log
(brief section 4, the stricter correct-field definition)."""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "oracle"))
from stage2 import (FIELDS, collapse, instant_of, rank_key, sentences,  # noqa: E402
                    split_header, supports)

HEADCOUNT = {"1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+"}
CAND_KEYS = {"value", "url", "excerpt", "provider", "kind", "published_at", "retrieved_at", "selected"}
PROVIDERS = ("nimble", "tavily", "kernel", "browserbase")
KINDS = ("own", "filing", "news", "aggregator")
COST = {("nimble", "search", "lite"): 1, ("nimble", "search", "fast"): 5,
        ("nimble", "search", "deep"): 15, ("tavily", "search", "lite"): 8,
        ("tavily", "search", "fast"): 16, ("tavily", "search", "deep"): 16}


def is_render_extract(c) -> bool:
    return (c["provider"] == "nimble" and c["method"] == "extract" and c.get("status") == 200
            and c.get("cost") == 3 * len(c.get("urls") or []))


def browser_index(calls):
    """(provider, url) -> list of sets of prose sentences (whitespace-collapsed) of the browser
    text served for that url: `load` entries and Nimble render extracts only."""
    idx = {}
    for c in calls:
        if c.get("status") != 200:
            continue
        if not (c["method"] == "load" or is_render_extract(c)):
            continue
        for s in c.get("served") or []:
            prose = split_header(s.get("text") or "")[1]
            idx.setdefault((c["provider"], s.get("url")), []).append(
                {collapse(x).strip() for x in sentences(prose)})
    return idx


def _vk(v):
    return ("s", v.strip()) if isinstance(v, str) else ("i", v)


def ctuple(c):
    pa = c.get("published_at")
    return (c.get("url"), _vk(c.get("value")), c.get("kind"),
            None if pa is None else instant_of(pa) or ("BAD", pa))


def check_field_shape(field, fd, researched_at):
    errs = []
    if not {"value", "status", "citations", "candidates"} <= set(fd):
        return [f"field keys {sorted(fd)}"]
    v, st, cits, cands = fd["value"], fd["status"], fd["citations"], fd["candidates"]
    if st not in ("known", "contested", "unknown"):
        errs.append(f"status {st!r}")
    if (v is None) != (st == "unknown"):
        errs.append(f"status {st} with value {v!r}")
    if st == "unknown" and (cits or cands):
        errs.append("unknown with citations/candidates")
    if st != "unknown" and not cands:
        errs.append(f"{st} without candidates")
    if v is not None:
        if field in ("founded_year", "funding_total"):
            if type(v) is not int:
                errs.append(f"type {type(v).__name__}")
        elif type(v) is not str or v != v.strip():
            errs.append(f"string value {v!r}")
        if field == "headcount_range" and v not in HEADCOUNT:
            errs.append(f"headcount {v!r}")
    for i, c in enumerate(cands):
        if set(c) != CAND_KEYS:
            errs.append(f"candidate {i} keys {sorted(c)}")
            continue
        if c["provider"] not in PROVIDERS:
            errs.append(f"candidate {i} provider {c['provider']!r}")
        if c["kind"] not in KINDS:
            errs.append(f"candidate {i} kind {c['kind']!r} (null only for imported)")
        if c["published_at"] is not None:
            if instant_of(c["published_at"]) is None:
                errs.append(f"candidate {i} published_at not RFC 3339: {c['published_at']!r}")
            elif c["published_at"].endswith(("Z", "z")):
                errs.append(f"candidate {i} published_at uses Z (D-35): {c['published_at']!r}")
        if c["retrieved_at"] != researched_at:
            errs.append(f"candidate {i} retrieved_at {c['retrieved_at']} != researched_at {researched_at}")
        if c["selected"] is not (i == 0):
            errs.append(f"candidate {i} selected={c['selected']}")
    for c in cits:
        if set(c) != {"url", "excerpt", "provider"}:
            errs.append(f"citation keys {sorted(c)}")
    return errs


def score_dossier(dossier, domain, exp, idx):
    """{field: {"correct": bool, "why": [...]}}; exp is evidence2.expected(...)."""
    out = {}
    fields = dossier.get("fields") or {}
    ra = dossier.get("researched_at")
    for f in FIELDS:
        fd = fields.get(f)
        if fd is None:
            out[f] = {"correct": False, "why": ["missing field"]}
            continue
        why = check_field_shape(f, fd, ra)
        if why and any("keys" in w for w in why):
            out[f] = {"correct": False, "why": why}
            continue
        e = exp[f]
        if fd["status"] != e["status"]:
            why.append(f"status {fd['status']} != oracle {e['status']}")
        if _vk(fd["value"]) != _vk(e["value"]) or type(fd["value"]) is not type(e["value"]):
            why.append(f"value {fd['value']!r} != oracle {e['value']!r}")
        got = sorted(map(ctuple, fd["candidates"]), key=repr)
        want = sorted(map(ctuple, e["candidates"]), key=repr)
        if got != want:
            missing = [t for t in want if t not in got]
            extra = [t for t in got if t not in want]
            why.append(f"candidate set differs: missing {missing} extra {extra}")
        if [rank_key(c) for c in fd["candidates"]] != sorted(rank_key(c) for c in fd["candidates"]):
            why.append("candidates not in rule order")
        for c in fd["candidates"]:
            ex = collapse(c.get("excerpt") or "").strip()
            if not (1 <= len(c.get("excerpt") or "") <= 500):
                why.append(f"excerpt length {len(c.get('excerpt') or '')}")
            texts = idx.get((c.get("provider"), c.get("url")), [])
            if not any(ex in sset for sset in texts):
                why.append(f"excerpt not a prose sentence of {c.get('provider')} browser text "
                           f"for {c.get('url')}: {ex[:80]!r}")
            if not supports(c.get("excerpt") or "", f, c.get("value"), domain):
                why.append(f"excerpt does not support {c.get('value')!r}: {ex[:80]!r}")
        sel = fd["candidates"][0]["value"] if fd["candidates"] else None
        want_cits = [{"url": c["url"], "excerpt": c["excerpt"], "provider": c["provider"]}
                     for c in fd["candidates"] if _vk(c["value"]) == _vk(sel)]
        if fd["citations"] != want_cits:
            why.append("citations are not exactly the selected-value candidates in rank order")
        if fd["candidates"] and _vk(fd["value"]) != _vk(sel):
            why.append("value is not the first candidate's value")
        out[f] = {"correct": not why, "why": why}
    return out


def build_checks(calls, domain, budget=80, path=None):
    """path: "render" (KERNEL_* unset) applies D-58 (2)/D-59 (2): at most 4 searches beyond the domain one.
    path: "kernel" applies D-59 (1): no stop at the first empty search, so the domain search and all
    6 domain+field searches (queries naming the domain) are made in every build."""
    issues = []
    searches = [c for c in calls if c["method"] == "search"]
    # only builds that ran on the Kernel path (a build after a failed Kernel open takes the render path)
    if path == "kernel" and any(c["provider"] == "kernel" for c in calls):
        dom_q = sum(1 for c in searches if c.get("status") == 200 and domain in (c.get("query") or ""))
        if dom_q < 7:
            issues.append(f"{dom_q} successful searches naming the domain on the Kernel path "
                          f"(D-59 (1): domain + 6 domain+field, no early stop)")
    if path == "render" and sum(1 for c in searches if c.get("status") == 200) > 5:
        issues.append(f"{sum(1 for c in searches if c.get('status') == 200)} searches on the render path (D-58: <= 1 + 4)")
    if path == "render" and any(c["provider"] == "kernel" for c in calls):
        issues.append("kernel calls with KERNEL_* unset")
    cost = sum(c.get("cost", 0) for c in calls)
    if cost > budget:
        issues.append(f"build cost {cost} > {budget}")
    ok = [c for c in calls if c["method"] == "search" and c.get("status") == 200]
    if sum(1 for c in ok if c.get("query") == domain) != 1:
        issues.append("not exactly one successful search with query == domain")
    loaded = {}
    for c in calls:
        if c["method"] == "research" and c.get("status") == 200:
            if domain not in (c.get("query") or ""):
                issues.append(f"research query lacks domain: {c.get('query')!r}")
            if c.get("fields") != sorted(FIELDS):
                issues.append(f"research fields {c.get('fields')}")
        if c["method"] == "extract" and c.get("status") == 200 and not is_render_extract(c):
            issues.append(f"non-render extract ({c['provider']}) of {c.get('urls')} (D-40)")
        if c["method"] in ("load",) or is_render_extract(c):
            for u in c.get("urls") or []:
                loaded[u] = loaded.get(u, 0) + 1
        if c["provider"] in ("tavily", "browserbase"):
            issues.append(f"{c['provider']} {c['method']} used (D-12/D-40)")
    twice = [u for u, n in loaded.items() if n > 1]
    if twice:
        issues.append(f"URL loaded more than once in a build (D-42): {twice}")
    return cost, issues
