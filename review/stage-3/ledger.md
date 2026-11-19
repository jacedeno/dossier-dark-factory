# Stage 3 requirement ledger

Source: `challenges/dossier/spec/stage-3.md` (verbatim in the handoff, parts 2-5) and
`plan/stage-3/brief.md` at `b2c1c8319ef65bf41f1f94cc224d85da00463515` (decisions D-61..D-75, §4 cost
workload, §5 acceptance evidence). Stage-1 and stage-2 requirements keep applying
(`review/stage-1/ledger.md` R-01..R-69, `review/stage-2/ledger.md` S-01..S-85); the rows below are
the stage-3 additions and the inherited rows stage 3 changes. One row per requirement.

**How** names the check:
- `H`: the provided harness check, `--mode isolated`, run by the reviewer on the delivered commit.
- `S2`: the stage-2 API and browser probes (`review/stage-2/probes/probes2.py`, `ui.py`) re-run
  against the stage-3 service with the seventh field and the new keys tolerated (inherited rows).
- `P-nn`: a stage-3 API probe in `review/stage-3/probes/probes3.py`.
- `K-nn`: the abrupt-kill restart probe `review/stage-3/probes/restart3.py`.
- `X-nn`: the upgrade probes in `probes3.py` (real exports of the frozen `stage-1/` and `stage-2/`
  services, built from those folders, and a stage-3 round trip).
- `U-nn`: a stage-3 browser probe in `review/stage-3/probes/ui3.py` (375 px and 1280 px).
- `W3`: the two-round workload `review/stage-3/probes/workload3.py` (brief §4) scored by the oracle
  in `review/stage-3/oracle/` (`stage3.py`, `evidence3.py`, self-tests `test_stage3.py`).
- `PC`: the reviewer's probe corpus `review/stage-3/probes/corpus-probe3/` (fictional companies,
  no sample text), mounted into the mock, driven by `probes3.py`.
- `I`: inspection of the delivered files and git history. `V`: the reviewer looking at the screens.

**Evidence** is filled in per delivery and refers to the verdict file.

## Delivery

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-01 | `stage-3/` is a complete, independently buildable service with `Dockerfile` and `RUN.md`; RUN.md's one command builds and starts it from a clean checkout with no manual step | I: clean clone of the delivered commit, `docker build --no-cache`, RUN.md followed literally (seat-prefixed names) | |
| T-02 | `stage-3/` started as a plain copy of `stage-2/` (own commit, no `.pytest_cache`); no document still describes stage 2 (RUN.md, Dockerfile comments, image name `dossier-stage-3`, README, module docstrings) | I: `git log -- stage-3/`, diff of the copy commit against `stage-2/`; grep for `stage 2`, `stage-2`, `increment 2` in docs and docstrings (allowed only where the upgrade source is meant) | |
| T-03 | Every provider request goes through WebRouter | I: grep for direct provider HTTP; W3 call log | |
| T-04 | `stage-1/` and `stage-2/` unchanged (frozen, `plan/frozen`); commits in `stage-3/` only by the implementer seat; no `--no-verify` traces (every commit inside its author's paths) | I: `git diff 30e0c3e -- stage-1/ stage-2/` empty; `git log --format='%an %ae' -- stage-3/`; per-commit path ownership since `b2c1c83` | |
| T-05 | No secret or credential in the repository; no sample data or sample-shaped code (no sample domains, names, URLs or check strings in `stage-3/`) | I: grep for sample corpus domains/person names, `key.json`, provider keys | |
| T-06 | Runs in 2 vCPU / 3 GiB, healthy within 60 s also with a stored state of 212 dossiers; state in a directory of the container's own filesystem, no `VOLUME` needed, a fresh `docker run` starts empty (D-71) | I (Dockerfile); K-01 timing; P-60 (200 extra dossiers via import, start time and read latency) | |
| T-07 | Provided checks pass: log ends `highest contiguous stage: 3` and `claimed stage: 3` | H | |

## Two times per value

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-10 | `true_from` of a page: header line `Effective: YYYY-MM-DD` in the header block (first occurrence, trimmed, exactly 10 ASCII chars, real calendar date, D-61) | PC page set `effective-*` (valid, Feb 29 leap/non-leap, `2026-2-5`, timestamp, trailing text, second Effective line, Effective after the blank line, full-width digits), read through `/dossiers/{d}` candidates; oracle self-tests | |
| T-11 | Without a valid Effective: the UTC calendar date of the page's valid `Published` (offset crossing midnight both ways); with neither: null | PC `effective-*` pages with offsets `+05:30` before UTC midnight and `-08:00` after; invalid Published and no Effective → null | |
| T-12 | Every candidate carries `true_from` (its page's) and `learned_at`; candidate keys exactly stage-2 keys + `true_from`, `learned_at` (+ `title` for executives); a D-39 fallback candidate has `true_from` null | W3 shape check; P-10 | |
| T-13 | Candidate `learned_at` = time of the first ready build (imported builds included) whose candidates contain the same (field, value, url, provider); `retrieved_at` stays the current build's time | W3 round 2: every round-2 candidate whose key was in round 1 has round-1 time, others round-2 time; PC: seven builds with the clock moved between them, `boardroom` ceo key vanishes in e2-e3 and returns in e4 with its e0 time; a failed build in between gathers nothing (P-12) | |
| T-14 | Each field of `GET /dossiers/{d}` carries `true_from` (selected candidate's) and `learned_at` (time of the build that made the value selected; a build keeping the same value does not move it); both null when `unknown` | W3; P-11 (same value with a different `true_from` in a later build keeps `learned_at`, takes the new `true_from`) | |
| T-15 | Selection rule unchanged; six-field values, status, citations and candidates as stage 2 | W3 (stage-2 correct-field definition), S2 | |

## Executives

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-20 | Seventh field `executives` in every response listing a dossier's fields (`GET /dossiers/{d}`, `as_of`, `/values`, `/history`, refresh/research responses that carry fields), after the six of §4 | P-20 key order and presence on every route | |
| T-21 | Value: `[{title, name}]` for each title with a selected person, order `cfo, coo, cto`; null and `unknown` when none | W3; PC (company with only `cto`, company with none) | |
| T-22 | Appendix A per title with `ceo` format/normalisation and the title's own phrases (`chief financial officer`/`CFO`, `chief operating officer`/`COO`, `chief technology officer`/`CTO`), case-insensitive whole words; a sentence may support several titles; one candidate per (title, name, page), excerpt the first supporting sentence | PC `exec-*` sentences (lower-case `cfo`, `CFOs`, two people in one sentence, one person CFO and COO, negating `former`, other company), oracle self-tests; W3 | |
| T-23 | Candidates of executives carry `title`; listed by title order then rank; `selected` on the top candidate of each title | W3; PC | |
| T-24 | `citations` per member in order: every candidate with that title and name, in rank order | W3; PC | |
| T-25 | `status`: `unknown` when null, `contested` when some title has two or more names, else `known` | W3 (sample has contested executives); PC | |
| T-26 | Member `true_from` = its title's selected candidate's; field `true_from` = latest of members', null when any member's is null | W3; PC (one member with null true_from) | |
| T-27 | Candidate `learned_at` keyed on (title, name, url, provider) | W3 round 2; PC | |
| T-28 | Research never asks for executives (request lists the six fields) and a research claim never yields an executives candidate | W3 `build_checks` (research `fields`); PC research entry naming a CFO on a page the service does not read | |
| T-29 | Executives gathering within the 80-unit budget (D-73): executive search(es) naming the domain in a fixed generic order; no URL read twice in a build; every build reads afresh | W3 `build_checks` per build; I (search order in code, no sample-shaped queries) | |

## Changes and corrections (history typing)

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-30 | On a ready build, each field whose selected value differs gets one history entry and one feed entry | W3 expected history/feed after round 2; PC epochs | |
| T-31 | `correction`: both values non-null, both `true_from` non-null, new `true_from` on or before the earlier (equal counts); `change` otherwise (appearing, disappearing, either `true_from` null). The earlier `true_from` is the current selected candidate's, also after a same-value build moved it (D-76) | PC company `chronos` across epochs 0..6: backward date (correction), equal date (correction), forward date (change), null new true_from (change), value disappears (change), value appears (change); `legal_name` same value re-dated earlier then a new value dated between (change per D-76) | |
| T-32 | Executives typed per title: a title differs when exactly one value has it or names differ; counts as correction when both have it, both members' `true_from` non-null and new ≤ earlier; `correction` iff every differing title counts | PC company `boardroom` epochs: one title corrected (correction), one corrected + one added (change), corrected with null member true_from (change), member removed (change), non-differing title with null true_from ignored (correction) | |
| T-33 | First ready build: `initial` entries (no feed) for fields with a value; an `unknown` field's first value later is a `change` with `from` null | W3 (ashgrove `hq_city`); PC; P-12 (first build failed, second ready → `initial`) | |
| T-34 | Same selected value → no entry even when candidates, citations or `true_from` differ | PC (same value, moved Effective date); W3 (sample has such fields) | |
| T-35 | A failed build adds nothing to history or feed | P-12: all-provider fault refresh after a ready build | |
| T-36 | Concurrent refreshes of one dossier run one build and add each entry once; concurrent refreshes and reads serializable, no change twice or missing in the feed | P-30: 8 parallel refreshes × 3 dossiers across an epoch switch, with parallel `/changes` and `?as_of=` reads; feed `seq` unique, gap-free relative order, each expected change once | |

## `GET /dossiers/{domain}?as_of=`

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-40 | Returns fields, candidates and `researched_at` of the latest ready build with time ≤ `as_of` (by learned time, never `true_from`); `state` `ready` | P-40: builds at clock t1, t2, t3 (moved with `/_test/clock`), `as_of` at, between and after; W3 `as_of` between the rounds equals round 1 | |
| T-41 | `spent_units` = total of completed builds (ready and failed) with time ≤ `as_of`; a running build not counted (D-77) | P-40 with a failed build between ready ones; P-42 read during a delayed build | |
| T-42 | Ties: several ready builds with the same time → the last in build order, also when `as_of` and build times use different equivalent offsets; clock need not advance | P-41: three builds at the same frozen clock (different epochs → different values), `as_of` in `Z`, `+00:00`, `+05:30`, `-08:00` forms of the same instant, fractional seconds | |
| T-43 | Field `learned_at`/`true_from` in an `as_of` response describe the value at that snapshot, using no later history | P-40: value changed in t2 and back in t3; `as_of` t2 shows t2's learned_at | |
| T-44 | 422 `validation_failed` when `as_of` is not RFC 3339 with explicit offset (no offset, date only, space separator, `+0000`, invalid date, empty, `+` decoded as space must not happen: unencoded `+00:00` works, D-69) | P-42 | |
| T-45 | 404 `not_found`: no ready build at or before `as_of` (incl. only failed builds, dossier still building its first build); no dossier | P-42 | |
| T-46 | Without `as_of` unchanged; with `Accept: text/html` the browser route is unchanged | P-42, S2 | |

## `GET /dossiers/{domain}/values`

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-50 | Page versions per URL from ready builds with time ≤ `as_of`, in build order; later version replaces every earlier version of its URL with `true_from` on or after its own; the latest earlier non-replaced version stops holding on the later's `true_from` | PC `chronos`/`versions` URL with Effective moving forward then backward over epochs; `/values` at dates before, at, between and after each boundary compared with the oracle (`stage3.values_at` from the served texts in the mock log) | |
| T-51 | Null `true_from` version holds on no date and replaces every earlier version of its URL; a later dated version holds again | PC page whose Effective/Published disappear in one epoch and return | |
| T-52 | A gathered version with no candidates still replaces/ends earlier versions; a URL not gathered by a later build keeps holding | PC page that loses its supporting sentence; page that vanishes from the epoch | |
| T-53 | Each field chosen from the candidates at `true_at` by the stage-2 rule; `true_from` of the chosen candidate; citations those of the candidates at `true_at` with the chosen value; executives per title (value, field true_from, citations per member) | P-50 oracle comparison on PC and on the sample (served-text oracle) | |
| T-54 | No candidate at `true_at` → `value` null, `true_from` null, `citations` `[]`; response `{domain, true_at, as_of, fields}` with all seven fields | P-50 | |
| T-55 | `as_of` defaults to the current time (§8 clock); `as_of` echoed | P-51 | |
| T-56 | 422 `validation_failed`: `true_at` missing, not `YYYY-MM-DD`, impossible date; bad `as_of`. 404: no dossier; no ready build ≤ `as_of`. Auth as `GET /dossiers/{d}`; domain normalised | P-51 | |

## `GET /dossiers/{domain}/history`

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-60 | `{domain, fields}` with all seven fields, each list oldest first; entry `{type, value, true_from, learned_at, citations}` of the selected value it records; null value → `true_from` null, `citations` `[]` | W3 after round 2 vs oracle; PC | |
| T-61 | No dossier → 404 `not_found`; auth and domain normalisation as `GET /dossiers/{d}` | P-60 | |

## `GET /changes`

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-70 | Feed holds every `change`/`correction` of every dossier, `{seq, domain, field, type, from, to, true_from, learned_at}` | W3 vs oracle; PC | |
| T-71 | `seq` positive, unique, larger for every later entry; one build's entries in field order (six of §4, then executives) | W3; P-30 | |
| T-72 | `from`/`to` earlier and new selected values (either may be null, arrays for executives); `true_from` the new value's; `learned_at` the build time | W3; PC | |
| T-73 | `since` default 0, integer ≥ 0, entries with `seq` > since, ascending; `limit` default 50, 1..200; `has_more` iff more entries beyond the last returned | P-70: the PC feed plus `chronos` refreshes alternating epochs 5/6 until more than 50 entries; paging by 1, 7, default, 200; `since` beyond the end; `has_more` exact | |
| T-74 | 422 `validation_failed`: `since` negative, non-integer, `1.0`, `+1`, empty; `limit` 0, 201, `-1`, `abc`; unknown parameters ignored; first occurrence counts (D-69) | P-71 | |
| T-75 | Auth of `/changes` as `GET /dossiers` | P-71 | |

## Upgrades

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-80 | Accepts a real export of our frozen stage-1 service (built from `stage-1/`): one ready build at `researched_at`; candidates `learned_at` = `retrieved_at`; one version per candidate URL (true_from null); `as_of` ≥ researched_at → imported fields, earlier → 404; researched_at null → every `as_of` 404 | X-01 | |
| T-81 | Accepts a real export of our frozen stage-2 service (built from `stage-2/`): one ready build at `researched_at` carrying all `spent_units` (D-72), candidates with `learned_at` = `retrieved_at`, versions with `true_from` null | X-02 | |
| T-82 | After a stage-1/2 import: one `initial` history entry per field with a value (`learned_at` = researched_at, `true_from` null), feed empty, `executives` `unknown` with no history; the first ready build compares with the imported values (its new executives value is a `change`) | X-01, X-02 + refresh | |
| T-83 | Tokens, dossiers, completed idempotent responses survive the import (§10, D-48) | X-01, X-02 | |
| T-84 | Stage-3 export (format_version 1, state schema 3) round-trips history, feed, builds and versions: `?as_of=`, `/values`, `/history`, `/changes` answer identically after import into a fresh service; feed counter continues (next seq > highest imported) | X-03 | |
| T-85 | Invalid import → 422 and state unchanged (atomic); schema absent, 2 and 3 accepted | X-04 | |

## Concurrency and restarts

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-90 | After `docker kill -s KILL` and `docker start` with no build running: every account signs in, every bearer token valid | K-01 | |
| T-91 | Every dossier answers `GET /dossiers/{d}` (with and without `as_of`), `/values`, `/history` exactly as before; `GET /dossiers` lists the same | K-01: byte-compare reads before and after for every dossier | |
| T-92 | Feed holds the same entries with the same `seq`; an entry added after the restart has a larger `seq` | K-01 + refresh after restart in a new epoch | |
| T-93 | A replay of a completed idempotent request answers as §7 requires (same response, no new build) | K-01 | |
| T-94 | The clock reads what it read before the stop (set clock kept; unset clock follows system time) | K-01 (set clock), K-02 (reset to unset) | |
| T-95 | Acknowledged writes are durable: kill immediately after a 2xx (signup, login, clock set, import, research acceptance) loses nothing (D-71) | K-03 kill within ms of each acknowledged write | |
| T-96 | A build interrupted by the kill is completed as `failed` at start (previous fields kept, nothing in history, units so far recorded); the dossier is refreshable | K-04 kill mid-build (mock delay fault) | |

## Screens (D-74)

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-100 | Executives on the dossier screen as a labelled list (title spelled out, name, citations), status visible, with no stage-2 `data-testid` | U-01 at 375/1280; V | |
| T-101 | Each value shows "true from" and "learned" dates in people-first form | U-02; V | |
| T-102 | Per-field history section on the dossier screen, oldest first, type shown as Initial / Change / Correction | U-03; V | |
| T-103 | Stage-2 testids name only the six fields (no `field-executives`, `evidence-executives`, `contested-item-*-executives`); `/contested` ignores executives ("no field is contested" means none of the six) | U-04: PC company contested only in executives shows the empty state | |
| T-104 | Stage-2 screen rules hold for the additions: no horizontal scroll at 375 px, focus visible, contrast AA, latest read wins | U-05; S2 `ui.py` | |

## Cost (brief §4)

| # | Requirement | How | Evidence |
|---|---|---|---|
| T-110 | Two-round workload on the render path (primary) and the Kernel path: total units, correct fields of 168, units per correct field, per round; sum of `spent_units` equals the mock log total | W3 both paths | |
| T-111 | No build above 80 units | W3 `build_checks` | |
| T-112 | After round 2 every dossier's history and the feed equal the oracle's expected entries (types, from/to, `true_from`, `seq` order); `?as_of=` between the rounds returns round 1 | W3 | |

## Brief §5.4 coverage map

Effective edge cases T-10 · `true_from` fallback T-11 · `learned_at` across refreshes T-13/T-14 ·
executives per title (contested, null member `true_from`, ordering, citations) T-21..T-27 · correction
vs change incl. executives typing T-31/T-32 · first-value `change` after `initial` T-33 · same value no
entry T-34 · failed build no entry T-35 · `as_of` ties, mixed offsets, 422/404 T-42/T-44/T-45 · version
rule (replacement, stop-holding, null `true_from`, empty versions) T-50..T-52 · `/values` defaults and
errors T-55/T-56 · feed paging/limits/422 T-73/T-74 · concurrent refreshes T-36 · abrupt kill and
restart T-90..T-96 · upgrades from real stage-1/stage-2 exports and stage-3 round trip T-80..T-85 ·
screens at 375 px and 1280 px T-100..T-104.
