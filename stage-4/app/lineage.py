"""Who stands behind a page: its lineage header lines, its kind for a company, and its origin
(stage-4.md "Lineage header lines", "Own pages", "Origins"; decisions D-79 to D-82).

A pure module: no I/O, no state. Origin resolution may need the page's original (the page its
``Canonical`` line names), which the caller obtains through the ``fetch`` function it passes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable
from urllib.parse import urlsplit

from app.domains import normalise_domain, normalise_host
from app.support import split_page

MAX_HOPS = 3  # rule 2 follows at most three Canonical URLs in a row
_DEFAULT_PORTS = {"http": 80, "https": 443}

Fetch = Callable[[str], Awaitable[str | None]]  # a URL's served text, or None when no provider serves a page


def header_value(header_lines: list[str], name: str) -> str | None:
    """The value of the first header line called ``name``, without surrounding whitespace (D-34)."""
    for line in header_lines:
        line_name, _, value = line.partition(":")
        if line_name == name:
            return value.strip()
    return None


def url_host(url: str) -> str:
    """The URL's host, normalised as a §4 domain is (empty when the URL has none or does not parse)."""
    try:
        return normalise_host(urlsplit(url).hostname or "")
    except ValueError:
        return ""


def _valid_canonical(raw: str) -> str | None:
    """An absolute ``http``/``https`` URL whose host normalises to a valid host name (D-79), else ``None``."""
    try:
        parts = urlsplit(raw)
        parts.port  # noqa: B018 -- raises ValueError for a port that is not a number in range
    except ValueError:
        return None
    if parts.scheme.lower() not in _DEFAULT_PORTS or normalise_domain(parts.hostname or "") is None:
        return None
    return raw


def _url_key(url: str) -> tuple[str, str, int | None, str, str] | None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if port == _DEFAULT_PORTS.get(scheme):
        port = None
    return scheme, normalise_host(parts.hostname or ""), port, parts.path or "/", parts.query


def same_url(a: str, b: str) -> bool:
    """Whether two URLs name the same page (D-80): scheme, normalised host, port (the scheme's default
    dropped), path (empty read as ``/``) and query equal; the fragment ignored; nothing else rewritten."""
    key_a, key_b = _url_key(a), _url_key(b)
    return key_a is not None and key_a == key_b


def url_key(url: str) -> object:
    """A key under which :func:`same_url` URLs are equal, for caching by URL (the URL itself when it does not parse)."""
    return _url_key(url) or url


@dataclass(frozen=True)
class Lineage:
    """What a page's header says about who publishes it (D-79)."""

    registrant: str  # the valid Registrant domain, else the normalised host of the page's own URL
    canonical: str | None  # a valid Canonical URL, or None
    first_published_by: str | None  # a valid First-Published-By domain, or None
    stated_kind: str | None  # the Kind line exactly as written, or None

    @property
    def stated_own(self) -> bool:
        return self.stated_kind == "own"


def parse_lineage(header: list[str], url: str) -> Lineage:
    """The lineage of a page with these header lines, served at ``url``."""
    raw_registrant = header_value(header, "Registrant")
    registrant = normalise_domain(raw_registrant) if raw_registrant is not None else None
    raw_first = header_value(header, "First-Published-By")
    raw_canonical = header_value(header, "Canonical")
    return Lineage(
        registrant=registrant if registrant is not None else url_host(url),
        canonical=_valid_canonical(raw_canonical) if raw_canonical is not None else None,
        first_published_by=normalise_domain(raw_first) if raw_first is not None else None,
        stated_kind=header_value(header, "Kind"),
    )


def is_lookalike(lineage: Lineage, url: str) -> bool:
    """A page stating ``Kind: own`` whose registrant is not the host of its own URL (D-81)."""
    return lineage.stated_own and lineage.registrant != url_host(url)


def company_kind(stage2_kind: str, lineage: Lineage, domain: str) -> str:
    """The kind for the company with this normalised domain (D-81): ``own`` only when the registrant is the
    company's domain, else ``aggregator``; a stated ``filing``, ``news`` or ``aggregator`` is kept."""
    return "aggregator" if stage2_kind == "own" and lineage.registrant != domain else stage2_kind


def needs_original(lineage: Lineage, url: str) -> bool:
    """Whether rule 2 applies to this page: no valid ``First-Published-By`` and a valid ``Canonical`` that is not
    its own URL."""
    return (lineage.first_published_by is None and lineage.canonical is not None
            and not same_url(lineage.canonical, url))


async def resolve_origin(url: str, header: list[str], domain: str, fetch: Fetch) -> str:
    """The origin of the page served at ``url`` with these header lines, for the company with this domain (D-82).

    Rules in order: its ``First-Published-By``; else, when its ``Canonical`` URL is not its own, the origin of
    the original at that URL by these same rules; else the company's domain for a lookalike; else its
    registrant. At most three ``Canonical`` URLs are followed in a row; where a fourth would be, or where
    ``fetch`` serves no page at the URL, the host of that URL takes the place of the original's origin.
    """
    hops = 0
    while True:
        lineage = parse_lineage(header, url)
        if lineage.first_published_by is not None:
            return lineage.first_published_by
        if needs_original(lineage, url):
            canonical = lineage.canonical
            assert canonical is not None
            if hops == MAX_HOPS:
                return url_host(canonical)
            hops += 1
            text = await fetch(canonical)
            if text is None:
                return url_host(canonical)
            url, header = canonical, split_page(text)[0]
            continue
        if is_lookalike(lineage, url):
            return domain
        return lineage.registrant
