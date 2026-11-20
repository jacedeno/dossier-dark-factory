# Stage 4 outcome: independent sources, batches and provider failure (Dossier)

## Accepted

- **Commit:** `19300313763a652703997ef1ed4c580de9172675` (folder `stage-4/`).
- **Verdict:** ACCEPT with no findings, `review/stage-4/verdict-1930031.md`, committed at
  `c4e9b207bc9d6777ba277f2cac09ba893434bab8`. Every ledger row F-01…F-112 has evidence for this commit.
- **Provided checks** (`--mode isolated`, reviewer run, clean clone): stages 1–4 pass,
  `highest contiguous stage: 4`, `claimed stage: 4`. The implementer's own run on the same commit gave
  the same result.
- **Other evidence:** clean `docker build --no-cache` per RUN.md (24 s), `/health` ok; 535 unit tests
  (implementer; not re-run by the reviewer); the reviewer's engine cross-check (investor extraction 28/28
  sentences, origin resolution 12/12 incl. 1–5 hop chains and a cycle); probe corpus of 5 companies × 5
  builds, all 8 fields oracle-correct incl. origins, chains, cycles, lookalikes, `corroborated_since`
  resets and per-name investors typing (107/107); `?as_of=` 25/25 per company and `/values` at
  8 dates × 3 `as_of`; batches B-01…B-11 (validation table incl. `"200"`/`true`/`1.5`/`null` → 422 and
  `200.0` accepted, idempotency incl. 5 concurrent identical requests, ownership, budgets 1–30 and 960
  never exceeded, existing domains cost nothing, running → done); provider failure E-01…E-08 (Tavily,
  Kernel or Browserbase down → ready with fault-free fields; research down → ready; everything down →
  failed < 10 s at 0 units; refusals cost 0); `kill -9` with a refresh and a batch running 11/11 (all
  terminal at the first `/health` 200, refresh 39 u ≤ 80, batch 60 = budget, 99 counted = 99 billed);
  upgrades from real exports of the frozen stage-1/2/3 services and a schema-4 round trip; screens at
  375 px and 1280 px, stage-2 UI suite 561/561; frozen folders unchanged; every commit inside its
  author's paths; no seat-prefixed container, image or network left.

## Cost (brief §4 workload, 12 sample companies, round 1 epoch 0, round 2 epoch 1 refresh, D-78 clock): stage-4 baseline

| Path | Round 1 | Round 2 | Total units | Correct fields (reviewer oracle) | Units per correct field | Max build |
|---|---|---|---|---|---|---|
| Render (Kernel variables unset), **primary** | 871 u, 90/96 | 869 u, 88/96 | 1740 | 178 / 192 | **9.775** | 80 |
| Kernel (browser sessions available), secondary | 621 u, 96/96 | 617 u, 96/96 | 1238 | 192 / 192 | **6.448** | 60 |

Log cost equals the sum of `spent_units` on both paths; per-build units equal the delivery's to the
unit. Against stage 3 (render 1738 u, 154/168 = 11.286; Kernel 1236 u, 168/168 = 7.357) each path costs
+2 units, the one original (D-83 plain extract, 1 unit per round) that the sample needs; both new fields
are correct in every build on both paths and the investors field adds no call (an investors search
measured 1249 u, 191/192 on the Kernel path and was dropped, D-88). Render misses the same 14 fields as
stage 3 (pages beyond the 80-unit render budget). The implementer's own oracle counted 182/192 on render;
the reviewer's 178 is the figure that judges. Batch check: budget 960 = round 1 exactly (871 u, 90/96);
budget 100 spent exactly 100, every build `ready`.

## Work orders and commits

WO-1 `bb7a090` (plain copy), `7effaa8` (documents) · WO-2 `8419483` lineage, kind, origins · WO-3
`b798356` investors engine · WO-4 `130aa25` corroboration · WO-5 `76a58c4` originals, `fbb6842` no
investors search (measured) · WO-6/WO-7 `9bda758` batches, durable reservations, failover, `ef7981e`
Tavily failover for later searches (D-99) · WO-8 `3d2571a` export schema 4 · WO-9 `ba23354` screens ·
WO-10 `1930031` screen wording, RUN.md.

## Rejected or withdrawn on the way

- No delivery was rejected; `1930031` was the first stage-4 delivery and was accepted.
- Measured and withdrawn: an investors search on the Kernel path (+11 u, one field fewer).
- Reviewer-side probe corrections only (E-05 timing under permanent `rate_limit` per D-44, E-01…E-04
  judging status/value instead of render-path candidate coverage, D-39 fallbacks in the log oracle, UI
  probe opening `<details>`).

## Decisions that mattered

- D-81: own only when the registrant is the company domain, host fallback included; lookalike only for a
  stated `Kind: own`.
- D-82/D-83: originals fetched only for candidate pages, by 1-unit plain extract, rule 1 before any
  fetch, cached per build; unserved or unaffordable originals give the URL's host.
- D-84/D-85: investors via the `ceo` tokenisation with company name and phrases as separators; an
  unknown investors field still lists its candidates, all `selected: false`.
- D-86/D-87: `corroborated_since` as the latest member reach time; inclusive of the build that made the
  value selected; `/values` reports it only when its value equals the `as_of` read's.
- D-89: `budget_units` accepts any integral number (`200.0`), 422 for every other type.
- D-91: shared batch budget reserved per call, 1 unit set aside per new build for its domain search,
  builds concurrent; a build starved by the budget ends `ready` with what it obtained.
- D-93/D-99: Tavily `lite` failover for searches after a Nimble search outage.
- D-94: each call's reservation persisted before it is sent; interrupted builds closed `failed` before
  `/health` answers.
- D-98: a lineage fetch followed by a browser-text read is not a double read (0 occurrences measured).
- D-100: no change for the Nimble-outage refresh (O-1).

## Known gaps

1. Render path: 14 of 192 fields are lost to pages beyond the 80-unit render budget (same pages as
   stage 3).
2. O-1: during a full Nimble and Kernel outage with Tavily answering, a refresh spends 24 units on Tavily
   searches, reads no page and ends `ready` with all 8 fields `unknown` (8 change-to-null feed entries);
   stage 3 ended such a build `failed` and kept the fields. Spec-consistent (stage-1 §8), D-100.
3. O-2: the first build after a Kernel outage begins has planned the Kernel path's searches and can lose a
   field to the 80-unit cap at render prices (sample: ferncliff `founded_year`); later builds plan for
   render.
4. Tight batch budgets: each build reserves its 25-unit research run first, so the first builds take most
   of a small budget (within D-91, not optimised).
5. Permanent `rate_limit` takes about 21 s per build (429 waiting excluded from the allowance, D-44).
6. Imported candidates have origin = URL host (no earlier export records lineage); imported stage-1/2
   gaps of stage 3 (null `true_from`) remain.
7. A restart keeps state only when the same container is started again; interrupted builds end `failed`
   rather than resuming.
8. Browserbase is never called; live providers are untested with a real key (forbidden).
