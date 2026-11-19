# Stage 1 outcome: company profiles (Dossier)

## Accepted

- **Commit:** `9ac966aa658943880fbc1bab1c07ebd70cf2fd1b` (folder `stage-1/`).
- **Verdict:** ACCEPT, `review/stage-1/verdict-9ac966a.md`, committed at
  `e142f8b7fc64a9f028f831e732bff53c82c3dd94`. All 69 ledger rows have evidence for this commit.
- **Provided checks** (`--mode isolated`, reviewer check 3): stage 1 pass, 122 passed,
  `highest contiguous stage: 1`, `claimed stage: 1`.
- **Other evidence:** clean-checkout build per `RUN.md`, healthy in 1.4 s under `--cpus 2 --memory 3g`;
  149 unit tests; reviewer probes P-01..P-22 (validation, idempotency, concurrency, reset mid-build,
  clock, export/import, provider faults: no 5xx anywhere), deploy probes P-29..P-31, P-32 (reviewer's
  own two-company corpus, 12/12 correct), P-33 (live code path run offline against the mock aliased as
  `sdk.nimbleway.com`); static inspection clean (no direct provider access, nothing from the sample
  corpus in code, no secrets, correct seat identities).
- **Cost baseline (brief §4 workload, 12 sample companies, epoch 0, no faults):** 283 units
  (mock log sum = sum of `spent_units`), 72/72 correct fields, **3.931 units per correct field**,
  max build 32 units (cap 80), no Tavily calls. Research runs are 225 of the 283 units (9 runs).
  They reach 8 fields that no search does (D-29).

## Work orders and commits

WO-1 `e9f3484` skeleton · WO-4 `c983572`, `98a5027` Appendix A engine · WO-2 `4320229` clock, reset,
auth · WO-3 `d55ba63` dossier API, idempotency, builds · WO-5 `2aad5b5` research pipeline · WO-6
`3388290` export/import · WO-7 `80dac12` logging and delivery · WO-8 `36b63c4` 10 s time allowance ·
WO-9 `9ac966a` live mode never cites snippets.

## Rejected on the way

- **Delivery 1, `98a502798a8a2f027d43d6df35f8bf9c2cc16713`:** REJECT (`verdict-98a5027.md`, `c1e7580`;
  addendum `edc1ff3`). Its provided checks passed (122/122).
  - F-1: a build took 13.5 s under permanent `rate_limit`, against the 10 s bound (D-30). Fixed by
    WO-8: now 7.8 s.
  - F-2: possibly truncated search snippets were cited. Narrowed by D-31/D-32 to live mode only; fixed
    by WO-9.

## Decisions that mattered

- D-12: Nimble only. Tavily costs 8–16× more per search and is not needed.
- D-13/D-14: one 1-unit lite search for the domain, cheap targeted lite searches, 1-unit extracts.
- D-15/D-29: the 25-unit research run is a fallback only for fields still unknown. It is kept because
  research claims are evidence by §4: without it about 64/72 fields would be correct instead of 72/72.
- D-26/D-28: non-whole dollar amounts are not values, but still mask numbers for year/headcount.
- D-30: the 10 s build bound also holds under provider refusals.
- D-31: snippet citations only against the documented mock behaviour (whole snippet under the cap,
  or sentences closed before the cut); never against live providers.

## Known gaps

- Tavily is never called (D-12); the service works without it, as §2 allows.
- Live providers are untested with a real key (forbidden in this job); the live code path was only
  exercised offline (P-33).
- With permanent refusals a non-live build completes with what it gathered inside ~9 s, so it may
  return fewer known fields than a fault-free build (e.g. 4 fields, 7 units under rate_limit on all
  methods).
