"""Candidates and the selection rule (stage-2.md "Candidates", "The selection rule", "Status";
decisions D-37 to D-39, D-46).

A pure module: no I/O, no state. A build turns every page it read into candidates with
:func:`page_candidates` (and, for a research claim whose page it could not read, :func:`claim_candidate`);
:func:`decide_fields` then ranks each field's candidates and derives its value, status and citations.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.pages import fallback_kind, page_meta, parse_published
from app.support import FIELDS, Value, headcount_range, sentences, split_page, supported_values

MAX_EXCERPT = 500
# Rank of each kind's authority, highest first; an imported candidate's null kind has aggregator's.
AUTHORITY = {"own": 0, "filing": 0, "news": 1, "aggregator": 2, None: 2}
PROVIDER_ORDER = ("nimble", "tavily", "kernel", "browserbase")


@dataclass(frozen=True)
class Candidate:
    """One value for one field, supported by one excerpt of one page."""

    field: str
    value: Value
    url: str
    excerpt: str
    provider: str
    kind: str | None
    published_at: str | None  # RFC 3339 as the API shows it, or None
    retrieved_at: str

    def to_json(self, selected: bool) -> dict[str, Any]:
        return {"value": self.value, "url": self.url, "excerpt": self.excerpt, "provider": self.provider,
                "kind": self.kind, "published_at": self.published_at, "retrieved_at": self.retrieved_at,
                "selected": selected}


def same_value(value: Value) -> Value:
    """The form in which two values compare: strings without surrounding whitespace."""
    return value.strip() if isinstance(value, str) else value


def rank_key(candidate: Candidate) -> tuple[Any, ...]:
    """Sort key of the selection rule: authority, recency, URL, provider, value -- highest ranked first."""
    published = parse_published(candidate.published_at) if candidate.published_at is not None else None
    recency: tuple[Any, ...] = (0, -published.instant) if published is not None else (1, Decimal(0))
    provider = PROVIDER_ORDER.index(candidate.provider) if candidate.provider in PROVIDER_ORDER else len(
        PROVIDER_ORDER)
    value = same_value(candidate.value)
    value_key = (0, value, "") if isinstance(value, int) else (1, 0, value)
    return (AUTHORITY.get(candidate.kind, AUTHORITY["aggregator"]), recency, candidate.url, provider, value_key)


def decide_field(candidates: list[Candidate]) -> dict[str, Any]:
    """One field's value, status, citations and ranked candidates, from all of its candidates."""
    ranked = sorted(candidates, key=rank_key)
    if not ranked:
        return {"value": None, "status": "unknown", "citations": [], "candidates": []}
    selected = same_value(ranked[0].value)
    values = {same_value(c.value) for c in ranked}
    citations = [{"url": c.url, "excerpt": c.excerpt, "provider": c.provider}
                 for c in ranked if same_value(c.value) == selected]
    return {
        "value": selected,
        "status": "known" if len(values) == 1 else "contested",
        "citations": citations,
        "candidates": [c.to_json(index == 0) for index, c in enumerate(ranked)],
    }


def decide_fields(candidates: list[Candidate]) -> dict[str, dict[str, Any]]:
    """The six fields from every candidate of a build (or an import)."""
    return {name: decide_field([c for c in candidates if c.field == name]) for name in FIELDS}


def page_candidates(url: str, text: str, domain: str, provider: str, retrieved_at: str) -> list[Candidate]:
    """Every candidate a page's browser text gives, one per (field, value), excerpt the first supporting sentence.

    ``provider`` served the text; ``retrieved_at`` is the build's time.
    """
    meta = page_meta(text, url, domain)
    published_at = meta.published.text if meta.published is not None else None
    _, prose = split_page(text)
    found: dict[tuple[str, Value], Candidate] = {}
    for sentence in sentences(prose):
        if len(sentence) > MAX_EXCERPT:
            continue
        for field, value in supported_values(sentence, domain).items():
            key = (field, same_value(value))
            if key not in found:
                found[key] = Candidate(field, same_value(value), url, sentence, provider, meta.kind, published_at,
                                       retrieved_at)
    return list(found.values())


def claimed_value(field: str, raw: Any) -> Value | None:
    """A research answer's claimed value in the API's form for the field, or ``None`` when it has none."""
    if raw is None or isinstance(raw, bool):
        return None
    if field in ("founded_year", "funding_total"):
        if isinstance(raw, float) and raw.is_integer():
            return int(raw)
        if isinstance(raw, int):
            return raw
        if isinstance(raw, str) and raw.strip().isdigit():
            return int(raw.strip())
        return None
    if field == "headcount_range":
        if isinstance(raw, int) and raw >= 1:
            return headcount_range(raw)
        return raw.strip() if isinstance(raw, str) and raw.strip() else None
    return raw.strip() if isinstance(raw, str) and raw.strip() else None


def claim_candidate(field: str, raw_value: Any, url: str, excerpt: str, domain: str,
                    retrieved_at: str) -> Candidate | None:
    """A research claim whose cited page was not read: a candidate when its excerpt alone supports the claim (D-39).

    It has no header to read, so its kind comes from its URL's host and it has no publication time.
    """
    value = claimed_value(field, raw_value)
    excerpt = excerpt.strip()
    if value is None or not 1 <= len(excerpt) <= MAX_EXCERPT:
        return None
    if supported_values(excerpt, domain).get(field) != value:
        return None
    return Candidate(field, value, url, excerpt, "nimble", fallback_kind(url, domain), None, retrieved_at)
