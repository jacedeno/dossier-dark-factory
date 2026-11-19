"""From served texts to the six fields: supporting excerpts, value choice and citations (decisions D-16, D-17)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.state import unknown_fields
from app.support import FIELDS, Value, headcount_range, sentences, split_page, supported_values

MAX_EXCERPT = 500
MAX_CITATIONS = 5


@dataclass(frozen=True)
class Support:
    """One excerpt served for ``url`` that supports ``value`` for ``field``."""

    field: str
    value: Value
    url: str
    excerpt: str
    provider: str


def _supports_in(sentence_list: list[str], url: str, domain: str, provider: str) -> list[Support]:
    found = []
    for sentence in sentence_list:
        if len(sentence) > MAX_EXCERPT:
            continue
        for field, value in supported_values(sentence, domain).items():
            found.append(Support(field, value, url, sentence, provider))
    return found


def page_supports(url: str, text: str, domain: str, provider: str) -> list[Support]:
    """Supporting excerpts in the prose of a page's full served text."""
    _, prose = split_page(text)
    return _supports_in(sentences(prose), url, domain, provider)


def snippet_supports(url: str, snippet: str, complete: bool, domain: str, provider: str) -> list[Support]:
    """Supporting excerpts in a mock lite snippet, a prefix of the page's prose (decision D-31).

    A snippet shorter than the cap is the whole prose. In one at the cap, the last sentence may have been
    cut and is never read. Live snippets are not prefixes of the prose and are never passed here.
    """
    found = sentences(snippet)
    if not complete:
        found = found[:-1]
    return _supports_in(found, url, domain, provider)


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
        return raw.strip() if isinstance(raw, str) else None
    return raw.strip() if isinstance(raw, str) and raw.strip() else None


def claim_supports(field: str, raw_value: Any, url: str, excerpts: list[str], domain: str) -> list[Support]:
    """The claim's excerpts that, read alone, support exactly the claimed value."""
    value = claimed_value(field, raw_value)
    if value is None:
        return []
    found = []
    for excerpt in excerpts:
        excerpt = excerpt.strip()
        if 1 <= len(excerpt) <= MAX_EXCERPT and supported_values(excerpt, domain).get(field) == value:
            found.append(Support(field, value, url, excerpt, "nimble"))
    return found


def decide_fields(supports: list[Support]) -> dict[str, dict[str, Any]]:
    """The six fields from every supporting excerpt gathered, in the order gathered.

    A field holds the value supported by the most distinct pages, ties going to the value supported
    first, and cites only excerpts that support that value.
    """
    fields = unknown_fields()
    for name in FIELDS:
        candidates = [s for s in supports if s.field == name]
        if not candidates:
            continue
        pages: dict[Value, set[str]] = {}
        for support in candidates:
            pages.setdefault(support.value, set()).add(support.url)
        best = max(pages, key=lambda value: len(pages[value]))  # max keeps the first of equals: gathered order
        citations: list[dict[str, str]] = []
        seen: set[tuple[str, str]] = set()
        for support in candidates:
            if support.value != best or (support.url, support.excerpt) in seen:
                continue
            seen.add((support.url, support.excerpt))
            citations.append({"url": support.url, "excerpt": support.excerpt, "provider": support.provider})
            if len(citations) == MAX_CITATIONS:
                break
        fields[name] = {"value": best, "status": "known", "citations": citations}
    return fields


def known_fields(supports: list[Support]) -> set[str]:
    return {s.field for s in supports}
