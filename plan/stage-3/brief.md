# Stage 3 brief: change over time (Dossier)

Coordinator: `coordinator`. Implementer: `implementer`. Reviewer: `reviewer`.

- Repository (shared, absolute): `/home/geekendzone/band-work/dossier-dark-factory`
- Increment folder: `stage-3/` (top level). Implementer owns it; `review/stage-3/` is the reviewer's.
  `stage-1/` and `stage-2/` are frozen and are never changed.
- Specification (read-only, the only requirements source for this increment):
  `/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/spec/stage-3.md`. Stages 1 and 2 keep
  applying as restated in `plan/stage-1/brief.md` and `plan/stage-2/brief.md` with their rulings
  D-1…D-60, unless a decision below replaces one. Nobody opens the specification of any later stage.
- Provider test double: `/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/README.md`
  (mock web, sample corpus `corpus/sample/`, admin API incl. `POST /_mock/epoch`, call log
  `GET /_mock/log` with per-call cost and served texts). Never the live web, never a real key.
- Check command (one run on the machine at a time, announce start and end in the room, `{out}` a new
  directory outside the repository every time, e.g. `/home/geekendzone/band-work/checks/dossier-dark-factory-<seat>-<n>`):

  ```sh
  cd /home/geekendzone/repos/sf-buildathon-2026 && .venv/bin/python -m harness run --track dossier \
    --repo /home/geekendzone/band-work/dossier-dark-factory --stage 3 --mode isolated --out {out}
  ```

  Pass: log ends with `highest contiguous stage: 3` and `claimed stage: 3`. Without `--mode isolated`
  it is a faster, less strict self-check. The shipped checks are a small partial sample: we build to the
  specification, never to the samples. Nobody reads the check sources or `key.json`.
- Machine hygiene: every container, network and image is named `dossier-dark-factory-<seat>-…` and is
  removed when the check ends.

## 1. Requirements in our words

The specification text is handed to both seats verbatim; this is the summary we plan against.

1. **Folder.** `stage-3/` starts as a plain copy of `stage-2/`; every document in the copy (RUN.md,
   Dockerfile comments, module docstrings, image name) is then updated so none describes stage 2.
   Complete, independently buildable service; `RUN.md` has one command that builds and starts it from a
   clean checkout with no manual step. Every provider request goes through WebRouter.
2. **Two times per value.** Every candidate and every selected value has `true_from` (the page's
   `Effective: YYYY-MM-DD` header line; without a valid one, the UTC date of its `published_at`; with
   neither, null) and `learned_at` (candidate: time of the first build that gathered the same field,
   value, URL and provider; selected value: time of the build that made it the selected value).
   `retrieved_at` keeps its stage-2 meaning. Each field of `GET /dossiers/{domain}` carries the selected
   value's `true_from` and `learned_at` (both null when `unknown`). The selection rule is unchanged.
3. **Executives.** Seventh field `executives`, after the six of §4 in every response listing fields.
   Value: array of `{title, name}` for each of `cfo`, `coo`, `cto` (that order) with a selected person;
   null and `unknown` when none. Each title is a field for Appendix A with the format and normalisation
   of `ceo` and its own statement phrases (`chief financial officer`/`CFO`, `chief operating officer`/
   `COO`, `chief technology officer`/`CTO`). Candidates carry `title`; the rule runs per title;
   `candidates` by title order then rank; `citations` per member in order, every candidate with that
   title and name in rank order; status `contested` when some title has two or more names. A member's
   `true_from` is its selected candidate's; the field's is the latest of its members', null when any is
   null. Research never asks for and never yields executives. Screen testids name only the six fields;
   executives is shown with other markup; `/contested` ignores executives.
4. **History and feed.** When a build completes `ready`, each field whose selected value differs from
   before gets one history entry and one feed entry: `correction` (both values non-null and the new
   `true_from` on or before the earlier one, both non-null) or `change` (everything else). Executives is
   typed per title (spec rule). The dossier's first ready build gives `initial` entries (no feed) to
   fields with a value; an `unknown` field's first value later is a `change`. Same value → nothing, even
   if candidates, citations or `true_from` differ. Failed builds add nothing. Each change appears in the
   feed exactly once.
5. **`GET /dossiers/{domain}?as_of=`**: the latest ready build at or before `as_of` (by build time =
   learned time; ties → last in build order; instants compared across offsets), `state` `ready`,
   `spent_units` = total of builds at or before `as_of`; field `learned_at`/`true_from` from no later
   history. Bad `as_of` → 422 `validation_failed`; no such build or no dossier → 404 `not_found`.
6. **`GET /dossiers/{domain}/values?true_at=&as_of=`**: page versions per URL from ready builds at or
   before `as_of` in build order, with the spec's replace/stop-holding rule; candidates of every
   version holding on `true_at`; each field chosen by the stage-2 rule; `true_from` of the chosen
   candidate; citations of the candidates at `true_at` with the chosen value. `as_of` defaults to now.
   422 / 404 as the spec's table.
7. **`GET /dossiers/{domain}/history`**: all seven fields, oldest first, entries
   `{type, value, true_from, learned_at, citations}`; null value → `true_from` null, `citations` `[]`.
8. **`GET /changes?since=&limit=`**: feed of every `change`/`correction` of every dossier, `seq` positive,
   unique, increasing; one build's entries in field order (six of §4, then `executives`);
   `{seq, domain, field, type, from, to, true_from, learned_at}`; `since` default 0 (integer ≥ 0),
   `limit` default 50 (1–200), `has_more`.
9. **Upgrades.** Accept exports of our stage-1, stage-2 and stage-3 services. Imported fields with a
   value get one `initial` history entry (`learned_at` = `researched_at`); feed starts empty after a
   stage-1/2 import; a stage-3 export round-trips history, feed and builds unchanged. Stage-1 state is
   one ready build at `researched_at`; stage-2 state keeps the builds the stage-2 service made (see
   D-72 for what our frozen stage-2 export records). Imported `executives` is `unknown`, no history.
10. **Concurrency.** Serializable: concurrent refreshes and reads equal some one-at-a-time order; no
    change twice in the feed, none missing.
11. **Restarts.** State lives on the container's filesystem and survives an abrupt stop (kill, no
    warning) and start. With no build running at the stop, after restart: every account signs in, every
    token is valid, every dossier answers all reads (with and without `as_of`, `/values`, `/history`) as
    before, `GET /dossiers` lists the same, the feed holds the same entries and `seq` keeps growing,
    idempotent replays answer as §7, and the clock reads what it read before the stop.

## 2. Work orders (implementer)

Commit per work order, in `stage-3/` only, with the implementer identity. Suggested order below; WO-2
and WO-3 are pure and testable without the mock, so they can start right after WO-1.

- **WO-1 Copy and documents.** Plain copy of `stage-2/` (one commit, excluding `.pytest_cache`), then
  update every document and docstring so none describes stage 2 (RUN.md, Dockerfile comments, image
  name `dossier-stage-3`, docstrings citing decisions only where they still hold).
- **WO-2 Time engine (pure, unit-tested).** `Effective` parsing and `true_from` (D-61), candidate and
  selected-value `learned_at` (D-62), page versions and the holding rule (D-66), `/values` selection,
  history typing for the six fields and for executives (D-64). Unit tests from the spec's own examples
  and constructed cases, never sample-corpus text.
- **WO-3 Executives.** Appendix A for `cfo`/`coo`/`cto` (D-63), candidates with `title`, per-title
  selection, value/status/citations/true_from of the field, and the gathering that finds their pages
  within the budget (D-73).
- **WO-4 Builds, history, feed and the new reads.** A durable record of every build (D-65), history and
  feed written atomically with the build's completion (D-67), `?as_of=` (D-68), `/values` (D-66, D-69),
  `/history`, `/changes` (D-70), query parsing (D-69).
- **WO-5 Persistence and restart.** Durable state on the container filesystem, acknowledged writes
  survive an abrupt kill, interrupted builds, clock (D-71).
- **WO-6 Transfer.** Export state schema 3; import of stage-1, stage-2 and stage-3 state (D-72).
- **WO-7 Screens.** Executives on the dossier screen (other markup, no stage-2 testids), the
  `true_from`/`learned_at` of each value, and a readable history of each field on the dossier screen;
  `/contested` unchanged in scope (D-74).
- **WO-8 Delivery.** Unit tests green; clean-checkout build exactly as RUN.md says; one check run
  (announce busy/free); a restart self-test (kill -9, start, compare reads); the §4 workload measured on
  both paths; deliver to the reviewer with the full commit hash, work orders covered, check result,
  units and correct fields per round and per path, search count per build, and known gaps.

## 3. Decisions

- **D-61 Effective and `true_from`.** `Effective` is read from the header block exactly as D-34 reads
  `Kind`/`Published` (lines before the first empty line, first occurrence wins, value trimmed). It is
  valid only when it is exactly `YYYY-MM-DD` (10 characters, ASCII digits) and a real calendar date.
  Otherwise `true_from` = the UTC calendar date of the page's `Published` instant (D-35 validity),
  otherwise null. Output format `YYYY-MM-DD`. A candidate's `true_from` is its page's. A D-39 fallback
  candidate (claim excerpt, page not read) has `true_from` null. Reason: the spec's literal rule; the
  header-block reading is the one stage 2 already uses.
- **D-62 `learned_at`.** Build time = the build's `researched_at` (the clock at build start, stage 1 §8
  as implemented). Only builds that completed `ready` count as having gathered anything (a failed build
  keeps nothing, stage-1 D-19; its pages are not page versions). A candidate's `learned_at` = time of
  the first ready build, in build order, of this dossier (imported builds included) whose candidates
  contain the same key: (field, value, url, provider), for executives (title, name, url, provider).
  A selected value's `learned_at` = time of the build that added the field's latest history entry
  (`initial`, `change` or `correction`); a build that keeps the same value does not move it. Output
  format as `researched_at`. Both are null when the field is `unknown`.
- **D-63 Executives extraction.** Reuse the `ceo` path of Appendix A with each title's phrases in place
  of the `ceo` phrases, same name format (A.4) and normalisation (A.5). Phrase matching is the same as
  for `ceo` in our stage-1 engine (case handling and word boundaries as there; `CFO`/`COO`/`CTO` are
  matched as whole words). A sentence may support several titles; each supported (title, name) is its
  own candidate. One candidate per (title, name, page), excerpt = first supporting sentence of the page.
  Candidate JSON = stage-2 candidate keys plus `title`, `true_from`, `learned_at`. Value equality for
  the field: arrays equal member by member (title and name). The research request keeps the six field
  names only (D-43); the D-39 fallback never yields an executives candidate.
- **D-64 History typing.** Six fields: differ = selected values not equal as JSON values (D-37
  equality). `correction` iff both non-null, both `true_from` non-null and new ≤ earlier; else `change`.
  Executives: per-title "differs" and "counts as a correction" exactly as the spec, using the members'
  `true_from`; `correction` iff every differing title counts; no differing title → no entry. Entry
  `true_from` = the new value's (`executives`: the field's `true_from` per §1.3), `citations` = the new
  value's citations, `value` = new value. "Before the build" = the dossier's selected value at the moment
  the build completes (imported values included).
- **D-65 Build record.** Every build gets a durable record: build number (order of start within the
  dossier), time, outcome (`ready`/`failed`), units spent, and for a ready build its page versions: for
  every URL it gathered (every URL read in browser text, with or without candidates, plus every D-39
  fallback URL) the page's `true_from` and the candidates from that URL. The current candidate set of
  the dossier is the last ready build's (unchanged from stage 2).
- **D-66 Page versions (literal).** Process versions of one URL in build order. A new version with
  `true_from` t (non-null): remove every earlier version with `true_from` ≥ t; then the latest (in build
  order) remaining earlier version with a non-null `true_from` stops holding on t (its end = min(its
  end, t)). A new version with null `true_from` removes every earlier version and holds on no date. A
  version holds on date d iff `true_from` ≤ d < end (end open when not set). Several builds with the
  same time are still ordered by build number.
- **D-67 Atomic completion.** A build's completion (fields, candidates, build record, history entries,
  feed entries with their `seq`, spent units) is applied in one step with no await inside and persisted
  as one durable transaction before any reader can see it. Feed `seq`: one counter, entries of one build
  numbered in field order (`legal_name, hq_city, ceo, founded_year, headcount_range, funding_total,
  executives`). The counter is persisted, survives restarts, never decreases across an import (next =
  max(counter, highest imported seq) + 1) and restarts at 1 only on `POST /_test/reset`.
- **D-68 `?as_of=`.** JSON response with the same shape as `GET /dossiers/{domain}`: `state` `ready`,
  `fields` and their candidates and `researched_at` from the chosen build, `spent_units` = sum over
  builds (ready and failed) whose time ≤ `as_of`; each field's `learned_at` from the latest history entry
  added by a build at or before the chosen one, `true_from` from the chosen build's selected candidate
  (for imported builds, D-72's values, which equal the initial history entry). Candidate `learned_at`
  never uses later builds (D-62 is "first", so it holds by construction). With `Accept: text/html` the
  browser route is unchanged (the screen shows the current dossier).
- **D-69 Query parsing.** `as_of`, `true_at`, `since` and `limit` are read from the raw query string,
  percent-decoded without turning `+` into a space, so `?as_of=2026-03-15T00:00:00+00:00` sent unencoded
  works; the first occurrence of a parameter counts; unknown parameters are ignored. `as_of` must match
  D-35's strict RFC 3339 production (offset required, `T`/`t` separator). `true_at` exactly `YYYY-MM-DD`,
  a real date. `since`, `limit`: ASCII digits only; `limit` 1–200; else 422 `validation_failed`. Domain
  handling and authentication of `/values`, `/history` and `/changes` are those of
  `GET /dossiers/{domain}` and `GET /dossiers` today. `/values` and `/history` list all seven fields.
- **D-70 Feed entry.** `from`/`to` are the earlier and new selected values (arrays for executives),
  `true_from` the new value's (null when `to` is null), `learned_at` the build time. `has_more` true iff
  an entry with a larger `seq` than the last returned exists.
- **D-71 Persistence.** Mechanism is the implementer's choice; SQLite (stdlib `sqlite3`, WAL,
  `synchronous=FULL`) is recommended. Rules: the state lives in a directory of the container's own
  filesystem (no `VOLUME` needed; a fresh `docker run` starts empty); every mutation a response
  acknowledges (signup, login token, research/refresh acceptance, idempotency record, build completion,
  import, reset, clock set) is durable (fsynced) before the response is sent, and is atomic (a restart
  sees all of it or none). On start, the service loads the stored state before `/health` answers ok. A
  build found running at start (the stop interrupted it) is completed as `failed` per stage-1 failed
  semantics (previous fields kept, nothing added to history), with the units recorded so far; the
  implementer persists the build's spend at least after every provider call so the figure is true. The
  clock: a set clock is stored and read back unchanged; an unset clock keeps following system time.
  Reads must stay fast (no full-state rewrite per request when the state grows; measure with the §4
  workload plus 200 extra dossiers).
- **D-72 Transfer.** Export keeps `format_version: 1` (D-60), state `schema: 3`, adding per dossier its
  build records (D-65), history and the feed entries, and the feed counter. Import accepts schema absent
  (stage-1), 2 and 3; validates everything first; atomic. Stage-1 state: one ready build at
  `researched_at` (none when null), candidates per D-47/D-57 with `learned_at` = `retrieved_at`, each
  candidate URL one version with `true_from` null. Stage-2 state: our frozen stage-2 export records only
  the last ready state (fields with candidates, `researched_at`, `spent_units`), not the build list nor
  the `Effective` lines; so it is one ready build at `researched_at` carrying the exported candidates
  and all of the dossier's `spent_units`, each candidate URL one version, candidate and version
  `true_from` null (the export does not record the dates that give it), `learned_at` = `retrieved_at`.
  A dossier with `researched_at` null has no ready build (every `as_of` 404 until a build completes).
  Both: one `initial` history entry per field with a value (`learned_at` = `researched_at`,
  `true_from` null), feed empty, `executives` `unknown` with no history. Stage-3 state round-trips
  builds, versions, history, feed, counter. Tokens and idempotency as D-48 and stage 1 §10.
- **D-73 Gathering for executives and cost.** Executives evidence comes from the same enumeration
  (D-42, D-59): add executive searches containing the domain (the implementer's choice of one combined
  query or one per title, written as a fixed generic order in the code) on the Kernel path; on the
  render path the cap and the search order are decided by measurement on the §4 workload (both rounds):
  more correct fields wins, on a tie fewer units. Never read the same URL twice in a build; every build
  reads afresh (no reuse of earlier builds' text: candidates must be what this build was served). The
  80-unit budget per build holds. Any further saving is welcome if it is generic and measured without
  losing a correct field; report each with its numbers.
- **D-74 Screens.** Executives on the dossier screen as a labelled list (title spelled out, e.g. "Chief
  Financial Officer", name, citations), its status visible, no stage-2 `data-testid`. Each value shows
  "true from" and "learned" dates in people-first form. A per-field history section (oldest first,
  type shown as Initial / Change / Correction) on the dossier screen. All stage-2 screen rules (375 px,
  focus, contrast, latest-read-wins) apply to the additions.
- **D-75 Measurement duty.** The implementer reports the §4 workload on both paths at delivery.
- D-23/D-24 hold (seat-prefixed names, cleanup; nobody reads `key.json` or check sources).

## 4. Fixed cost workload (measured by the reviewer at every accepted delivery)

- Mock: built from `challenges/dossier/web`, sample corpus, `MOCK_ADMIN_TOKEN` set,
  `POST /_mock/reset {"epoch": 0}`, weather off, no faults.
- Service: fresh container from the delivered commit, provider variables pointing at the mock; render
  path (Kernel variables unset) is the **primary** figure, Kernel path secondary (D-58 (4)). Reset with a
  one-user fixture.
- **Round 1:** one `POST /dossiers` per company domain in `corpus/sample/` (file names minus `.json`,
  excluding `key.json` and `traits.json`; 12 companies), in domain order, one at a time, each waited to a
  terminal state. **Round 2:** `POST /_mock/epoch {"epoch": 1}`, then one refresh per domain in the same
  order, each waited to a terminal state.
- Cost: sum of `cost` over `GET /_mock/log` (both rounds); must equal the sum of `spent_units`.
- Correct field: as stage-2 §4 (status, selected value, candidate set as (url, value, kind,
  published_at), rule order, excerpts are browser-text prose supporting the value, citations exactly the
  candidates with the selected value), extended with `title` for executives candidates and with the
  field's `true_from` equal to the oracle's. 7 fields × 12 companies × 2 rounds = 168.
- Oracle: the reviewer's own Appendix A + stage-2 rule + D-61/D-63 implementation, applied to each
  company's evidence for that epoch reconstructed from the mock (corpus company files may be read for
  this; never `key.json`).
- Also checked on this workload (correctness, not the metric): after round 2, every dossier's history
  and the feed equal the oracle's expected entries (types, from/to, `true_from`, `seq` order), and
  `?as_of=` between the rounds returns round 1.
- Metric: units per correct field = total units / correct fields out of 168, per path. Any build above
  80 units is a rejection. Stage-2 figures are not comparable (seventh field, refresh round); the first
  accepted stage-3 measurement is the stage-3 baseline, reported in the outcome.

## 5. Acceptance evidence

1. Reviewer's verdict `review/stage-3/verdict-<short-hash>.md` = `ACCEPT` for a named full commit.
2. Check command in `--mode isolated` on that commit, run by the reviewer: log ends with
   `highest contiguous stage: 3` and `claimed stage: 3`.
3. Clean-checkout build from `RUN.md` with no manual step.
4. Ledger row per stage-3 requirement with evidence, including what the samples do not cover: Effective
   edge cases, `true_from` fallback, `learned_at` across refreshes, executives per title (contested, null
   members' `true_from`, ordering, citations), correction vs change incl. executives typing, first-value
   `change` after `initial`, same value no entry, failed build no entry, as_of ties and mixed offsets and
   422/404, the version rule (replacement, stop-holding, null `true_from`, empty versions), `/values`
   defaults and errors, feed paging/limits/422, concurrent refreshes (each change once), abrupt kill and
   restart (every listed guarantee incl. clock and idempotent replay), upgrades from real exports of our
   frozen stage-1 and stage-2 services and stage-3 round trip, and the screens' additions read at 375 px
   and 1280 px.
5. §4 workload measurement in the verdict, both paths, both rounds.
6. No container, network or image with the seat prefix left running after each check.

## 6. Rulings

- **D-76 (implementer Q-1, the earlier value's `true_from` in history typing).** The earlier value's
  `true_from` is the one the field has in the dossier just before the build completes: its selected
  candidate's `true_from` in the current candidate set (the last ready build's), not the `true_from`
  recorded in the field's latest history entry. For `executives`, each earlier member's `true_from` is
  its title's selected candidate's in the current state. Reason: the specification says a selected
  value's `true_from` is that of its selected candidate, and a same-value build updates the candidates
  without adding an entry, so the current candidate is the one that says when the earlier value held.
- **D-77 (implementer Q-2, `spent_units` in an `as_of` response).** The total over completed builds
  (`ready` and `failed`) whose time is at or before `as_of`. A build still running is not counted until
  it completes (or is closed as `failed` at start after an abrupt stop, D-71). Reason: `as_of` answers as
  the service had it; a running build's spend is not final, and counting it would make two reads at the
  same `as_of` differ.
- **D-78 (reviewer, §4 workload clock).** The service clock stands still between calls once set
  (stage-1 §3.4), so the §4 workload sets the clock with `POST /_test/clock` to
  `2026-03-01T09:00:00+00:00` before round 1 and to `2026-03-02T09:00:00+00:00` between round 1 and
  round 2; the `as_of` check between the rounds uses a time in that interval. The implementer's own
  workload runs do the same so figures compare. Units are not affected. Reason: without it both rounds
  share one build time and `as_of` cannot fall between them.
