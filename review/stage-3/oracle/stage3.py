"""Reviewer's independent implementation of the stage-3 additions: the two times per value
(`true_from`, D-61), executives (Appendix A per title, D-63), history typing (D-64), page versions
and the holding rule (D-66), and the `/values` selection.

Written from `stage-3.md` and brief decisions D-61..D-70 only. Appendix A support and the stage-2
selection rule are the reviewer's earlier oracles, reused unchanged. Pure standard library, no I/O.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import date, datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-2", "oracle"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "stage-1", "oracle"))
import appendix_a as A  # noqa: E402
from stage2 import (_vkey, collapse, field_outcome, header_block, header_value,  # noqa: E402
                    page_kind, page_published, rank, rank_key, sentences, split_header)

SIX = A.FIELDS
FIELDS7 = SIX + ("executives",)
TITLES = ("cfo", "coo", "cto")
TITLE_PHRASES = {
    "cfo": ["chief financial officer", "CFO"],
    "coo": ["chief operating officer", "COO"],
    "cto": ["chief technology officer", "CTO"],
}
TITLE_LABEL = {"cfo": "Chief Financial Officer", "coo": "Chief Operating Officer",
               "cto": "Chief Technology Officer"}

_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


# ---------------------------------------------------------------- dates

def valid_date(s) -> str | None:
    """`YYYY-MM-DD`, ASCII digits, a real calendar date; the string itself, else None."""
    if not isinstance(s, str) or not _DATE.match(s):
        return None
    try:
        date(int(s[0:4]), int(s[5:7]), int(s[8:10]))
    except ValueError:
        return None
    return s


def utc_date_of_stamp(stamp) -> str:
    secs = stamp.instant[0]
    return datetime.fromtimestamp(secs, tz=timezone.utc).date().isoformat()


def page_true_from(text: str) -> str | None:
    """D-61: Effective from the header block (first occurrence, trimmed) when it is a valid
    date; else the UTC date of a valid Published; else None."""
    hb = header_block(text)
    eff = header_value(hb, "Effective")
    if eff is not None and valid_date(eff):
        return eff
    pub = page_published(hb)
    if pub is not None:
        return utc_date_of_stamp(pub)
    return None


# ---------------------------------------------------------------- executives (D-63)

def _person_values(s: str, domain: str, phrases: list[str]) -> list[str]:
    """A.4 `ceo` format with the given statement phrases taken out instead of the ceo ones."""
    mask = [False] * len(s)
    for p in [A.company_name(domain)] + phrases:
        for i, j in A.find_phrase(s, p):
            for k in range(i, j):
                mask[k] = True
    t = "".join("\x00" if mask[k] else ch for k, ch in enumerate(s))
    res, i, n = [], 0, len(t)
    while i < n:
        end = A._cap_word_at(t, i)
        if end == -1:
            i += 1
            continue
        ends = [end]
        while ends[-1] < n and t[ends[-1]] == " ":
            nxt = A._cap_word_at(t, ends[-1] + 1)
            if nxt == -1:
                break
            ends.append(nxt)
        if len(ends) in (2, 3):
            res.append(t[i:ends[-1]])
        i = ends[-1]
    return res


def title_supported(excerpt: str, title: str, domain: str):
    """The single person the excerpt supports for `title`, or None (Appendix A, A.2 with the
    title's statement phrases)."""
    s = collapse(excerpt).strip()
    if not A.is_single_sentence(s) or not A.names_company(s, domain):
        return None
    phrases = TITLE_PHRASES[title]
    if not any(A.find_phrase(s, p) for p in phrases) or A.has_negation(s):
        return None
    vals = _person_values(s, domain, phrases)
    if not vals or len(set(vals)) != 1:
        return None
    return vals[0]


# ---------------------------------------------------------------- candidates per page

def page_candidates3(text: str, url: str, domain: str, provider: str | None = None) -> list[dict]:
    """Every candidate one page's browser text yields, six fields and executives, each with
    the page's `true_from`. Executives candidates carry `field: executives` and `title`."""
    hb = header_block(text)
    _, prose = split_header(text)
    kind = page_kind(hb, url, domain)
    pub = page_published(hb)
    pub_text = None if pub is None else pub.text
    tf = page_true_from(text)
    out, seen = [], set()
    for s in sentences(prose):
        ex = collapse(s).strip()
        for f in SIX:
            v = A.supported_value(s, f, domain)
            if v is None or (f, None, _vkey(v)) in seen:
                continue
            seen.add((f, None, _vkey(v)))
            out.append({"field": f, "value": v, "url": url, "excerpt": ex, "provider": provider,
                        "kind": kind, "published_at": pub_text, "true_from": tf})
        for t in TITLES:
            v = title_supported(s, t, domain)
            if v is None or ("executives", t, _vkey(v)) in seen:
                continue
            seen.add(("executives", t, _vkey(v)))
            out.append({"field": "executives", "title": t, "value": v, "url": url, "excerpt": ex,
                        "provider": provider, "kind": kind, "published_at": pub_text,
                        "true_from": tf})
    return out


# ---------------------------------------------------------------- field outcomes

def outcome6(cands: list[dict]) -> dict:
    o = field_outcome(cands)
    o["true_from"] = o["candidates"][0].get("true_from") if o["candidates"] else None
    return o


def outcome_exec(cands: list[dict]) -> dict:
    """Value, status, citations, candidates and true_from of `executives` from its candidates."""
    members, cits, ordered, tfs, contested = [], [], [], [], False
    for t in TITLES:
        r = rank([c for c in cands if c.get("title") == t])
        if not r:
            continue
        name = r[0]["value"]
        members.append({"title": t, "name": name})
        tfs.append(r[0].get("true_from"))
        if len({_vkey(c["value"]) for c in r}) > 1:
            contested = True
        ordered.extend(dict(c, selected=(i == 0)) for i, c in enumerate(r))
    for m in members:
        for c in ordered:
            if c["title"] == m["title"] and _vkey(c["value"]) == _vkey(m["name"]):
                cits.append({"url": c["url"], "excerpt": c["excerpt"], "provider": c.get("provider")})
    if not members:
        return {"value": None, "status": "unknown", "citations": [], "candidates": [],
                "true_from": None, "member_true_from": {}}
    tf = None if any(x is None for x in tfs) else max(tfs)
    return {"value": members, "status": "contested" if contested else "known", "citations": cits,
            "candidates": ordered, "true_from": tf,
            "member_true_from": {m["title"]: x for m, x in zip(members, tfs)}}


def outcomes(cands: list[dict]) -> dict:
    """{field: outcome} for all seven fields from a flat candidate list."""
    out = {f: outcome6([c for c in cands if c["field"] == f]) for f in SIX}
    out["executives"] = outcome_exec([c for c in cands if c["field"] == "executives"])
    return out


def value_key(field: str, v):
    """D-37/D-63 equality of selected values."""
    if v is None:
        return None
    if field == "executives":
        return tuple((m["title"], m["name"]) for m in v)
    return _vkey(v)


# ---------------------------------------------------------------- history typing (D-64)

def entry_type(field: str, old: dict | None, new: dict) -> str | None:
    """Type of the entry a ready build adds for `field`: None (no entry), "initial" only when
    `old` is None (first ready build) and the new value is not null, else "change" or
    "correction". `old`/`new` are outcomes with value, true_from (and member_true_from)."""
    if old is None:
        return "initial" if new["value"] is not None else None
    ov, nv = old["value"], new["value"]
    if value_key(field, ov) == value_key(field, nv):
        return None
    if field != "executives":
        if ov is not None and nv is not None and old["true_from"] is not None \
                and new["true_from"] is not None and new["true_from"] <= old["true_from"]:
            return "correction"
        return "change"
    om = {m["title"]: m["name"] for m in (ov or [])}
    nm = {m["title"]: m["name"] for m in (nv or [])}
    otf, ntf = old.get("member_true_from") or {}, new.get("member_true_from") or {}
    differing = [t for t in TITLES if (t in om) != (t in nm) or (t in om and om[t] != nm[t])]
    if not differing:
        return None

    def counts(t):
        return (t in om and t in nm and otf.get(t) is not None and ntf.get(t) is not None
                and ntf[t] <= otf[t])
    return "correction" if all(counts(t) for t in differing) else "change"


def history_after(builds_outcomes: list[tuple[str, dict]]) -> tuple[dict, list]:
    """Expected history and feed of one dossier from its ready builds in order.
    builds_outcomes: [(build_time_text, {field: outcome})]. Returns ({field: [entry]},
    [feed entry without seq/domain]) with entries as the spec's history entries."""
    hist = {f: [] for f in FIELDS7}
    feed = []
    cur: dict | None = None   # selected outcome per field before the build; None before first ready
    for t, outs in builds_outcomes:
        for f in FIELDS7:
            new = outs[f]
            old = None if cur is None else cur[f]   # unknown so far -> value None -> "change"
            ty = entry_type(f, old, new)
            if ty is None:
                continue
            hist[f].append({"type": ty, "value": new["value"], "true_from": new["true_from"],
                            "learned_at": t,
                            "citations": new["citations"] if new["value"] is not None else []})
            if ty != "initial":
                feed.append({"field": f, "type": ty, "from": None if old is None else old["value"],
                             "to": new["value"], "true_from": new["true_from"], "learned_at": t})
        cur = {f: outs[f] for f in FIELDS7}
    return hist, feed


# ---------------------------------------------------------------- page versions (D-66)

class Version:
    __slots__ = ("url", "true_from", "cands", "build", "end", "alive")

    def __init__(self, url, true_from, cands, build):
        self.url, self.true_from, self.cands, self.build = url, true_from, cands, build
        self.end = None
        self.alive = True

    def holds(self, d: str) -> bool:
        return (self.alive and self.true_from is not None and self.true_from <= d
                and (self.end is None or d < self.end))


def apply_versions(gathered: list[tuple[int, str, str | None, list]]) -> list[Version]:
    """gathered: [(build_no, url, true_from, candidates)] in build order (only ready builds whose
    time is at or before as_of). Literal spec rule: a later version replaces every earlier
    version of its URL whose true_from is on or after its own; the latest earlier version it
    does not replace stops holding on its true_from; null true_from replaces every earlier
    version and holds on no date."""
    by_url: dict[str, list[Version]] = {}
    allv = []
    for b, url, tf, cands in gathered:
        v = Version(url, tf, cands, b)
        prev = [p for p in by_url.get(url, []) if p.alive]
        if tf is None:
            for p in prev:
                p.alive = False
        else:
            for p in prev:
                if p.true_from is not None and p.true_from >= tf:
                    p.alive = False
            rest = [p for p in prev if p.alive]
            if rest:
                last = rest[-1]  # latest earlier version it does not replace
                if last.true_from is not None:
                    last.end = tf if last.end is None else min(last.end, tf)
        by_url.setdefault(url, []).append(v)
        allv.append(v)
    return allv


def values_at(gathered, true_at: str) -> dict:
    """{field: {"value", "true_from", "citations"}} per the /values rule."""
    vs = apply_versions(gathered)
    cands = [c for v in vs if v.holds(true_at) for c in v.cands]
    outs = outcomes(cands)
    return {f: {"value": o["value"], "true_from": o["true_from"] if o["value"] is not None else None,
                "citations": o["citations"]} for f, o in outs.items()}


__all__ = ["SIX", "FIELDS7", "TITLES", "TITLE_LABEL", "valid_date", "page_true_from",
           "title_supported", "page_candidates3", "outcome6", "outcome_exec", "outcomes",
           "value_key", "entry_type", "history_after", "apply_versions", "values_at", "rank",
           "rank_key", "_vkey", "collapse", "sentences", "split_header"]
