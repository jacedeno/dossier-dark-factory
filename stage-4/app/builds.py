"""Running builds in the background and completing them (stage-1.md §8 Builds; stage-3.md "Changes and
corrections"; decisions D-21, D-62, D-65, D-67).

A build belongs to the dossier object it started for and to the state that dossier is in. Reset and
import replace the state and cancel its builds; a build of a replaced state may still be finishing, but
it only ever writes to its own dossier object, which no request can see any more, and its state is
detached from the store.

A build's completion -- fields, candidates, build record, history entries, feed entries with their
``seq``, spent units -- is applied in one step with no await inside and written to the store as one
transaction, so no reader sees part of it and a restart sees all of it or none.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from app.candidates import decide_fields
from app.clock import format_timestamp
from app.corroboration import add_corroborated_since
from app.ledger import Ledger, Spending
from app.state import Batch, BuildRecord, Dossier, HistoryEntry, State
from app.timeline import INITIAL, PageVersion, advance, feed_entry, history_entry, with_learned_at

log = logging.getLogger("dossier.builds")


@dataclass
class BuildOutcome:
    """What a build found: whether any provider call succeeded, and what it gathered from each URL (D-65)."""

    succeeded: bool
    versions: list[PageVersion] = field(default_factory=list)


class Researcher(Protocol):
    async def research(self, domain: str, spending: Spending, retrieved_at: str) -> BuildOutcome:
        """Research one company; every provider call reserves its units through ``spending`` first.

        ``retrieved_at`` is the build's time, given to every candidate it gathers.
        """
        ...


def start_build(state: State, dossier: Dossier, started_at: datetime, researcher: Researcher,
                batch: Batch | None = None) -> BuildRecord:
    """Mark the dossier building, record the build and run it in the background, under ``batch``'s budget too
    when given (the build is then one of the batch's).

    The caller writes the dossier, the returned record and the batch to the store with its own changes.
    """
    record = BuildRecord(number=len(dossier.builds) + 1, time=format_timestamp(started_at))
    dossier.builds.append(record)
    dossier.state = "building"
    if batch is not None:
        batch.builds.append((dossier.domain, record.number))
    ledger = Ledger(state, dossier, record, batch)
    dossier.build_task = asyncio.get_running_loop().create_task(_run(state, dossier, record, researcher, ledger))
    return record


async def _run(state: State, dossier: Dossier, record: BuildRecord, researcher: Researcher, ledger: Ledger) -> None:
    try:
        outcome = await researcher.research(dossier.domain, ledger, record.time)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("build of %s raised", dossier.domain)
        outcome = BuildOutcome(succeeded=False)
    finally:
        dossier.build_task = None
        ledger.finish()
    complete_build(state, dossier, record, outcome)


def complete_build(state: State, dossier: Dossier, record: BuildRecord, outcome: BuildOutcome) -> None:
    """Apply a finished build to its dossier and persist it, all in one step (D-67).

    A failed build keeps the previous fields and adds nothing to the history or the feed.
    """
    if not outcome.succeeded:
        record.outcome = "failed"
        dossier.state = dossier.completed_state = "failed"
        state.save(dossiers=[dossier], builds=[(dossier, record)])
        return
    earlier = dossier.ready_builds()
    versions = with_learned_at(outcome.versions, (c for b in earlier for c in b.candidates()), record.time)
    decided = decide_fields([c for v in versions for c in v.candidates])
    fields, kinds = advance(dossier.fields, not earlier, decided, record.time)
    added: list[tuple[str, int, HistoryEntry]] = []
    feed: list[dict] = []
    for name, kind in kinds:
        entry = HistoryEntry(record.number, history_entry(kind, fields[name], record.time))
        dossier.history[name].append(entry)
        added.append((name, len(dossier.history[name]) - 1, entry))
        if kind != INITIAL:
            state.feed_seq += 1
            feed.append(feed_entry(state.feed_seq, dossier.domain, name, kind, dossier.fields[name]["value"],
                                   fields[name], record.time))
    state.feed.extend(feed)
    record.outcome = "ready"
    record.versions = versions
    add_corroborated_since(dossier, record, fields)
    dossier.fields = fields
    dossier.researched_at = record.time
    dossier.state = dossier.completed_state = "ready"
    state.save(dossiers=[dossier], builds=[(dossier, record)], history=[(dossier, *a) for a in added], feed=feed)
