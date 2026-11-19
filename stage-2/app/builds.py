"""Running builds in the background (stage-1.md §8 Builds, decision D-21).

A build belongs to the dossier object it started for. Reset and import replace the state and cancel
its builds; a build of a replaced state may still be finishing, but it only ever writes to its own
dossier object, which no request can see any more.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Protocol

from app.clock import format_timestamp
from app.state import Dossier

log = logging.getLogger("dossier.builds")


@dataclass
class BuildOutcome:
    """What a build found: whether any provider call succeeded, and the six fields it decided from its candidates."""

    succeeded: bool
    fields: dict[str, dict[str, Any]] = field(default_factory=dict)


class Researcher(Protocol):
    async def research(self, domain: str, spend: Callable[[int], None], retrieved_at: str) -> BuildOutcome:
        """Research one company; ``spend`` is called with the units of each provider call as it is made.

        ``retrieved_at`` is the build's time, given to every candidate it gathers.
        """
        ...


def start_build(dossier: Dossier, started_at: datetime, researcher: Researcher) -> None:
    """Mark the dossier building and run its build in the background."""
    dossier.state = "building"
    dossier.build_task = asyncio.get_running_loop().create_task(_run(dossier, started_at, researcher))


async def _run(dossier: Dossier, started_at: datetime, researcher: Researcher) -> None:
    def spend(units: int) -> None:
        dossier.spent_units += units

    researched_at = format_timestamp(started_at)
    try:
        outcome = await researcher.research(dossier.domain, spend, researched_at)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("build of %s raised", dossier.domain)
        outcome = BuildOutcome(succeeded=False)
    finally:
        dossier.build_task = None
    if outcome.succeeded:
        dossier.fields = outcome.fields
        dossier.researched_at = researched_at
        dossier.state = dossier.completed_state = "ready"
    else:
        dossier.state = dossier.completed_state = "failed"
