"""Candidates and the selection rule (stage-2.md "Candidates", "The selection rule", "Status";
stage-3.md "Two times per value", "Executives"; stage-4.md "Origins", "Investors"; decisions D-37 to D-39, D-46,
D-61 to D-63, D-84, D-85).

A pure module: no I/O, no state. A build turns every page it read into candidates with
:func:`page_candidates` (and, for a research claim whose page it could not read, :func:`claim_candidate`);
:func:`decide_fields` then ranks each field's candidates and derives its value, status, ``true_from`` and
citations. A field's ``learned_at`` depends on the dossier's history and is filled in by
:mod:`app.timeline`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.lineage import url_host
from app.pages import fallback_kind, page_meta, parse_published
from app.support import (EXECUTIVES, FIELDS, INVESTORS, TITLES, Value, headcount_range, sentences, split_page,
                         supported_executives, supported_investors, supported_values)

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
    true_from: str | None = None  # YYYY-MM-DD, the page's (D-61)
    learned_at: str | None = None  # the first ready build that gathered the same candidate (D-62)
    title: str | None = None  # executives only: cfo, coo or cto
    origin: str | None = None  # the origin of its page (stage-4.md "Origins"); None: the host of its URL

    @property
    def source(self) -> str:
        """The candidate's origin; one recorded without an origin takes the normalised host of its URL."""
        return self.origin if self.origin is not None else url_host(self.url)

    def key(self) -> tuple[Any, ...]:
        """What makes two candidates "the same" for ``learned_at``: field (and title), value, URL, provider."""
        return (self.field, self.title, same_value(self.value), self.url, self.provider)

    def to_json(self, selected: bool) -> dict[str, Any]:
        head: dict[str, Any] = {"title": self.title} if self.title is not None else {}
        return {**head, "value": self.value, "url": self.url, "excerpt": self.excerpt, "provider": self.provider,
                "kind": self.kind, "published_at": self.published_at, "retrieved_at": self.retrieved_at,
                "true_from": self.true_from, "learned_at": self.learned_at, "origin": self.source,
                "selected": selected}

    @staticmethod
    def from_json(field: str, entry: dict[str, Any]) -> "Candidate":
        """The candidate a :meth:`to_json` object describes (``selected`` is derived again, so it is dropped)."""
        return Candidate(field, entry["value"], entry["url"], entry["excerpt"], entry["provider"], entry["kind"],
                         entry["published_at"], entry["retrieved_at"], entry.get("true_from"),
                         entry.get("learned_at"), entry.get("title"), entry.get("origin"))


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


def unknown_field() -> dict[str, Any]:
    return {"value": None, "status": "unknown", "true_from": None, "learned_at": None, "citations": [],
            "candidates": [], "origins": [], "corroborated": False, "corroborated_since": None}


def origin_keys(member_candidates: list[list[Candidate]]) -> dict[str, Any]:
    """``origins`` and ``corroborated`` from each member's candidates (stage-4.md "Origins").

    ``corroborated_since`` depends on the dossier's builds and is filled in by :mod:`app.corroboration`.
    """
    origins = sorted({c.source for found in member_candidates for c in found})
    corroborated = bool(member_candidates) and all(len({c.source for c in found}) >= 2 for found in member_candidates)
    return {"origins": origins, "corroborated": corroborated, "corroborated_since": None}


def member_keys(name: str, field: dict[str, Any]) -> list[Any]:
    """The members of a decided field: its selected value; ``(title, name)`` per executive; each investor name."""
    value = field["value"]
    if value is None:
        return []
    if name == EXECUTIVES:
        return [(m["title"], m["name"]) for m in value]
    if name == INVESTORS:
        return list(value)
    return [value]


def member_candidates(name: str, key: Any, candidates: list[Candidate]) -> list[Candidate]:
    """A member's candidates: those with its value (with its title and name for ``executives``)."""
    if name == EXECUTIVES:
        title, person = key
        return [c for c in candidates if c.field == name and c.title == title and same_value(c.value) == person]
    return [c for c in candidates if c.field == name and same_value(c.value) == key]


def _citation(candidate: Candidate) -> dict[str, str]:
    return {"url": candidate.url, "excerpt": candidate.excerpt, "provider": candidate.provider}


def decide_field(candidates: list[Candidate]) -> dict[str, Any]:
    """One field's value, status, ``true_from``, citations and ranked candidates, from all of its candidates.

    ``learned_at`` is left ``None``: it comes from the dossier's history (D-62).
    """
    ranked = sorted(candidates, key=rank_key)
    if not ranked:
        return unknown_field()
    selected = same_value(ranked[0].value)
    values = {same_value(c.value) for c in ranked}
    return {
        "value": selected,
        "status": "known" if len(values) == 1 else "contested",
        "true_from": ranked[0].true_from,
        "learned_at": None,
        "citations": [_citation(c) for c in ranked if same_value(c.value) == selected],
        "candidates": [c.to_json(index == 0) for index, c in enumerate(ranked)],
        **origin_keys([[c for c in ranked if same_value(c.value) == selected]]),
    }


def decide_executives(candidates: list[Candidate]) -> dict[str, Any]:
    """The ``executives`` field: the selection rule run separately over each title's candidates (stage-3.md
    "Executives").

    The value lists ``{title, name}`` for each title with a selected person, in title order; citations
    are, member by member, every candidate with the member's title and name in rank order; the field's
    ``true_from`` is the latest of its members' (``None`` when any member's is ``None``).
    """
    members: list[dict[str, str]] = []
    member_dates: list[str | None] = []
    citations: list[dict[str, str]] = []
    listed: list[dict[str, Any]] = []
    contested = False
    groups: list[list[Candidate]] = []
    for title in TITLES:
        ranked = sorted((c for c in candidates if c.title == title), key=rank_key)
        if not ranked:
            continue
        name = same_value(ranked[0].value)
        members.append({"title": title, "name": name})
        member_dates.append(ranked[0].true_from)
        contested = contested or len({same_value(c.value) for c in ranked}) > 1
        citations.extend(_citation(c) for c in ranked if same_value(c.value) == name)
        groups.append([c for c in ranked if same_value(c.value) == name])
        listed.extend(c.to_json(index == 0) for index, c in enumerate(ranked))
    if not members:
        return unknown_field()
    return {
        "value": members,
        "status": "contested" if contested else "known",
        "true_from": None if None in member_dates else max(member_dates),  # type: ignore[type-var]
        "learned_at": None,
        "citations": citations,
        "candidates": listed,
        **origin_keys(groups),
    }


def is_investor_member(candidates: list[Candidate]) -> bool:
    """Whether an investor name with these candidates is a member: one has kind ``own`` or ``filing``, or they
    have two or more distinct origins (stage-4.md "Investors")."""
    return any(c.kind in ("own", "filing") for c in candidates) or len({c.source for c in candidates}) >= 2


def earliest_true_from(candidates: list[Candidate]) -> str | None:
    """The earliest ``true_from`` that is not null among the candidates, or ``None`` when all are null."""
    dates = [c.true_from for c in candidates if c.true_from is not None]
    return min(dates) if dates else None


def decide_investors(candidates: list[Candidate]) -> dict[str, Any]:
    """The ``investors`` field (stage-4.md "Investors", D-85).

    The value is the members' names sorted by code point, or ``None`` with no member (then ``unknown``, its
    candidates still listed). Candidates are listed in rank order, ``selected`` on every member's;
    citations are, member by member in the value's order, every candidate with its name in rank order.
    A member's ``true_from`` is the earliest non-null among its candidates; the field's is the latest
    member's, ``None`` when any member's is ``None``.
    """
    ranked = sorted(candidates, key=rank_key)
    by_name: dict[str, list[Candidate]] = {}
    for candidate in ranked:
        by_name.setdefault(str(same_value(candidate.value)), []).append(candidate)
    members = sorted(name for name, found in by_name.items() if is_investor_member(found))
    listed = [c.to_json(str(same_value(c.value)) in members) for c in ranked]
    if not members:
        return {**unknown_field(), "candidates": listed}
    member_dates = [earliest_true_from(by_name[name]) for name in members]
    return {
        "value": members,
        "status": "known",
        "true_from": None if None in member_dates else max(member_dates),  # type: ignore[type-var]
        "learned_at": None,
        "citations": [_citation(c) for name in members for c in by_name[name]],
        "candidates": listed,
        **origin_keys([by_name[name] for name in members]),
    }


def decide_fields(candidates: list[Candidate]) -> dict[str, dict[str, Any]]:
    """The eight fields from every candidate of a build (or an import), in the order of ALL_FIELDS."""
    fields = {name: decide_field([c for c in candidates if c.field == name]) for name in FIELDS}
    fields[EXECUTIVES] = decide_executives([c for c in candidates if c.field == EXECUTIVES])
    fields[INVESTORS] = decide_investors([c for c in candidates if c.field == INVESTORS])
    return fields


def page_candidates(url: str, text: str, domain: str, provider: str, retrieved_at: str) -> list[Candidate]:
    """Every candidate a page's browser text gives, one per (field, value), one per (title, name) for
    ``executives`` and one per investor name, excerpt the first supporting sentence.

    ``provider`` served the text; ``retrieved_at`` is the build's time.
    """
    meta = page_meta(text, url, domain)
    published_at = meta.published.text if meta.published is not None else None
    _, prose = split_page(text)
    found: dict[tuple[str, str | None, Value], Candidate] = {}

    def add(field: str, title: str | None, value: Value, sentence: str) -> None:
        key = (field, title, same_value(value))
        if key not in found:
            found[key] = Candidate(field, same_value(value), url, sentence, provider, meta.kind, published_at,
                                   retrieved_at, meta.true_from, None, title)

    for sentence in sentences(prose):
        if len(sentence) > MAX_EXCERPT:
            continue
        for field, value in supported_values(sentence, domain).items():
            add(field, None, value, sentence)
        for title, name in supported_executives(sentence, domain).items():
            add(EXECUTIVES, title, name, sentence)
        for name in supported_investors(sentence, domain):
            add(INVESTORS, None, name, sentence)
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

    It has no header to read, so its kind comes from its URL's host, it has no publication time and no
    ``true_from`` (D-61), and its origin is the host of its URL (D-82).
    """
    value = claimed_value(field, raw_value)
    excerpt = excerpt.strip()
    if value is None or not 1 <= len(excerpt) <= MAX_EXCERPT:
        return None
    if supported_values(excerpt, domain).get(field) != value:
        return None
    return Candidate(field, value, url, excerpt, "nimble", fallback_kind(url, domain), None, retrieved_at,
                     origin=url_host(url))
