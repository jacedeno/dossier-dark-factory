"""What a page's header says about it: its kind, its publication time and the date from which it says its
values hold (stage-2.md "Page kind and publication time", stage-3.md "Two times per value", stage-4.md "Own
pages"; decisions D-34 to D-36, D-61, D-81).

A pure module: no I/O, no state.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

from app.domains import normalise_host
from app.lineage import company_kind, header_value, is_lookalike, parse_lineage
from app.support import split_page

KINDS = ("own", "filing", "news", "aggregator")

_DATE_TIME = re.compile(
    r"(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})[Tt]"
    r"(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2}):(?P<second>[0-9]{2})(?P<fraction>\.[0-9]+)?"
    r"(?P<offset>[Zz]|(?P<sign>[+-])(?P<off_hour>[0-9]{2}):(?P<off_minute>[0-9]{2}))"
)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


@dataclass(frozen=True)
class Published:
    """A publication time: the instant, for comparing, and the RFC 3339 text the API shows."""

    instant: Decimal  # seconds since 1970-01-01T00:00:00Z, fraction included
    text: str


def parse_published(raw: str) -> Published | None:
    """An RFC 3339 ``date-time`` (strictly: ``T``, seconds and an offset required), or ``None`` (D-35).

    The text keeps the timestamp's own offset with ``Z`` written ``+00:00``, always shows seconds, and
    shows the fraction only when it is not zero, without trailing zeros.
    """
    match = _DATE_TIME.fullmatch(raw)
    if match is None:
        return None
    hour, minute, second = int(match["hour"]), int(match["minute"]), int(match["second"])
    if hour > 23 or minute > 59 or second > 59:
        return None
    if match["sign"] is None:
        sign, offset_text, offset = 1, "+00:00", timedelta(0)
    else:
        off_hour, off_minute = int(match["off_hour"]), int(match["off_minute"])
        if off_hour > 23 or off_minute > 59:
            return None
        sign = 1 if match["sign"] == "+" else -1
        offset_text = f"{match['sign']}{match['off_hour']}:{match['off_minute']}"
        offset = sign * timedelta(hours=off_hour, minutes=off_minute)
    try:
        moment = datetime(int(match["year"]), int(match["month"]), int(match["day"]), hour, minute, second,
                          tzinfo=timezone(offset))
    except ValueError:  # no such calendar date (or year 0)
        return None
    fraction = (match["fraction"] or "").rstrip("0")
    fraction = "" if fraction == "." else fraction
    whole = int((moment - _EPOCH) / timedelta(seconds=1))
    instant = Decimal(whole) + (Decimal(f"0{fraction}") if fraction else Decimal(0))
    text = (f"{match['year']}-{match['month']}-{match['day']}T{match['hour']}:{match['minute']}:{match['second']}"
            f"{fraction}{offset_text}")
    return Published(instant=instant, text=text)


def parse_date(raw: str) -> date | None:
    """A calendar date written exactly ``YYYY-MM-DD`` in ASCII digits, or ``None`` (D-61, D-69)."""
    if _DATE.fullmatch(raw) is None:
        return None
    try:
        return date(int(raw[0:4]), int(raw[5:7]), int(raw[8:10]))
    except ValueError:  # no such calendar date (or year 0)
        return None


def utc_date(published: Published) -> str:
    """The calendar date, in UTC, of a publication instant, written ``YYYY-MM-DD``."""
    moment = _EPOCH + timedelta(seconds=int(published.instant.to_integral_value(rounding="ROUND_FLOOR")))
    return moment.date().isoformat()


def fallback_kind(url: str, domain: str) -> str:
    """``own`` when the URL's host, normalised as a domain is, is the company's domain; else ``aggregator`` (D-36)."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        host = ""
    return "own" if normalise_host(host) == domain else "aggregator"


@dataclass(frozen=True)
class PageMeta:
    kind: str  # for the company (D-81)
    published: Published | None
    true_from: str | None  # YYYY-MM-DD
    lookalike: bool = False


def page_true_from(header: list[str], published: Published | None) -> str | None:
    """A valid ``Effective`` date; else the UTC date of the valid ``Published`` time; else ``None`` (D-61)."""
    effective = header_value(header, "Effective")
    if effective is not None and parse_date(effective) is not None:
        return effective
    return utc_date(published) if published is not None else None


def page_meta(text: str, url: str, domain: str) -> PageMeta:
    """The kind, publication time, ``true_from`` and lookalike flag a page's text gives it, for the company with
    this normalised domain.

    The kind is the stage-2 kind (stated, else from the host, D-36), then ``own`` only when the page's
    registrant is the company's domain (stage-4.md "Own pages", D-81).
    """
    header, _ = split_page(text)
    stated = header_value(header, "Kind")
    lineage = parse_lineage(header, url)
    raw_published = header_value(header, "Published")
    published = parse_published(raw_published) if raw_published is not None else None
    stage2_kind = stated if stated in KINDS else fallback_kind(url, domain)
    return PageMeta(kind=company_kind(stage2_kind, lineage, domain), published=published,
                    true_from=page_true_from(header, published), lookalike=is_lookalike(lineage, url))
