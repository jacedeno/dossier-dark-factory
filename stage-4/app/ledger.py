"""Per-call reservations of a build's units (stage-1.md §9; stage-4.md "Batches", "Restarts"; decisions D-18,
D-91, D-94).

Every provider call reserves its full cost before it is sent: against the build's cap of 80 units and,
for a batch's build, against what is left of the batch's budget. The reservation is counted at once in
the build's, the dossier's and the batch's ``spent_units`` and written to the store before the call goes
out; a call the provider refuses (an error status) releases it, a call that succeeds or is lost (timeout,
connection failure) keeps it. So after an abrupt stop every unit a provider billed is counted, and at
most the calls in flight at the stop are counted without having been billed.

A batch sets aside one unit for each build it starts, in request order while its budget lasts, so every
build can make its domain search; that search draws from its build's set-aside, and what a build has not
drawn returns to the batch when it ends.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from app.state import Batch, BuildRecord, Dossier, State

BUILD_CAP = 80  # units one build may spend (stage-1.md §9)


@dataclass(frozen=True)
class Reservation:
    cost: int
    set_aside: bool = False  # drawn from the build's set-aside in its batch


class Spending(Protocol):
    def reserve(self, cost: int, domain_search: bool = False) -> Reservation | None:
        """Reserve ``cost`` units for one call, or ``None`` when the build's cap or the batch's budget has no room."""
        ...

    def release(self, reservation: Reservation) -> None:
        """Give back a call's reservation: the provider refused it, so it cost nothing."""
        ...


class Ledger:
    """The reservations of one build, durable in the state's store."""

    def __init__(self, state: State, dossier: Dossier, record: BuildRecord, batch: Batch | None = None) -> None:
        self._state = state
        self._dossier = dossier
        self._record = record
        self._batch = batch

    def reserve(self, cost: int, domain_search: bool = False) -> Reservation | None:
        if self._record.units + cost > BUILD_CAP:
            return None
        batch = self._batch
        set_aside = False
        if batch is not None:
            set_aside = domain_search and batch.set_aside.get(self._dossier.domain, 0) >= cost
            if not set_aside and batch.free_units() < cost:
                return None
            if set_aside:
                batch.set_aside[self._dossier.domain] -= cost
        self._apply(cost)
        return Reservation(cost, set_aside)

    def release(self, reservation: Reservation) -> None:
        if reservation.set_aside and self._batch is not None:
            self._batch.set_aside[self._dossier.domain] = self._batch.set_aside.get(self._dossier.domain, 0) + \
                reservation.cost
        self._apply(-reservation.cost)

    def finish(self) -> None:
        """The build has ended: what it did not draw of its set-aside returns to the batch."""
        if self._batch is not None:
            self._batch.set_aside.pop(self._dossier.domain, None)

    def _apply(self, units: int) -> None:
        self._record.units += units
        self._dossier.spent_units += units
        batches = []
        if self._batch is not None:
            self._batch.spent_units += units
            batches.append(self._batch)
        self._state.save(dossiers=[self._dossier], builds=[(self._dossier, self._record)], batches=batches)
