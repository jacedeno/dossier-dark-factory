"""Domain normalisation and validation (stage-1.md §4 Domains)."""

from __future__ import annotations

import re

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
MAX_LENGTH = 253


def normalise_domain(raw: str) -> str | None:
    """The normalised domain, or ``None`` when it is not a valid host name after normalisation."""
    domain = raw.strip().lower()
    if domain.endswith("."):
        domain = domain[:-1]
    if domain.startswith("www."):
        domain = domain[4:]
    if len(domain) > MAX_LENGTH:
        return None
    labels = domain.split(".")
    if len(labels) < 2 or not all(_LABEL.fullmatch(label) for label in labels):
        return None
    return domain
