# Verdict: stage 1, delivery 9ac966aa658943880fbc1bab1c07ebd70cf2fd1b

**ACCEPT**

Reviewed against `challenges/dossier/spec/stage-1.md`, `plan/stage-1/brief.md` up to ruling D-32
(`bbc5bf9bf9d94103a578eb05be54a9975ae53245`), and the ledger `review/stage-1/ledger.md`. All 69 rows
have evidence for this commit. The previous verdict, `verdict-98a5027.md`, was REJECT with F-1 and F-2.

## Previous findings

1. **F-1 (spec §8, D-30): fixed** in `36b63c4168868b1c58f1a5f9f5c0ca0c60287aca`. With rate_limit on
   every nimble method, the build ends ready after 7.8 s (was 13.5 s). Other fault timings: error on
   every method 6.6 s (failed), throttle 3.6 s, delay 2 s 4.0 s, rate_limit on search only 6.8 s.
   All are ≤ 10 s (probe P-17).
2. **F-2 (D-31, live mode): fixed** in `9ac966aa658943880fbc1bab1c07ebd70cf2fd1b`. `research.py`
   `take_results` no longer passes live snippets to `snippet_supports`.
   - Probe P-33 ran the live path offline: the mock had the network alias `sdk.nimbleway.com` on an
     internal network. Every citation was found in extracted or research text, none only in search
     snippets: 31 citations with no faults, 2 under an extract fault. All of them are verbatim and
     supporting.
   - Mock case (2) is kept, as D-31/D-32 allow. In the extract-fault run, 29 of 29 citations are
     verbatim in served prose for their URL and support their value by the reviewer oracle.

## Evidence

| Check | Result |
|---|---|
| Clean checkout | `git clone` + `git checkout 9ac966aa658943880fbc1bab1c07ebd70cf2fd1b` in `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-src`; `docker build` of `stage-1/` as RUN.md says; healthy 1.4 s with `--cpus 2 --memory 3g` |
| Harness `--mode isolated` (reviewer check 3) | stage 1 pass, **122 passed**; `highest contiguous stage: 1`, `claimed stage: 1`; report revision `9ac966aa658943880fbc1bab1c07ebd70cf2fd1b`; out `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-3` |
| Unit tests | 149 passed (`python:3.12-slim`) |
| Static inspection | no direct provider access; 0 sample domains, names, URLs or corpus sentences in `stage-1/`; scrypt; no secrets; every stage-1 commit by `implementer <implementer@seats.invalid>`; nothing frozen yet |
| Probes P-01..P-22 | all pass; 0 5xx in all probe traffic; `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-4/probes/probes.json` |
| Deploy probes P-29..P-31 | pass: alone with `-e PORT` only (health 0.77 s); default port 8080; internal network with only the mock reachable and no `TAVILY_*` env, build ready; 59 MiB |
| P-32 reviewer corpus | 12/12 correct, 59 units |
| P-33 live path, offline | pass (see F-2) |
| Cleanup | no `dossier-dark-factory-reviewer-*` container, network or image left |

Documents: `stage-1/RUN.md` describes stage 1 and its commands are correct. The `research.py`
module docstring describes the new time allowance. The delivery changed only `app/evidence.py`,
`app/research.py` and `tests/test_research.py` against 98a5027.

## Cost workload (brief §4): baseline

Mock built from `challenges/dossier/web` with the sample corpus, `POST /_mock/reset {"epoch":0}`,
weather off, no faults. Fresh service container, one-user fixture, 12 domains in order, one at a
time.

| Domain | Units | Correct |
|---|---|---|
| ashgrove-solar.test | 29 | 6 |
| brightwater-labs.test | 31 | 6 |
| corvid-security.test | 30 | 6 |
| ferncliff-foods.test | 31 | 6 |
| halvorsen-robotics.test | 32 | 6 |
| larkspur-health.test | 29 | 6 |
| mosaic-freight.test | 3 | 6 |
| ostrava-mobility.test | 3 | 6 |
| pemberton-analytics.test | 31 | 6 |
| quillmate.test | 32 | 6 |
| tidemark-energy.test | 3 | 6 |
| windrush-bakery.test | 29 | 6 |
| **Total** | **283** (mock log sum = sum of `spent_units`) | **72 / 72** |

**Baseline: 283 units, 72/72 correct fields, 3.931 units per correct field.** Max build 32 units;
no build above 80; no Tavily call. Every citation is verbatim served prose for its URL and supports
its value by the reviewer oracle. Later deliveries that raise units per correct field without a
reason recorded in the brief are rejected.
