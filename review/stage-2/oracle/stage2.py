"""Reviewer's independent implementation of the stage-2 additions: page kind and publication
time (header lines), candidates per page, the selection rule and status.

Written from `stage-2.md` and brief decisions D-34..D-39 only. Appendix A support is the
stage-1 oracle (`review/stage-1/oracle/appendix_a.py`), reused unchanged. Pure standard
library, no I/O.
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                                "stage-1", "oracle"))
from appendix_a import (FIELDS, collapse, sentences, split_header,  # noqa: E402,F401
                        supported_value, supports)

KINDS = ("own", "filing", "news", "aggregator")
AUTHORITY = {"own": 2, "filing": 2, "news": 1, "aggregator": 0, None: 0}
PROVIDER_ORDER = {"nimble": 0, "tavily": 1, "kernel": 2, "browserbase": 3}


# ---------------------------------------------------------------- domain normalisation (§4)

def norm_host(host: str) -> str:
    h = host.strip().lower()
    if h.endswith("."):
        h = h[:-1]
    if h.startswith("www."):
        h = h[4:]
    return h


def url_host(url: str) -> str:
    m = re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://([^/?#]*)", url)
    if not m:
        return ""
    hostport = m.group(1).rsplit("@", 1)[-1]
    if hostport.startswith("["):
        return hostport
    return hostport.split(":", 1)[0]


# ---------------------------------------------------------------- headers (D-34)

def header_value(header_lines: list[str], name: str):
    """First occurrence of `Name:` in the header block, its value trimmed; None if absent."""
    for line in header_lines:
        if line.startswith(name + ":"):
            return line[len(name) + 1:].strip()
    return None


def header_block(text: str) -> list[str]:
    """D-34: the lines before the first empty line (whitespace-only counts as empty)."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.strip() == "":
            return lines[:i]
    return lines


# ---------------------------------------------------------------- RFC 3339 (D-35)

RFC3339 = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2}):(\d{2})(\.\d+)?([Zz]|([+-])(\d{2}):(\d{2}))$")


@dataclass(frozen=True)
class Stamp:
    instant: tuple     # (UTC epoch seconds, fractional digits padded to 30): exact ordering
    text: str          # output form per D-35: own offset, Z as +00:00, fraction only if non-zero


def parse_rfc3339(s: str):
    m = RFC3339.match(s)
    if not m:
        return None
    y, mo, d, hh, mi, ss = (int(m.group(i)) for i in range(1, 7))
    frac = (m.group(7) or "")[1:]
    if hh > 23 or mi > 59 or ss > 59:
        return None
    if m.group(8) in ("Z", "z"):
        off, off_text = timedelta(0), "+00:00"
    else:
        oh, om = int(m.group(10)), int(m.group(11))
        if oh > 23 or om > 59:
            return None
        off = timedelta(hours=oh, minutes=om) * (1 if m.group(9) == "+" else -1)
        off_text = f"{m.group(9)}{m.group(10)}:{m.group(11)}"
    try:
        local = datetime(y, mo, d, hh, mi, ss, tzinfo=timezone.utc)
    except ValueError:
        return None
    secs = int((local - off).timestamp())
    digits = frac.rstrip("0")
    out = f"{y:04d}-{mo:02d}-{d:02d}T{hh:02d}:{mi:02d}:{ss:02d}"
    if digits:
        out += "." + digits
    return Stamp((secs, digits.ljust(30, "0")), out + off_text)


def instant_of(text):
    st = parse_rfc3339(text) if isinstance(text, str) else None
    return None if st is None else st.instant


# ---------------------------------------------------------------- page kind (D-36)

def page_kind(header_lines: list[str], url: str, domain: str) -> str:
    k = header_value(header_lines, "Kind")
    if k in KINDS:
        return k
    return "own" if norm_host(url_host(url)) == norm_host(domain) else "aggregator"


def page_published(header_lines: list[str]):
    p = header_value(header_lines, "Published")
    return None if p is None else parse_rfc3339(p)


# ---------------------------------------------------------------- candidates (D-37)

def page_candidates(text: str, url: str, domain: str, provider: str | None = None) -> list[dict]:
    """Candidates one page's browser text yields: one per distinct (field, value), with the
    first supporting prose sentence as excerpt."""
    header = header_block(text)
    _, prose = split_header(text)
    kind = page_kind(header, url, domain)
    pub = page_published(header)
    out, seen = [], set()
    for s in sentences(prose):
        for f in FIELDS:
            v = supported_value(s, f, domain)
            if v is None or (f, _vkey(v)) in seen:
                continue
            seen.add((f, _vkey(v)))
            out.append({"field": f, "value": v, "url": url, "excerpt": collapse(s).strip(),
                        "provider": provider, "kind": kind,
                        "published_at": None if pub is None else pub.text})
    return out


def _vkey(v):
    return ("s", v.strip()) if isinstance(v, str) else ("i", v)


# ---------------------------------------------------------------- rule and status (D-38)

def rank_key(c: dict):
    inst = instant_of(c.get("published_at")) if c.get("published_at") else None
    # higher authority first; within authority: with time before without, later first
    has = 0 if inst is not None else 1
    # later first: negate seconds; fraction digits inverted per digit
    neg = (-inst[0], "".join(str(9 - int(ch)) for ch in inst[1])) if inst is not None else (0, "")
    v = c["value"]
    vk = (0, v, "") if isinstance(v, int) and not isinstance(v, bool) else (1, 0, str(v).strip())
    return (-AUTHORITY.get(c.get("kind"), 0), has, neg, c["url"],
            PROVIDER_ORDER.get(c.get("provider"), 9), vk)


def rank(cands: list[dict]) -> list[dict]:
    return sorted(cands, key=rank_key)


def field_outcome(cands: list[dict]) -> dict:
    r = rank(cands)
    if not r:
        return {"value": None, "status": "unknown", "citations": [], "candidates": []}
    sel = r[0]["value"]
    distinct = {_vkey(c["value"]) for c in r}
    cits = [{"url": c["url"], "excerpt": c["excerpt"], "provider": c.get("provider")}
            for c in r if _vkey(c["value"]) == _vkey(sel)]
    return {"value": sel, "status": "known" if len(distinct) == 1 else "contested",
            "citations": cits,
            "candidates": [dict(c, selected=(i == 0)) for i, c in enumerate(r)]}
