# Verdict: stage 3, commit 668eeb964337d3844c0fab26b89a5e76b5e4dd2e

**ACCEPT.** No findings.

I checked the delivered commit independently in a clean clone (`/tmp/rv-s3-668`, checked out at
`668eeb9`). Every row of `review/stage-3/ledger.md` (T-01..T-112) now has evidence for this commit.
The implementer's figures are claims; every number below is my own measurement.

## Provided checks (`--mode isolated`, reviewer run s3-1, clean clone)

`harness run --track dossier --repo /tmp/rv-s3-668 --stage 3 --mode isolated`

| Stage | Result |
|---|---|
| 1 | 122 / 122 pass |
| 2 | 12 / 12 pass |
| 3 | 9 / 9 pass |

- The run had 0 leaks and 0 fabrications.
- The log ends with `highest contiguous stage: 3` and `claimed stage: 3 on the shipped checks`.
- I announced the run's start and end in the room.
- No `df-` container and no seat-prefixed container was left afterwards.

## Build, documents, history

- **Clean build.** `docker build --no-cache` from the clean clone took 22 s.
- **RUN.md run.** Started as RUN.md says, the service answered `/health` with ok after 0.8 s, and
  `/` returned `text/html`.
  - State is kept in `/srv/data` (SQLite, WAL) on the container's own filesystem.
  - RUN.md explains that a restart needs a container started without `--rm`.
- **Unit tests.** 379 passed in a clean `python:3.12-slim` container (`pip install -r
  requirements.txt pytest httpx`).
- **Frozen folders.** `git diff 30e0c3e 668eeb9 -- stage-1 stage-2` is empty.
- **Commit identities.**
  - Every commit from `b2c1c83` to `668eeb9` stays inside its author's paths.
  - The implementer's 11 commits touch only `stage-3/`.
  - WO-1 is a plain copy (`e649b2c`) followed by the document updates (`986e084`).
- **Documents.**
  - RUN.md, the Dockerfile, requirements and the module docstrings describe stage 3.
  - Mentions of stage 2 are spec citations or refer to the upgrade source.
- **No sample-shaped code.**
  - No sample domain, person or page name appears in `stage-3/` (app or tests), and nothing
    refers to `key.json`.
  - There is no credential.
  - The search queries are built from Appendix A phrases in a fixed, generic order.
- **Provider calls.**
  - Every provider call goes through `web_router`.
  - There are no Tavily or Browserbase calls and no plain extracts.

## Reviewer probes (all from `review/stage-3/probes/`, run against this commit)

| Suite | Result |
|---|---|
| `probes3.py`, Kernel path | 166 / 166, no 5xx |
| `restart3.py` (kill -9, start) | 23 / 23 (K-01 9, K-02 1, K-03 7, K-04 6; K-04 after the probe fix) |
| `k05_spend.py`, render path | 1 / 1 |
| `p60_scale.py` | see T-06 |
| `ui3.py` (375 px and 1280 px) | 60 / 60 |
| stage-2 `probes2.py` via `s2wrap.py` | 96 / 98 |
| stage-2 `ui.py` via `s2wrap.py` | 561 / 561 |

What each suite covers:

- **`probes3.py`.** It runs the 7-epoch probe corpus and compares every field of every build with
  the oracle, including `true_from`, `title` and executives. It also covers:
  - `learned_at`;
  - `/history` and `/changes` against the oracle, including D-76 and executives typing;
  - `?as_of=` at and between builds;
  - `/values` against the oracle's version rule (18 dates × 3 `as_of` values × 3 companies);
  - a failed build adding nothing;
  - the seven fields on every route;
  - `as_of` ties across offsets, malformed forms (422) and the 404 cases, including D-77;
  - `/values` defaults and errors, `/history` errors, feed paging and 422s;
  - concurrency: three waves of 24 parallel refreshes with parallel reads;
  - real exports from the frozen stage-1 and stage-2 services, the stage-3 round trip, and
    invalid imports.
- **`restart3.py`.** K-01 restores every read identically, keeps both accounts and both tokens,
  reads the clock back exactly, answers a replay with 200 and the identical body, and continues the
  feed's `seq`. K-02 shows an unset clock follows system time. K-03 checks the acknowledged writes
  that must survive a kill. K-04 checks a build interrupted mid-flight: it is closed as `failed`,
  its fields are kept and nothing is added to history or the feed.
- **`k05_spend.py`.** On the render path, the 27 units spent before the kill (research and two
  searches) are kept on the build closed after the restart.
- **The stage-2 suites.** `s2wrap.py` re-runs them against stage 3 with the candidate key set
  widened by `true_from` and `learned_at`.
  - The 2 `probes2.py` misses are Q-10 and Q-15. These are the render-fallback losses already
    accepted at stage 2; the missing pages are the same ones.

Two of my probes were wrong and I fixed them:

- **Replay status (fixed before this review, `ddba0a0`).** The replay checks expected the original
  202. stage-1 §7 says a replay answers 200 with the identical body.
- **K-04 (fixed during this review).** On the Kernel path the build reused a pooled session and
  finished before the kill. K-04 now delays the searches and asserts the build is still running at
  the kill.

**T-06, with 200 extra dossiers (`p60_scale.py`, 203 dossiers):**

- Import took 293 ms.
- `GET /dossiers`, `GET /dossiers/{d}`, `?as_of=`, `/values`, `/history` and `/changes` each have a
  median of 0.5-0.7 ms, both before and after kill -9.
- Restart to healthy took 1.0 s.

## Screens (my own read, 375 px and 1280 px)

- Executives appear as a labelled list: "Chief Financial Officer" / name, then the quoted citation
  and its source, with the status pill and a contested note linking to all candidates.
- No `data-testid` names executives.
- Every value shows "True from 1 Jan 2022 · Learned 3 Apr 2026, 09:00 UTC", or "no true-from date"
  when there is none.
- The History section lists each field oldest first with Initial / Change / Correction pills. An
  entry for a value that disappeared reads "No value".
- `/contested` ignores a contest that exists only in executives.
- Nothing scrolls horizontally, focus is visible, and contrast is AA.
- The additions are clear and fit for a researcher.

## Cost (brief §4, D-78 clock, sample corpus, mock reset to epoch 0, no faults): stage-3 baseline

| Path | Round 1 | Round 2 | Total units | Correct fields | Units per correct field | Max build |
|---|---|---|---|---|---|---|
| Render (Kernel variables unset), **primary** | 870 u, 78/84 | 868 u, 76/84 | 1738 | 154 / 168 | **11.286** | 79 |
| Kernel | 620 u, 84/84 | 616 u, 84/84 | 1236 | 168 / 168 | **7.357** | 60 |

- **Matches the delivery.** Both paths match the implementer's figures to the unit.
- **Cost bookkeeping.** On both paths the sum of `spent_units` equals the mock log total, and no
  build exceeds 80 units.
- **Build checks.** `build_checks` found no URL read twice, and the research fields are the six of
  §4.
- **Searches per build.** Render: 3 (17 builds), 4 (4), 5 (3). Kernel: 9 (17), 15 (7).
- **Executives search (D-73).**
  - The Kernel path makes one combined executives query in every build.
  - On the render path the stop rule ends the search before the executives query in every build on
    the sample, so its executives evidence arrives through the domain search. Executives were
    correct in 24 of 24 builds on both paths.
- **Render-path misses.** All 14 are pages the 4-search budget does not reach: no candidate is
  wrong or extra.
  - Round 1's 6 misses are exactly stage 2's accepted known gap.
  - Round 2 adds the quillmate officers page (legal_name) and the tidemark startupindex page
    (founded_year).
- **History and feed.**
  - On both paths, history and feed equal the changes the service's own values imply, and `as_of`
    between the rounds returns round 1 (12 / 12 on each path).
  - On the Kernel path they also equal the oracle exactly.
  - On the render path they differ from the oracle only where the unreached pages change the values
    (brightwater, tidemark: founded_year, funding_total).
- **Not comparable with stage 2.** Stage 2's 13.182 and 8.444 were measured without the seventh
  field and without a refresh round.

## Findings

None.

## Notes for the outcome (not findings)

1. Render-path coverage is the same trade-off as stage 2: 14 of 168 fields are lost to pages beyond
   the search cap and the 80-unit budget.
2. Imports from stage 1 and stage 2 carry `true_from` null, as D-72 rules, so `/values` answers null
   for imported versions on any date.
3. In my K-05 kill, the mock was cutting off extracts that were still in flight. Units the mock may
   charge for such a call after the kill cannot be on the closed build. D-71 requires spend to be
   persisted only after each provider call completes, and the delivery meets that.

## Cleanup

No container, network or image with the `dossier-dark-factory-reviewer` prefix is left
(`env.sh down`).
