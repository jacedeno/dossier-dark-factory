"""Scoring of one dossier against the reviewer oracle and the mock call log."""
from __future__ import annotations

from appendix_a import FIELDS, collapse, prose_of, supports

HEADCOUNT = {"1-10", "11-50", "51-200", "201-500", "501-1000", "1001-5000", "5001-10000", "10001+"}
COST = {("nimble", "search", "lite"): 1, ("nimble", "search", "fast"): 5,
        ("nimble", "search", "deep"): 15, ("tavily", "search", "lite"): 8,
        ("tavily", "search", "fast"): 16, ("tavily", "search", "deep"): 16}


def served_index(calls):
    """(provider, url) -> list of whitespace-collapsed prose texts served for that url."""
    idx = {}
    for c in calls:
        if c.get("status") != 200:
            continue
        for s in c.get("served") or []:
            url, text = s.get("url"), s.get("text") or ""
            idx.setdefault((c["provider"], url), []).append(collapse(prose_of(text)))
    return idx


def check_shape(field, f):
    errs = []
    if set(f) < {"value", "status", "citations"}:
        errs.append(f"keys {sorted(f)}")
        return errs
    v, st, cits = f["value"], f["status"], f["citations"]
    if st not in ("known", "unknown"):
        errs.append(f"status {st!r}")
    if (v is None) != (st == "unknown"):
        errs.append(f"status {st} with value {v!r}")
    if st == "unknown" and cits != []:
        errs.append("unknown with citations")
    if st == "known" and not cits:
        errs.append("known without citations")
    if v is not None:
        if field in ("founded_year", "funding_total"):
            if type(v) is not int:
                errs.append(f"type {type(v).__name__}")
        elif type(v) is not str or v != v.strip():
            errs.append(f"string value {v!r}")
        if field == "headcount_range" and v not in HEADCOUNT:
            errs.append(f"headcount {v!r}")
    for c in cits:
        if set(c) < {"url", "excerpt", "provider"}:
            errs.append(f"citation keys {sorted(c)}")
        elif c["provider"] not in ("nimble", "tavily"):
            errs.append(f"provider {c['provider']!r}")
    return errs


def score_dossier(dossier, domain, expected, idx):
    """Return {field: {"correct": bool, "why": [...]}}. expected: {field: {value: [...]}}."""
    out = {}
    fields = dossier.get("fields") or {}
    for f in FIELDS:
        why = []
        fd = fields.get(f)
        if fd is None:
            out[f] = {"correct": False, "why": ["missing field"]}
            continue
        why += check_shape(f, fd)
        exp_vals = expected[f]
        v = fd.get("value")
        if not exp_vals:
            if v is not None:
                why.append(f"oracle unknown, service says {v!r}")
        else:
            if v is None:
                why.append(f"oracle known {list(exp_vals)!r}, service unknown")
            elif v not in exp_vals or not any(type(v) is type(x) for x in exp_vals):
                why.append(f"value {v!r} not in oracle {list(exp_vals)!r}")
        for c in fd.get("citations") or []:
            ex = c.get("excerpt") or ""
            if not (1 <= len(ex) <= 500):
                why.append(f"excerpt length {len(ex)}")
            texts = idx.get((c.get("provider"), c.get("url")), [])
            if not any(collapse(ex).strip() in t for t in texts):
                why.append(f"excerpt not in served prose for {c.get('url')}: {ex[:80]!r}")
            if v is not None and not supports(ex, f, v, domain):
                why.append(f"excerpt does not support {v!r}: {ex[:80]!r}")
        out[f] = {"correct": not why, "why": why}
    return out


def build_checks(calls, domain):
    """Per-build log checks for the calls of one build of `domain`."""
    issues = []
    cost = sum(c.get("cost", 0) for c in calls)
    if cost > 80:
        issues.append(f"build cost {cost} > 80")
    ok_searches = [c for c in calls if c["method"] == "search" and c.get("status") == 200]
    dom = [c for c in ok_searches if c.get("query") == domain]
    if len(dom) != 1:
        issues.append(f"{len(dom)} successful searches with query == domain (need exactly 1)")
    for c in calls:
        if c["method"] == "research":
            if domain not in (c.get("query") or ""):
                issues.append(f"research query lacks domain: {c.get('query')!r}")
            if c.get("fields") != sorted(FIELDS):
                issues.append(f"research fields {c.get('fields')}")
        if c["method"] == "extract" and c.get("status") == 200 and c["provider"] == "nimble":
            if c.get("cost") != len(c.get("urls") or []):
                issues.append(f"extract cost {c.get('cost')} for {len(c.get('urls') or [])} urls (render?)")
        if c["provider"] not in ("nimble", "tavily"):
            issues.append(f"provider {c['provider']} used")
    return cost, issues
