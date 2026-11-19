# Verdict: stage 1, delivery 98a502798a8a2f027d43d6df35f8bf9c2cc16713

**REJECT** — 2 findings.

Reviewed against `challenges/dossier/spec/stage-1.md`, `plan/stage-1/brief.md` up to rulings
D-29/D-30 (`c2695d296b9bfb2170e60a8bb48e7cc9ff19fba2`), and the ledger `review/stage-1/ledger.md`.
The ledger evidence column was filled for this commit.

## Findings

1. **F-1: a build exceeds the 10 s bound when every call answers 429 (spec §8 Builds, ruling D-30).**
   With `POST /_mock/faults {"provider":"nimble","methods":["search","extract","research"],"mode":"rate_limit"}`,
   every call answers within 1 s, but the build of `brightwater-labs.test` took **13.5 s** from POST
   to terminal state (probe P-17j, `review/stage-1/probes/probes.py`). The cause is sequential retry
   rounds: `stage-1/app/research.py:112` (first round), `:117` (field searches), extracts in
   `absorb`, then the research run. Each call retries up to `MAX_RETRIES = 3` (`:50`) with
   `RETRY_DELAY = 1.1` s (`:51`, `:218`), and there is no time allowance for non-live builds. The
   implementer already lists this as known gap (1); D-30 rules it a defect, and WO-8 covers it.
   Other fault timings were within bounds: all-error 6.6–6.8 s, delay 2 s 4.0 s, throttle 4.6 s,
   rate_limit on search only 6.8 s.

2. **F-2: possibly truncated search snippets are cited (ruling D-29).** `stage-1/app/evidence.py:42-49`
   (`snippet_supports`) returns every sentence except the last of a snippet that may be cut short.
   `stage-1/app/research.py:137-138` calls it for every search result, and in live mode it treats
   every snippet as possibly cut (`complete = not self.live and ...`). D-29 says "A possibly truncated
   snippet is never cited; when unsure (live mode), extract". Demonstration: the sample corpus with
   `{"provider":"nimble","methods":["extract"],"mode":"error"}`, builds of quillmate, corvid-security,
   tidemark-energy and brightwater-labs (`probes/snippet_citations.py` over the call log). These
   5 citations occur only in lite snippets of 300 chars or more:
   - quillmate.test `legal_name` and `hq_city` from `https://quillmate.test/about`
   - quillmate.test `funding_total` from `https://harbourdaily.test/2025/06/quillmate-eyes-new-markets`
   - corvid-security.test `legal_name` and `hq_city` from `https://corvid-security.test/company`

   With no faults the sample workload is not affected: every citation from a cut snippet there is
   also present in an extract of the same URL. D-29 forbids citing such snippets in all cases, and
   live it is the only path.

## Evidence

| Check | Result |
|---|---|
| Clean checkout | `git clone` of the repository, `git checkout 98a502798a8a2f027d43d6df35f8bf9c2cc16713`, in `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-src`; `docker build` of `stage-1/` as RUN.md says; healthy 1.4 s with `--cpus 2 --memory 3g` |
| Harness `--mode isolated` (reviewer check 1) | stage 1 pass, **122 passed**; `highest contiguous stage: 1`, `claimed stage: 1`; out `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-1` |
| Unit tests | 147 passed (`python:3.12-slim`, `pytest tests`) |
| Static inspection (`probes/static.sh`) | no direct provider access; 0 sample domains, names, URLs or corpus sentences in `stage-1/` (code and tests); scrypt hashing; no secrets; every stage-1 commit by `implementer <implementer@seats.invalid>` |
| Probes P-01..P-22 (`probes/probes.py`) | all pass except P-17 (F-1); 0 5xx responses in all probe traffic; results in `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-2/probes/probes.json` |
| Deploy probes P-29..P-31 (`probes/deploy.sh`) | pass: alone with `-e PORT` only, health 0.77 s; default port 8080; internal network with only the mock reachable and no `TAVILY_*` env, build ready in 0.5 s; 59 MiB |
| P-32 reviewer corpus (`probes/corpus-probe/`, 2 companies) | 12/12 correct, 59 units, no tavily calls |
| D-29 demonstration | 5 citations only in possibly truncated snippets (F-2) |
| Cleanup | no `dossier-dark-factory-reviewer-*` container, network or image left |

## Cost workload (brief §4)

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

- Units per correct field: **3.931**. Max build: 32 units; none above 80.
- Citations: 89. Each is verbatim in served prose for its URL and supports its value by the
  reviewer oracle.
- This is not a baseline: the baseline is set by the first *accepted* measurement.
- Oracle note: the first scoring showed 69/72 because my oracle read the corpus `text` of five
  pages that have a `static_text`. Search and extract serve the `static_text`; only a rendering
  browser shows `text`. Under §4 (evidence is what searches return) and D-28 (a), the served text
  is the evidence. The oracle was corrected (`oracle/evidence.py`) and the run rescored
  (`probes/rescore.py`). This was a reviewer error, not a finding against the delivery.

## What must change

- F-1: WO-8 (non-live time allowance, concurrent independent calls).
- F-2: never cite a snippet that may be truncated. Cite a lite snippet only when it is shorter
  than the documented cap and not in live mode; otherwise extract.

Both are re-checked on the next delivery with P-17 and the extract-fault run in
`probes/snippet_citations.py`, together with the full ledger, the harness check and the workload.

## Addendum after ruling D-31 (`3b2ab948858c3981bdc23737f26dbdc07ae2f36b`)

D-31 amends D-16/D-29. In mock mode, citing a snippet shorter than the cap (case 1), and citing the
sentences the A.1 splitter closes before the cut (case 2), now conform. Judged on the spec, every
citation of the extract-fault run (29 citations, including the 5 listed under F-2) is verbatim in
served prose for its URL and supports its value by the reviewer oracle.

**F-2 is narrowed and stands under D-31.** In live mode no search snippet may be cited. At 98a5027,
`stage-1/app/research.py:137` sets `complete = False` in live mode, and `stage-1/app/evidence.py:48-49`
still returns every sentence except the last of the snippet as citations (case 2 live). WO-9
covers it. The verdict remains **REJECT** (F-1, F-2 narrowed).
