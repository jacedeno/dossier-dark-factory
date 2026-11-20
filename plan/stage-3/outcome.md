# Stage 3 outcome: change over time (Dossier)

## Accepted

- **Commit:** `668eeb964337d3844c0fab26b89a5e76b5e4dd2e` (folder `stage-3/`).
- **Verdict:** ACCEPT with no findings, `review/stage-3/verdict-668eeb9.md`, committed at
  `353c117fd0141cee3c8aacdf0139006aed92cdd0`. Every ledger row T-01…T-112 has evidence for this commit.
- **Provided checks** (`--mode isolated`, reviewer run s3-1, clean clone): stage 1 pass 122/122, stage 2
  pass 12/12, stage 3 pass 9/9, `highest contiguous stage: 3`, `claimed stage: 3`, 0 leaks,
  0 fabrications. The implementer's own run on the same commit gave the same result.
- **Other evidence:** `docker build --no-cache` from a clean clone (22 s) and the RUN.md run healthy in
  0.8 s; 379 unit tests in a clean container; reviewer probes 166/166 on a 7-epoch probe corpus of its
  own (true_from, executives, learned_at, history and feed typing incl. D-76, `as_of` ties, mixed
  offsets and 422/404 incl. D-77, the `/values` version rule at 18 dates × 3 `as_of`, feed paging and
  422, 72 concurrent refreshes, real exports of the frozen stage-1 and stage-2 services, stage-3 round
  trip, invalid imports); restart probes 23/23 with `docker kill -s KILL` (reads identical, accounts,
  tokens, clock, idempotent replay, `seq` continues, acknowledged writes, interrupted build closed
  `failed`, spend kept across the kill); 203 dossiers: reads ≤ 0.7 ms median, restart to healthy
  1.0 s; screen probes 60/60 at 375 px and 1280 px and a reviewer read of the screens; stage-2 suites
  API 96/98 (the two accepted render-fallback losses Q-10/Q-15) and browser 561/561; `stage-1/` and
  `stage-2/` unchanged; no sample-shaped code, no secrets; every commit inside its author's paths; no
  seat-prefixed container, network or image left.

## Cost (brief §4 workload, 12 sample companies, round 1 epoch 0, round 2 epoch 1 refresh, D-78 clock): stage-3 baseline

| Path | Round 1 | Round 2 | Total units | Correct fields | Units per correct field | Max build |
|---|---|---|---|---|---|---|
| Render (Kernel variables unset), **primary** | 870 u, 78/84 | 868 u, 76/84 | 1738 | 154 / 168 | **11.286** | 79 |
| Kernel (browser sessions available), secondary | 620 u, 84/84 | 616 u, 84/84 | 1236 | 168 / 168 | **7.357** | 60 |

The reviewer's figures equal the implementer's to the unit; on both paths the sum of `spent_units`
equals the mock log total and no build exceeds 80 units. All 14 render-path misses are pages the
80-unit budget does not reach; none is a wrong or extra candidate. Executives are 24/24 correct on both
paths. On the Kernel path the history and the feed after round 2 equal the reviewer's oracle; on both
paths they match the service's own values. Stage-2 figures (13.182 render, 8.444 Kernel, over 72
fields and one round) are not directly comparable; per correct field both paths are cheaper, because
the seventh field comes mostly from pages the builds already read (at most one extra search per build).

## Work orders and commits

WO-1 `e649b2c` (plain copy), `986e084` (documents) · WO-2 `f801a0a` time engine · WO-3 `a2488ca`
executives and page versions · WO-4 `536e1b1` build records, atomic history/feed, `as_of`, `/values`,
`/history`, `/changes` · WO-5 `738cb66` SQLite persistence and restart recovery · WO-6 `17a1867`
export schema 3, imports · WO-7 `bc77a91` screens · fixes `547a45f` (learned_at of a history entry for
a vanished value), `abc9e2c` (RUN.md on state and restarts), `668eeb9` (docstring).

## Rejected or withdrawn on the way

- No delivery was rejected; `668eeb9` was the first stage-3 delivery and was accepted.
- **D-73 render order, measured:** the executives query after the six domain field queries gave
  154/168 at 1738 units; placed right after the name search it gave 152/168 at 1710 units. The order
  with more correct fields was kept. With the render stop rule (D-59 (2)) the executives query is never
  reached on the sample; executives pages arrive through the domain search.
- **D-73 Kernel path:** one combined executives query per build (+1 unit) instead of one per title
  (+3), since the combined query already reaches 168/168.
- Reviewer-side probe fixes only: idempotent replay status is 200 with the identical body (stage-1 §7),
  and K-04 now ensures the build is still running at the kill.

## Decisions that mattered

- D-61: `true_from` from the header block's `Effective` (strict `YYYY-MM-DD`), else the UTC date of
  `Published`, else null.
- D-62/D-76: only ready builds gather; a selected value's `learned_at` is the build of its latest
  history entry; the earlier value's `true_from` in typing is the current selected candidate's.
- D-66: the page-version rule applied literally in build order; same-time builds ordered by build
  number.
- D-67: build completion, history, feed and `seq` committed as one durable transaction; `seq` never
  decreases across import, restarts at 1 only on reset.
- D-69: query parameters read from the raw query string, so an unencoded `+` offset in `as_of` works.
- D-71: SQLite (WAL, `synchronous=FULL`) in `/srv/data` on the container filesystem, fsynced before
  every acknowledged response; spend persisted per provider call; an interrupted build is closed
  `failed` at start.
- D-72: the frozen stage-2 export keeps only the last ready state, so a stage-2 import is one ready
  build at `researched_at` with `true_from` null (Effective lines were never exported).
- D-77: `as_of` `spent_units` counts completed builds only. D-78: the workload moves the clock one day
  between rounds.

## Known gaps

1. Render path: 14 of 168 fields are not correct against the full oracle (6 in round 1, 8 in round 2);
   their pages are off-site aggregators, news and a companies-register officers page reachable only by
   searches beyond the render cap or not fitting the 80-unit budget at 3 units per rendered URL.
2. Render path: the executives query is behind the stop rule; a company whose executives appear only on
   pages that the domain search does not return would lose them on the render path (not the case in
   the sample corpus or the reviewer's probe corpus).
3. Imported stage-1 and stage-2 dossiers: their candidates and page versions have `true_from` null
   (neither frozen export records the `Effective` lines), so `/values` answers null for them on every
   date until a stage-3 build gathers the pages again; the stage-2 build list is reduced to one build
   at `researched_at` carrying all its spend.
4. The evidence screen lists the six fields of §4 only; executives candidates and citations are shown
   on the dossier screen.
5. A restart keeps state only when the same container is started again (RUN.md documents running
   without `--rm` for that); a new container starts empty, as the specification's Disk row allows.
6. Tavily and Browserbase are never called; live providers are untested with a real key (forbidden).
