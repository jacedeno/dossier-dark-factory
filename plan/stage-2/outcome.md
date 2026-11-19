# Stage 2 outcome: competing sources and the dossier screens (Dossier)

## Accepted

- **Commit:** `30e0c3eeba104dbd3e04d23de37c6ad04d635595` (folder `stage-2/`).
- **Verdict:** ACCEPT with no findings, `review/stage-2/verdict-30e0c3e.md`, committed at
  `df58cadeb4561268041221118f77b0f81e461ec4`. Every ledger row has evidence for this commit.
- **Provided checks** (`--mode isolated`, reviewer run s2-1, clean clone): stage 1 pass 122/122, stage 2
  pass 12/12, `highest contiguous stage: 2`, `claimed stage: 2`, 0 leaks, 0 fabrications. The
  implementer's own run s2-3 on the same commit gave the same result.
- **Other evidence:** `docker build --no-cache` and the RUN.md run from a clean clone, healthy in 1.4 s
  under `--cpus 2 --memory 3g`; 258 unit tests; API probes 96/98 with 0 5xx (the 2 are render-fallback
  probes Q-10/Q-15 whose lost fields are a subset of the accepted render-path losses); browser probes
  561/561; Q-20/Q-21 deployment on an internal network with only the mock reachable, ready at 75 units;
  `stage-1/` unchanged since `9ac966a`; no sample data in code; every commit inside its author's paths.
  The reviewer read every screen at 375 px and 1280 px and found it fit for researchers.

## Cost (brief §4 workload, 12 sample companies, epoch 0, no faults): stage-2 baseline

| Path | Units | Correct fields | Units per correct field | Max build |
|---|---|---|---|---|
| Render (Kernel variables unset), **primary** | 870 | 66 / 72 | **13.182** | 79 |
| Kernel (browser sessions available), secondary | 608 | 72 / 72 | **8.444** | 59 |
| Harness-like mock (Kernel session open fails 500) | 874 | 66 / 72 | 13.242 | 79 |

In every run the sum of `spent_units` equals the mock log total. No build exceeds 80 units. No Tavily
or Browserbase calls, no plain extracts, and no URL loaded twice in a build. Stage 1's 3.931 is not
comparable: stage 2 must read browser text and keep every candidate. The harness mock on this machine
cannot start Kernel browsers, so the render-path figure is the one most likely to be judged.

## Work orders and commits

WO-1 `513a2bf`, `0cf9cb0` copy and documents · WO-2 `1c91bb2` candidate engine (Kind/Published,
kind fallback, selection rule, status) · WO-3 `d1a5035` browser-text gathering (Kernel pool, Nimble
render fallback), evidence enumeration, research in every build, 429 waits · WO-4 `6c82a90`, `414083c`
candidates in the API, export/import · WO-5 `89c55b1` browser screens · WO-6 `f32f1e9` Playwright
driver dependency · D-58 `64ca9ed` · D-59 `57dda81`, `30e0c3e`.

## Rejected or withdrawn on the way

- No delivery was rejected; `30e0c3e` was the first stage-2 delivery and was accepted.
- **D-58 (2), stop enumeration at the first search with nothing new, withdrawn on the Kernel path by
  D-59.** The implementer measured it before delivery: 67/72 at 523 units against 72/72 at 608 units.
  Each field search finds different pages, and D-42 makes all of them evidence, so the 85 units buy
  5 required fields. On the render path the rule was kept by measurement: with it 66/72 at 870 units,
  without it 64/72 at 891 units (both figures reproduced by the reviewer to the unit).
- **D-58 (3), research order on the render path:** plan A (research reserved first) 66/72 at 870 units
  beat plan B (pages first) 65/72 at 854 units; A is used on both paths.
- **D-47 export `format_version` 2** was wrong against stage-1.md §10; the implementer fixed the export
  to version 1 with state schema 2 (`414083c`), and D-60 corrects the brief.

## Decisions that mattered

- D-40/D-41: Kernel browser sessions are the primary source of browser text, with Nimble rendered
  extract as the fallback; a pool of at most 2 sessions shared by all builds.
- D-42: evidence is every page any search naming the company could return, plus research-cited pages.
- D-43: one research run in every build, reserved first (confirmed by D-58 (3)).
- D-57: a v1 import rebuilds candidates only from the exported citations.
- D-58 (1): a failed Kernel open costs 0, hands over to render in the same build, and closes Kernel for
  60 s before one re-probe.
- D-59: full enumeration on the Kernel path; on the render path at most 4 searches beyond the domain
  search, in a fixed order in the code, with the stop rule chosen by measurement.
- D-60: export stays `format_version: 1`, the state carries `schema: 2` with candidates.

## Known gaps

1. Render path: 6 of 72 fields are not correct against the full oracle (brightwater-labs founded_year,
   headcount_range, funding_total; larkspur-health funding_total; tidemark-energy ceo, funding_total).
   Their pages are reachable only by field searches beyond the cap of 4, or do not fit the 80-unit
   budget at 3 units per rendered URL.
2. Render path: when the domain search finds nothing new worth reading, the stop rule ends the
   enumeration before the name search (D-60 (2)). This would cost fields for a company whose own pages
   are not searchable but which other sites name; no known corpus has one.
3. A build that loses Kernel partway through keeps the Kernel query list and reads the rest through
   render, within the 80-unit budget; the render cap applies only to builds that start without Kernel.
4. v1 import: other values the stage-1 build saw, and supporting pages beyond the 5 exported citations,
   cannot be reconstructed (D-57); `stage-1/` is frozen.
5. Tavily and Browserbase are never called; live providers are untested with a real key (forbidden).
