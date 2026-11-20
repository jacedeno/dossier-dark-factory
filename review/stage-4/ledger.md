# Stage 4 requirement ledger

Source: `challenges/dossier/spec/stage-4.md` (verbatim in the handoff, parts 1-3) and
`plan/stage-4/brief.md` at `bf7a938bd2b62aeda87190cd8fee43d9ab7b8adc` (decisions D-79..D-97, §4 cost
workload, §5 acceptance evidence). Stage-1..3 requirements keep applying
(`review/stage-1/ledger.md` R-01..R-69, `review/stage-2/ledger.md` S-01..S-85,
`review/stage-3/ledger.md` T-01..); the rows below are the stage-4 additions and the inherited rows
stage 4 changes. One row per requirement.

**How** names the check:
- `H`: the provided harness check, `--mode isolated`, run by the reviewer on the delivered commit.
- `S3`: the stage-3 probes (`review/stage-3/probes/probes3.py`, `restart3.py`, `ui3.py`, and the
  stage-2 suite through `s2wrap.py`) re-run against the stage-4 service with the eighth field and
  the new keys tolerated (inherited rows).
- `P-nn`: a stage-4 API probe in `review/stage-4/probes/probes4.py`.
- `B-nn`: a batch probe in `probes4.py`.
- `E-nn`: a provider-failure probe in `probes4.py` (mock faults; `GET /_mock/log`).
- `K-nn`: the abrupt-kill restart probe `review/stage-4/probes/restart4.py` (`docker kill -s KILL`).
- `X-nn`: the upgrade probes in `probes4.py` (real exports of the frozen `stage-1/`, `stage-2/` and
  `stage-3/` services built from those folders, and a stage-4 round trip).
- `U-nn`: a stage-4 browser probe in `review/stage-4/probes/ui4.py` (375 px and 1280 px).
- `W4`: the two-round workload `review/stage-4/probes/workload4.py` (brief §4) scored by the oracle
  in `review/stage-4/oracle/` (`stage4.py`, `evidence4.py`, self-tests `test_stage4.py`), plus the
  batch check (`workload4.py --batch`).
- `PC`: the reviewer's probe corpus `review/stage-4/probes/corpus-probe4/` (fictional companies,
  constructed text, no sample text), mounted into the mock, driven by `probes4.py` and scored by the
  same oracle.
- `I`: inspection of the delivered files and git history. `V`: the reviewer looking at the screens.

**Evidence** is filled in per delivery and refers to the verdict file.

## Delivery

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-01 | `stage-4/` is a complete, independently buildable service; RUN.md's one command builds and starts it from a clean checkout with no manual step | I: clean clone of the delivered commit, `docker build --no-cache`, RUN.md followed literally (seat-prefixed names) | 1930031 ACCEPT (verdict-1930031.md: inspection, clean build, harness 1-4 pass, inherited suites) |
| F-02 | No document in `stage-4/` describes stage 3 (RUN.md, Dockerfile comments, docstrings, image name `dossier-stage-4`) | I: grep `stage-3`/`stage 3`/`dossier-stage-3` in `stage-4/`, read RUN.md and module docstrings | 1930031 ACCEPT (verdict-1930031.md: inspection, clean build, harness 1-4 pass, inherited suites) |
| F-03 | Frozen folders untouched; every commit in `stage-4/` by the implementer identity; no secret in the repository | I: `git diff --stat <base>..<commit> -- stage-1 stage-2 stage-3 plan/frozen`, `git log --format='%an %ae'`, secret grep | 1930031 ACCEPT (verdict-1930031.md: inspection, clean build, harness 1-4 pass, inherited suites) |
| F-04 | Every provider request goes through WebRouter | I: grep for direct HTTP clients to provider hosts in `stage-4/` | 1930031 ACCEPT (verdict-1930031.md: inspection, clean build, harness 1-4 pass, inherited suites) |
| F-05 | Provided checks pass in isolated mode | H: log ends `highest contiguous stage: 4` and `claimed stage: 4` | 1930031 ACCEPT (verdict-1930031.md: inspection, clean build, harness 1-4 pass, inherited suites) |
| F-06 | All stage-1..3 requirements still hold (inherited suites) | S3 with the eighth field tolerated | 1930031 ACCEPT (verdict-1930031.md: inspection, clean build, harness 1-4 pass, inherited suites) |

## Budgets (general rule 5)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-10 | Spending never exceeds a budget the spec or caller sets: every build ≤ 80 units (§9, also across a restart), a batch ≤ `budget_units` | W4 max build; B-05..B-07; K-02 (log cost per build and per batch) | 1930031 ACCEPT (verdict-1930031.md: max build 80/60, B-07, K-02) |

## Lineage header lines (D-79)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-20 | `Registrant`, `Canonical`, `First-Published-By` read from the header block only (first occurrence, trimmed); body lines that look like headers ignored | PC page with duplicate/late lines; P-20 | 1930031 ACCEPT (verdict-1930031.md: PC lumen-orchard 5/5 builds) |
| F-21 | Domains normalised as §4 (trim, lowercase, trailing `.`, leading `www.`), `Canonical` host normalised; invalid values count as absent | PC pages `WWW.X.TEST.`, invalid registrant, relative/ftp canonical; P-20 | 1930031 ACCEPT (verdict-1930031.md: PC lumen-orchard 5/5 builds) |
| F-22 | No valid `Registrant` → registrant = normalised host of the page's own URL | PC page without/with invalid Registrant, `Kind: own` on company host; P-21 | 1930031 ACCEPT (verdict-1930031.md: PC lumen-orchard 5/5 builds) |

## Own pages and lookalikes (D-81)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-23 | Kind `own` only when the registrant is the company's domain; any other `Kind: own` page (and a host-fallback own page with a foreign registrant) ranks and reports `aggregator` | W4 (sample lookalikes `getbrightwater-labs.test`, `getferncliff-foods.test`, `ostrava-mobility-group.test`); PC; P-22 | 1930031 ACCEPT (verdict-1930031.md: PC lumen-orchard; sample lookalikes aggregator) |
| F-24 | Stated `filing`/`news`/`aggregator` kept whatever the registrant | PC; P-22 | 1930031 ACCEPT (verdict-1930031.md: PC lumen-orchard; sample lookalikes aggregator) |
| F-25 | Lookalike (stated `Kind: own`, registrant ≠ own host) has origin = company domain (rule 3) | W4 brightwater (Marlowe Equity not a member); PC; P-23 | 1930031 ACCEPT (verdict-1930031.md: PC lumen-orchard; sample lookalikes aggregator) |

## Origins (D-82, D-83)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-30 | Rule 1: `First-Published-By` wins; such a page never triggers an original fetch | W4 quillmate/tidemark (log: no extract of the canonical); PC; P-24 | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-31 | Rule 2: `Canonical` ≠ own URL (D-80 equality) → origin of the original, obtained from a provider within the build | W4 ferncliff/larkspur; PC 1-, 2-, 3-hop chains; P-25 | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-32 | Chain limit: at most three `Canonical` URLs followed; at a fourth the host of that URL | PC 4- and 5-hop chains; P-25 (log: exactly 3 original fetches) | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-33 | Unserved original (no page / refused / budget) → normalised host of that URL | W4 pressline originals; PC unserved at hop 1 and hop 2; E-06 | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-34 | Cycles end by the hop limit | PC a↔b cycle and self-canonical original; P-25 | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-35 | Canonical equal to own URL (case, `www.`, default port, fragment) → rule 2 does not apply | PC; P-25 | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-36 | Rule 4: otherwise the registrant | W4; PC | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-37 | Pages with the same origin are one source (syndicated copies with one origin count once for `corroborated` and investor membership) | W4 ferncliff Northwind Ventures (3 copies, 1 origin → not a member); PC | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-38 | Originals obtained afresh per build, at most once per URL per build, never read twice in browser text (D-73/D-83); a page already read is its own original (no fetch after the read); a plain lineage fetch followed by a browser-text read of the same URL is allowed (D-98) | W4 log per build | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |
| F-39 | Candidates gain `origin`; imported candidates without one get their URL's normalised host | W4; X-01..X-03 | 1930031 ACCEPT (verdict-1930031.md: PC quarry-lantern/velvet-anchor 5/5, originals exact; D-98 0 occurrences) |

## Corroboration keys

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-40 | Every field gains `origins` (distinct origins of candidates with the selected value, sorted; `[]` when unknown) and `corroborated` (≥ 2) | W4 all 8 fields × 24; PC | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |
| F-41 | `corroborated_since` = time of the earliest ready build after which the selected value had ≥ 2 standing origins; null while fewer | W4 round 1 and round 2 (halvorsen ceo, quillmate founded_year reach in round 2); PC | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |
| F-42 | Standing origins accumulate across ready builds even when a later build does not gather that origin again | P-41 (two-epoch PC company: origin A in build 1, origin B only in build 2) | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |
| F-43 | A new selected value starts with none; a returning value starts again | P-42 (three-epoch PC company: value X, Y, X) | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |
| F-44 | Failed builds gather nothing (corroborated_since unchanged by a failed refresh) | P-43 (refresh with all providers down) | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |
| F-45 | `executives`/`investors`: `origins` over all members; `corroborated` iff every member has ≥ 2 origins (false when unknown); `corroborated_since` = when every member reached ≥ 2 standing origins since it last became a member | W4; P-44 (member joins later; member leaves and returns) | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |
| F-46 | Imported candidates count as gathered at imported `researched_at`; a stage-3 export's builds at their times | X-01..X-03 then a refresh; P-45 | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |
| F-47 | `?as_of=` computes the keys from builds up to the chosen build | P-46; W4 as_of between the rounds equals round 1 | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |
| F-48 | `/values` gives `origins`/`corroborated` from the candidates holding on `true_at`, `corroborated_since` per D-87 | P-47 | 1930031 ACCEPT (verdict-1930031.md: PC 25 builds, P-43, P-46, P-47) |

## Investors (D-84, D-85)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-50 | Eighth field `investors`, after `executives` in every response listing fields; feed entries of one build numbered with investors last | W4; P-50 (`/dossiers/{d}`, `/history`, `/values`, `?as_of=`, export) | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-51 | Extraction: company name and the five phrases taken out and separate words; maximal capitalised runs; ≥ 2 words ending in one of the seven words; punctuation ends the run | PC sentences; P-51; oracle unit tests | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-52 | `led by`/`backed by` + one space run is a name in an excerpt with an amount (any length/last word), not without | PC: spec examples, with/without amount; P-51 | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-53 | A.2 rules 1-4 (single sentence, names company, phrase, no negation); an excerpt supports every name it contains | PC negated/no-company/two-name sentences | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-54 | Candidate value = one name, one per (name, page); never from a research claim | W4 log (research entries); P-52 | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-55 | Member = name with an `own`/`filing` candidate, or candidates from ≥ 2 distinct origins | W4 (lookalike, syndicated copies); PC; P-53 | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-56 | Value = members sorted by code point, null when none; `known` iff a member, else `unknown` (never `contested`); unknown still lists candidates, all `selected: false` | W4; PC company with one-origin names only | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-57 | `selected` on every member's candidate; `candidates` in stage-2 rank order; `citations` per member in value order, rank order | W4 | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-58 | Member `true_from` = earliest non-null; field = latest member's, null if any member's null | W4; PC member with null true_from | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-59 | History/feed typing by name (correction iff every name in exactly one value is new with `true_from` ≤ earlier field `true_from`; removal → change; from null → change, or initial on first ready build) | W4 larkspur (correction), tidemark (change); P-54 (PC epochs) | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-60 | `/values` decides membership from candidates holding on `true_at` | P-47 | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |
| F-61 | Screens treat investors as executives: no stage-2 `data-testid`; `/contested` considers only the six §4 fields | U-01..U-03 | 1930031 ACCEPT (verdict-1930031.md: PC cobalt-meadow/velvet/lumen, engine 28/28, W4) |

## Batches (D-89 .. D-92)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-70 | `POST /batches` is an idempotent write path; `Idempotency-Key` required (400 absent/empty, 422 > 255); replay 200 identical body; different body 409 | B-01 | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-71 | Validation table: `domains` missing/empty/> 50 → 422; non-array → 400 (D-89); entry non-string → 400; invalid after normalisation → 422; duplicates after normalisation → 422 | B-02 | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-72 | `budget_units` missing, non-integer of any JSON type (`"200"`, `true`, `1.5`, `null`), < 1 or > 100000 → 422 (precedence over 400); 1 and 100000 accepted; `200.0` per D-89 | B-03 | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-73 | 202 response shape `{batch_id, state, budget_units, spent_units, dossiers[{domain, state}]}`, normalised domains in order given | B-04 | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-74 | New domain gets a dossier and its first build under the batch; an existing dossier is not researched and costs nothing | B-05 (log: no call for the existing domain; its `spent_units` unchanged) | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-75 | `spent_units` = total cost of the batch's builds' calls (= mock log), never > `budget_units`; each build ≤ 80; cost also in the dossier's `spent_units` | B-06 (budget 960 = round 1), B-07 (budgets 1, 5, 40, 100) | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-76 | Budget exhausted → no more calls; remaining builds complete with what they obtained, each field `known` exactly as that evidence supports | B-07 scored by the oracle on each build's served texts | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-77 | `GET /batches/{id}`: shape above; `running` while any build runs, then `done`; a batch with no new domain is `done` | B-08 | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-78 | Another user's batch and unknown id → 404 `not_found`; no token → 401 | B-09 | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-79 | Concurrent batches/POST /dossiers on the same new domain: one dossier, one build (D-90) | B-10 | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |
| F-80 | Batches persist (restart), are exported/imported (schema 4) and cleared by reset; ids not reused after import | B-11; K-01; X-04 | 1930031 ACCEPT (verdict-1930031.md: B-01..B-11 pass, batch check) |

## Provider failure (D-93)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-81 | A 5xx/429 answer: the build continues and may retry through the same or another provider | E-01..E-05 (log) | 1930031 ACCEPT (verdict-1930031.md: E-01..E-08; O-1, O-2) |
| F-82 | Every call to one or more providers fails (tavily; kernel; browserbase; kernel+browserbase) while nimble answers → `ready`, fields per the evidence reachable through the answering providers | E-01..E-03 scored by the oracle | 1930031 ACCEPT (verdict-1930031.md: E-01..E-08; O-1, O-2) |
| F-83 | Every research run fails while search and extract answer → `ready` with every field the search/extract evidence supports | E-04 | 1930031 ACCEPT (verdict-1930031.md: E-01..E-08; O-1, O-2) |
| F-84 | Every call to every provider fails → `failed` within §8's bound; fields left as they were on a refresh | E-05 (create and refresh) | 1930031 ACCEPT (verdict-1930031.md: E-01..E-08; O-1, O-2) |
| F-85 | A refused call costs nothing (spent_units = log cost) | E-01..E-05, E-07 (throttle mode, `rate_limit` mode) | 1930031 ACCEPT (verdict-1930031.md: E-01..E-08; O-1, O-2) |
| F-86 | Batch builds under provider failure keep the batch accounting exact | E-08 | 1930031 ACCEPT (verdict-1930031.md: E-01..E-08; O-1, O-2) |

## Restarts (D-94)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-90 | With builds (single and batch) running at `docker kill -s KILL`, everything else answers as before | K-01 | 1930031 ACCEPT (verdict-1930031.md: K-01..K-03 11/11 (99 billed = 99 counted)) |
| F-91 | Each running build ends `ready`/`failed` within 10 s of the first `/health` 200; `failed` leaves fields as they were | K-01 (timed) | 1930031 ACCEPT (verdict-1930031.md: K-01..K-03 11/11 (99 billed = 99 counted)) |
| F-92 | One build across the restart: ≤ 80 units; batch total ≤ `budget_units` | K-02 (log cost per build across the kill) | 1930031 ACCEPT (verdict-1930031.md: K-01..K-03 11/11 (99 billed = 99 counted)) |
| F-93 | Every billed unit, before and after the stop, counted in the dossier's and the batch's `spent_units` (in-flight may be counted too) | K-02: `spent_units` ≥ log cost and ≤ log cost + in-flight | 1930031 ACCEPT (verdict-1930031.md: K-01..K-03 11/11 (99 billed = 99 counted)) |
| F-94 | Refresh after the restart starts a new build; batch becomes `done` | K-03 | 1930031 ACCEPT (verdict-1930031.md: K-01..K-03 11/11 (99 billed = 99 counted)) |

## Upgrades (D-95)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-95 | Imports real exports of the frozen stage-1, stage-2 and stage-3 services preserving dossiers, candidates, history, feed, completed idempotent responses | X-01..X-03 | 1930031 ACCEPT (verdict-1930031.md: X-01..X-04 (O-4 only)) |
| F-96 | A stage-3 export keeps its builds: `?as_of=` and `/values` answer as stage 3 did, with the new keys | X-03 | 1930031 ACCEPT (verdict-1930031.md: X-01..X-04 (O-4 only)) |
| F-97 | After import `investors` is `unknown` (state and every kept build), no history entry; first ready build with a value adds `change` (`initial` when it is the first ready build) | X-01..X-03 + refresh | 1930031 ACCEPT (verdict-1930031.md: X-01..X-04 (O-4 only)) |
| F-98 | Imported citations remain citations served to this service | X-01..X-03 | 1930031 ACCEPT (verdict-1930031.md: X-01..X-04 (O-4 only)) |
| F-99 | Schema-4 round trip changes nothing (incl. batches, counter, origins, standing origins) | X-04 | 1930031 ACCEPT (verdict-1930031.md: X-01..X-04 (O-4 only)) |

## Screens (D-96)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-100 | Dossier screen shows investors (labelled list, names, citations, status), each field's origins and corroboration (since when), each candidate's origin | U-01, V at 375 and 1280 px | 1930031 ACCEPT (verdict-1930031.md: U at 375/1280, details opened; stage-2 ui 561/561) |
| F-101 | Stage-2 screen rules hold for the additions (375 px no horizontal scroll, focus, contrast, latest-read-wins) | U-02, S3 ui suite | 1930031 ACCEPT (verdict-1930031.md: U at 375/1280, details opened; stage-2 ui 561/561) |

## Cost (brief §4)

| # | Requirement | How | Evidence |
|---|---|---|---|
| F-110 | §4 workload both paths, both rounds: units, correct fields of 192, units per correct field, max build; log cost = sum of `spent_units` | W4 render and Kernel | 1930031 ACCEPT (verdict-1930031.md: render 9.775 (178/192), Kernel 6.448 (192/192), batch 960/100 ok) |
| F-111 | A rise against stage 3 (render 11.286, Kernel 7.357 over 168) explained in the delivery with numbers | I: delivery message vs W4 | 1930031 ACCEPT (verdict-1930031.md: render 9.775 (178/192), Kernel 6.448 (192/192), batch 960/100 ok) |
| F-112 | Batch check: 12 domains, budget 960 gives round-1 fields and units; tight budget (100) never exceeded, fields match obtained evidence | W4 `--batch` | 1930031 ACCEPT (verdict-1930031.md: render 9.775 (178/192), Kernel 6.448 (192/192), batch 960/100 ok) |

## Brief §5.4 coverage map

lineage parsing edge cases → F-20..F-22; own/aggregator/lookalike → F-23..F-25; origin rules 1-4 →
F-30..F-36; chains 1-4+ hops, cycles, unserved originals → F-31..F-34; `corroborated_since` across
refreshes and value changes → F-41..F-44; executives/investors member corroboration → F-45; investor
extraction → F-51..F-53; membership → F-55; per-name typing → F-59; batches → F-70..F-80; provider
failure → F-81..F-86; restarts with builds and a batch running → F-90..F-94; upgrades → F-95..F-99;
screens → F-100..F-101.
