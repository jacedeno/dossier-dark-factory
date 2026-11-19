"""What a page's header says about it: its kind and its publication time (stage-2.md "Page kind and
publication time", decisions D-34 to D-36).

A pure module: no I/O, no state.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

from app.domains import normalise_host
from app.support import split_page

KINDS = ("own", "filing", "news", "aggregator")

_DATE_TIME = re.compile(
    r"(?P<year>[0-9]{4})-(?P<month>[0-9]{2})-(?P<day>[0-9]{2})[Tt]"
    r"(?P<hour>[0-9]{2}):(?P<minute>[0-9]{2}):(?P<second>[0-9]{2})(?P<fraction>\.[0-9]+)?"
    r"(?P<offset>[Zz]|(?P<sign>[+-])(?P<off_hour>[0-9]{2}):(?P<off_minute>[0-9]{2}))"
)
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


def header_value(header_lines: list[str], name: str) -> str | None:
    """The value of the first header line called ``name``, without surrounding whitespace (D-34)."""
    for line in header_lines:
        line_name, _, value = line.partition(":")
        if line_name == name:
            return value.strip()
    return None


def fallback_kind(url: str, domain: str) -> str:
    """``own`` when the URL's host, normalised as a domain is, is the company's domain; else ``aggregator`` (D-36)."""
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        host = ""
    return "own" if normalise_host(host) == domain else "aggregator"


@dataclass(frozen=True)
class PageMeta:
    kind: str
    published: Published | None


def page_meta(text: str, url: str, domain: str) -> PageMeta:
    """The kind and publication time a page's text gives it, for the company with this normalised domain."""
    header, _ = split_page(text)
    kind = header_value(header, "Kind")
    published = header_value(header, "Published")
    return PageMeta(kind=kind if kind in KINDS else fallback_kind(url, domain),
                    published=parse_published(published) if published is not None else None)
