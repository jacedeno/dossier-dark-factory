"""Reviewer's independent implementation of the stage-4 additions: lineage header lines (D-79),
URL equality (D-80), kind and lookalike (D-81), origin resolution with canonical chains (D-82),
investor extraction and the investors field (D-84, D-85), per-name history typing, `origins`,
`corroborated` and `corroborated_since` from standing origins over ready builds (D-86), and the
`/values` read of the new keys (D-87).

Written from `stage-4.md` and brief decisions D-79..D-97 only, never from the implementer's
code. Appendix A support, the stage-2 selection rule and the stage-3 oracle are reused
unchanged. Pure standard library, no I/O.
"""
from __future__ import annotations

import os
import re
import sys
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.join(HERE, "..", "..", "stage-3", "oracle"),
           os.path.join(HERE, "..", "..", "stage-2", "oracle"),
           os.path.join(HERE, "..", "..", "stage-1", "oracle")):
    sys.path.insert(0, _p)
import appendix_a as A  # noqa: E402
import stage3 as S3  # noqa: E402
from stage2 import (_vkey, collapse, header_block, header_value, norm_host,  # noqa: E402
                    page_kind, page_published, rank, sentences, split_header, url_host)

SIX = S3.SIX
TITLES = S3.TITLES
FIELDS8 = SIX + ("executives", "investors")
INV_PHRASES = ["investors", "investor", "led by", "backed by", "participated"]
INV_SUFFIXES = {"Ventures", "Capital", "Partners", "Fund", "Investments", "Holdings", "Equity"}
DEFAULT_PORT = {"http": 80, "https": 443}
MAX_HOPS = 3


# ---------------------------------------------------------------- domains and URLs

_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def valid_host(h: str) -> bool:
    if not h or len(h) > 253:
        return False
    return all(_LABEL.match(lab) for lab in h.split("."))


def norm_domain(v):
    """§4 normalisation then host-name validity; None when invalid (D-79)."""
    if not isinstance(v, str):
        return None
    h = norm_host(v)
    return h if valid_host(h) else None


def _split(url: str):
    try:
        p = urlsplit(url)
        port = p.port
    except ValueError:
        return None
    if p.scheme.lower() not in DEFAULT_PORT or not p.hostname:
        return None
    return p, port


def host_of(url: str) -> str:
    """Normalised host of a URL (the page's own URL or a Canonical URL)."""
    s = _split(url)
    if s is None:
        return norm_host(url_host(url))
    return norm_host(s[0].hostname)


def valid_canonical(v):
    """D-79: an absolute http/https URL whose host normalises to a valid host name."""
    if not isinstance(v, str) or not v:
        return None
    s = _split(v)
    if s is None or not valid_host(norm_host(s[0].hostname)):
        return None
    return v


def url_key(url: str):
    """D-80 URL equality: scheme (ci), normalised host, port (default dropped), path ('' = '/'),
    query; fragment ignored; nothing else rewritten."""
    s = _split(url)
    if s is None:
        return ("raw", url)
    p, port = s
    scheme = p.scheme.lower()
    if port == DEFAULT_PORT[scheme]:
        port = None
    return (scheme, norm_host(p.hostname), port, p.path or "/", p.query)


def same_url(a: str, b: str) -> bool:
    return url_key(a) == url_key(b)


# ---------------------------------------------------------------- lineage, kind, lookalike

def lineage(text: str, url: str) -> dict:
    hb = header_block(text)
    reg = norm_domain(header_value(hb, "Registrant"))
    return {"registrant": reg if reg is not None else host_of(url),
            "canonical": valid_canonical(header_value(hb, "Canonical")),
            "first_published_by": norm_domain(header_value(hb, "First-Published-By")),
            "stated_kind": header_value(hb, "Kind")}


def page_kind4(text: str, url: str, domain: str) -> str:
    """D-81: the stage-2 kind; `own` (stated or by host fallback) becomes `aggregator` unless the
    registrant is the company's domain."""
    k = page_kind(header_block(text), url, domain)
    if k == "own" and lineage(text, url)["registrant"] != norm_host(domain):
        return "aggregator"
    return k


def is_lookalike(text: str, url: str) -> bool:
    lin = lineage(text, url)
    return lin["stated_kind"] == "own" and lin["registrant"] != host_of(url)


def origin(text: str, url: str, domain: str, fetch, hops: int = 0, trace=None) -> str:
    """Spec rules 1-4. fetch(url) -> served text of the page at url, or None when no provider
    serves one (also: refused/timed out/budget, D-82). `trace` collects the URLs fetched."""
    lin = lineage(text, url)
    if lin["first_published_by"]:
        return lin["first_published_by"]
    can = lin["canonical"]
    if can is not None and not same_url(can, url):
        if hops >= MAX_HOPS:
            return host_of(can)
        if trace is not None:
            trace.append(can)
        t = fetch(can)
        if t is None:
            return host_of(can)
        return origin(t, can, domain, fetch, hops + 1, trace)
    if lin["stated_kind"] == "own" and lin["registrant"] != host_of(url):
        return norm_host(domain)
    return lin["registrant"]


# ---------------------------------------------------------------- investors (D-84)

def _runs(t: str):
    """Maximal runs of A.4 capitalised words joined by exactly one space: [(start, end, words)]."""
    out, i, n = [], 0, len(t)
    while i < n:
        end = A._cap_word_at(t, i)
        if end == -1:
            i += 1
            continue
        ends, starts = [end], [i]
        while ends[-1] < n and t[ends[-1]] == " ":
            nxt = A._cap_word_at(t, ends[-1] + 1)
            if nxt == -1:
                break
            starts.append(ends[-1] + 1)
            ends.append(nxt)
        out.append((i, ends[-1], [t[a:b] for a, b in zip(starts, ends)]))
        i = ends[-1]
    return out


def investor_names(excerpt: str, domain: str) -> list[str]:
    """Investor names an excerpt contains (no A.2 gate), in text order, distinct."""
    s = collapse(excerpt).strip()
    mask = [False] * len(s)
    for p in [A.company_name(domain)] + INV_PHRASES:
        for i, j in A.find_phrase(s, p):
            for k in range(i, j):
                mask[k] = True
    t = "".join("\x00" if mask[k] else ch for k, ch in enumerate(s))
    runs = _runs(t)
    found = []
    for a, b, words in runs:
        if len(words) >= 2 and words[-1] in INV_SUFFIXES:
            found.append((a, t[a:b]))
    if A.amounts(s):
        starts = {a: b for a, b, _ in runs}
        for p in ("led by", "backed by"):
            for i, j in A.find_phrase(s, p):
                k = j + 1
                if j < len(s) and s[j] == " " and k in starts:
                    found.append((k, t[k:starts[k]]))
    out = []
    for _, name in sorted(found):
        if name not in out:
            out.append(name)
    return out


def investors_supported(excerpt: str, domain: str) -> list[str]:
    """A.2 rules 1-4 with the investors phrases; rule 5 replaced: every name it contains."""
    s = collapse(excerpt).strip()
    if not A.is_single_sentence(s) or not A.names_company(s, domain):
        return []
    if not any(A.find_phrase(s, p) for p in INV_PHRASES) or A.has_negation(s):
        return []
    return investor_names(s, domain)


# ---------------------------------------------------------------- candidates per page

def page_candidates4(text: str, url: str, domain: str, fetch, provider=None, trace=None) -> list[dict]:
    """Every candidate one page's browser text yields (eight fields), each with the D-81 kind
    and the page's origin (resolved only when the page yields a candidate, D-82)."""
    cands = S3.page_candidates3(text, url, domain, provider)
    tf = S3.page_true_from(text)
    p = page_published(header_block(text))
    pub = None if p is None else p.text
    _, prose = split_header(text)
    seen = set()
    for s in sentences(prose):
        ex = collapse(s).strip()
        for name in investors_supported(s, domain):
            if name in seen:
                continue
            seen.add(name)
            cands.append({"field": "investors", "value": name, "url": url, "excerpt": ex,
                          "provider": provider, "kind": None, "published_at": pub, "true_from": tf})
    if not cands:
        return []
    kind = page_kind4(text, url, domain)
    o = origin(text, url, domain, fetch, trace=trace)
    for c in cands:
        c["kind"] = kind
        c["origin"] = o
    return cands


# ---------------------------------------------------------------- field outcomes

def _origins(cs) -> list[str]:
    return sorted({c["origin"] for c in cs})


def outcome6(cands: list[dict]) -> dict:
    o = S3.outcome6(cands)
    if o["value"] is None:
        o.update(origins=[], corroborated=False)
    else:
        org = _origins(c for c in cands if _vkey(c["value"]) == _vkey(o["value"]))
        o.update(origins=org, corroborated=len(org) >= 2)
    return o


def outcome_exec(cands: list[dict]) -> dict:
    o = S3.outcome_exec(cands)
    if o["value"] is None:
        o.update(origins=[], corroborated=False, member_origins={})
        return o
    mo = {}
    for m in o["value"]:
        mo[(m["title"], m["name"])] = _origins(
            c for c in cands if c.get("title") == m["title"] and _vkey(c["value"]) == _vkey(m["name"]))
    o.update(origins=sorted({x for v in mo.values() for x in v}),
             corroborated=all(len(v) >= 2 for v in mo.values()), member_origins=mo)
    return o


def inv_members(cands: list[dict]) -> list[str]:
    by = {}
    for c in cands:
        by.setdefault(c["value"], []).append(c)
    return sorted(n for n, cs in by.items()
                  if any(c["kind"] in ("own", "filing") for c in cs) or len(_origins(cs)) >= 2)


def outcome_inv(cands: list[dict]) -> dict:
    r = rank(cands)
    members = inv_members(r)
    ms = set(members)
    ordered = [dict(c, selected=c["value"] in ms) for c in r]
    if not members:
        return {"value": None, "status": "unknown", "citations": [], "candidates": ordered,
                "true_from": None, "member_true_from": {}, "origins": [], "corroborated": False,
                "member_origins": {}}
    cits, mtf, mo = [], {}, {}
    for m in members:
        mc = [c for c in r if c["value"] == m]
        cits += [{"url": c["url"], "excerpt": c["excerpt"], "provider": c.get("provider")} for c in mc]
        tfs = [c["true_from"] for c in mc if c.get("true_from") is not None]
        mtf[m] = min(tfs) if tfs else None
        mo[m] = _origins(mc)
    tf = None if any(v is None for v in mtf.values()) else max(mtf.values())
    return {"value": members, "status": "known", "citations": cits, "candidates": ordered,
            "true_from": tf, "member_true_from": mtf,
            "origins": sorted({x for v in mo.values() for x in v}),
            "corroborated": all(len(v) >= 2 for v in mo.values()), "member_origins": mo}


def outcomes4(cands: list[dict]) -> dict:
    out = {f: outcome6([c for c in cands if c["field"] == f]) for f in SIX}
    out["executives"] = outcome_exec([c for c in cands if c["field"] == "executives"])
    out["investors"] = outcome_inv([c for c in cands if c["field"] == "investors"])
    return out


def value_key(field: str, v):
    if v is None:
        return None
    if field == "investors":
        return tuple(sorted(v))
    return S3.value_key(field, v)


# ---------------------------------------------------------------- history typing

def entry_type4(field: str, old, new) -> str | None:
    if field != "investors":
        return S3.entry_type(field, old, new)
    if old is None:
        return "initial" if new["value"] is not None else None
    ov, nv = set(old["value"] or []), set(new["value"] or [])
    if value_key(field, old["value"]) == value_key(field, new["value"]):
        return None
    if old["value"] is None or new["value"] is None:
        return "change"
    sym = ov ^ nv
    otf = old.get("true_from")
    ntf = new.get("member_true_from") or {}

    def counts(n):
        return (n in nv and n not in ov and otf is not None and ntf.get(n) is not None
                and ntf[n] <= otf)
    return "correction" if all(counts(n) for n in sym) else "change"


def history_after4(builds_outcomes, start=None):
    """builds_outcomes: [(time, {field: outcome})] ready builds in order. `start`: the state
    before (e.g. an import, {field: outcome}) or None before the first ready build."""
    hist = {f: [] for f in FIELDS8}
    feed = []
    cur = start
    for t, outs in builds_outcomes:
        for f in FIELDS8:
            new = outs[f]
            old = None if cur is None else cur[f]
            ty = entry_type4(f, old, new)
            if ty is None:
                continue
            hist[f].append({"type": ty, "value": new["value"], "true_from": new["true_from"],
                            "learned_at": t,
                            "citations": new["citations"] if new["value"] is not None else []})
            if ty != "initial":
                feed.append({"field": f, "type": ty, "from": None if old is None else old["value"],
                             "to": new["value"], "true_from": new["true_from"], "learned_at": t})
        cur = {f: outs[f] for f in FIELDS8}
    return hist, feed


# ---------------------------------------------------------------- standing origins (D-86)

def _member_keys(field: str, o: dict):
    if o["value"] is None:
        return []
    if field == "executives":
        return [(m["title"], m["name"]) for m in o["value"]]
    return list(o["value"])


def _member_cands(field: str, cands, key):
    if field == "executives":
        return [c for c in cands if c.get("title") == key[0] and _vkey(c["value"]) == _vkey(key[1])]
    return [c for c in cands if c["value"] == key]


def corroborated_since_series(builds, start=None):
    """builds: [(time, {field: outcome})] ready builds in order, each outcome carrying its
    gathered `candidates` (with `origin`). `start`: optional prior state, same shape, treated as
    one or more earlier builds (pass imported builds in `builds` instead when they gather).
    Returns [{field: corroborated_since}] after each build."""
    res = []
    hstart = {}             # single-value field -> index of build of latest history entry
    mstart = {f: {} for f in ("executives", "investors")}  # member -> run start index
    prev = start
    for k, (t, outs) in enumerate(builds):
        row = {}
        for f in SIX:
            old = None if prev is None else prev[f]
            if entry_type4(f, old, outs[f]) is not None:
                hstart[f] = k
            sel = outs[f]["value"]
            if sel is None or f not in hstart:
                row[f] = None
                continue
            u, since = set(), None
            for j in range(hstart[f], k + 1):
                u |= {c.get("origin") for c in builds[j][1][f]["candidates"]
                      if _vkey(c["value"]) == _vkey(sel)}
                if since is None and len(u) >= 2:
                    since = builds[j][0]
            row[f] = since
        for f in ("executives", "investors"):
            keys = _member_keys(f, outs[f])
            prevkeys = set(_member_keys(f, prev[f])) if prev is not None else set()
            mstart[f] = {m: (mstart[f].get(m, k) if m in prevkeys else k) for m in keys}
            if not keys:
                row[f] = None
                continue
            reach = []
            for m in keys:
                u, since = set(), None
                for j in range(mstart[f][m], k + 1):
                    u |= {c.get("origin") for c in _member_cands(f, builds[j][1][f]["candidates"], m)}
                    if len(u) >= 2:
                        since = j
                        break
                reach.append(since)
            row[f] = None if any(x is None for x in reach) else builds[max(reach)][0]
        res.append(row)
        prev = outs
    return res


# ---------------------------------------------------------------- /values (D-87)

def values_at4(gathered, true_at: str) -> dict:
    """gathered: [(build_no, url, true_from, candidates)] (stage-3 holding rule)."""
    vs = S3.apply_versions(gathered)
    cands = [c for v in vs if v.holds(true_at) for c in v.cands]
    outs = outcomes4(cands)
    return {f: {"value": o["value"], "true_from": o["true_from"] if o["value"] is not None else None,
                "citations": o["citations"], "origins": o["origins"],
                "corroborated": o["corroborated"]} for f, o in outs.items()}
