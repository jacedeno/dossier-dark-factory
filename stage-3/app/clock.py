"""The service clock (stage-1.md §3.4): only reset and POST /_test/clock move it."""

from __future__ import annotations

import re
from datetime import datetime, timezone

_RFC3339 = re.compile(
    r"(?P<date>\d{4}-\d{2}-\d{2})[Tt ](?P<time>\d{2}:\d{2}:\d{2})(?P<fraction>\.\d+)?(?P<offset>[Zz]|[+-]\d{2}:\d{2})"
)


def parse_timestamp(text: str) -> datetime | None:
    """An RFC 3339 timestamp with an explicit offset, or ``None`` when ``text`` is not one."""
    match = _RFC3339.fullmatch(text)
    if match is None:
        return None
    fraction = (match["fraction"] or "")[:7]  # at most microseconds
    offset = "+00:00" if match["offset"] in ("Z", "z") else match["offset"]
    try:
        return datetime.fromisoformat(f"{match['date']}T{match['time']}{fraction}{offset}")
    except ValueError:
        return None


def format_timestamp(moment: datetime) -> str:
    """RFC 3339 with a numeric offset; fractional seconds only when non-zero."""
    return moment.isoformat()


class Clock:
    """Follows the system time until first set; afterwards stands still until set again."""

    def __init__(self, now: datetime | None = None) -> None:
        self._now = now

    def now(self) -> datetime:
        if self._now is None:
            return datetime.now(timezone.utc)
        return self._now

    def can_move_to(self, moment: datetime) -> bool:
        """Whether ``moment`` is not earlier than the current time."""
        return moment >= self.now()

    def set(self, moment: datetime) -> None:
        self._now = moment

    @property
    def fixed(self) -> datetime | None:
        """The time the clock was last set to, or ``None`` while it follows the system time."""
        return self._now
