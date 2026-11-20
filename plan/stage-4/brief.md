# Stage 4 brief: independent sources, batches and provider failure (Dossier)

Coordinator: `coordinator`. Implementer: `implementer`. Reviewer: `reviewer`.

- Repository (shared, absolute): `/home/geekendzone/band-work/dossier-dark-factory`
- Increment folder: `stage-4/` (top level). Implementer owns it; `review/stage-4/` is the reviewer's.
  `stage-1/`, `stage-2/` and `stage-3/` are frozen and are never changed.
- Specification (read-only, the only requirements source for this increment):
  `/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/spec/stage-4.md`. Stages 1–3 keep
  applying as restated in `plan/stage-1/brief.md`, `plan/stage-2/brief.md` and `plan/stage-3/brief.md`
  with their rulings D-1…D-78, unless a decision below replaces one. This is the last increment of the
  dispatch; nobody opens the specification of any other stage.
- Provider test double: `/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/README.md`
  (mock web, sample corpus `corpus/sample/`, admin API incl. faults, epoch and weather, call log
  `GET /_mock/log` with per-call cost and served texts; the served text now carries the header lines
  `Registrant`, `Canonical`, `First-Published-By`). Never the live web, never a real key.
- Check command (one run on the machine at a time, announce start and end in the room, `{out}` a new
  directory outside the repository every time, e.g. `/home/geekendzone/band-work/checks/dossier-dark-factory-<seat>-<n>`):

  ```sh
  cd /home/geekendzone/repos/sf-buildathon-2026 && .venv/bin/python -m harness run --track dossier \
    --repo /home/geekendzone/band-work/dossier-dark-factory --stage 4 --mode isolated --out {out}
  ```

  Pass: log ends with `highest contiguous stage: 4` and `claimed stage: 4`. Without `--mode isolated`
  it is a faster, less strict self-check. The shipped checks are a small partial sample: we build to the
  specification, never to the samples. Nobody reads the check sources or `key.json`.
- Machine hygiene: every container, network and image is named `dossier-dark-factory-<seat>-…` and is
  removed when the check ends; none is left running at the final report.

## 1. Requirements in our words

The specification text is handed to both seats verbatim; this is the summary we plan against.

1. **Folder.** `stage-4/` starts as a plain copy of `stage-3/`; every document in the copy (RUN.md,
   Dockerfile comments, module docstrings, image name `dossier-stage-4`) is then updated so none
   describes stage 3. Complete, independently buildable service; `RUN.md` has one command that builds
   and starts it from a clean checkout with no manual step. Every provider request goes through
   WebRouter.
2. **Budgets.** New general rule: spending never exceeds a budget the specification or the caller sets
   (80 units per build, and a batch's `budget_units`).
3. **Lineage header lines.** `Registrant: <domain>`, `Canonical: <URL>`, `First-Published-By: <domain>`
   read from the header block; domains and the `Canonical` host normalised as §4. No valid
   `Registrant` → the registrant is the normalised host of the page's own URL.
4. **Own pages.** Kind `own` only when the registrant is the company's domain. Any other page stating
   `Kind: own` ranks and reports as `aggregator`. A page stating `Kind: own` whose registrant is not the
   normalised host of its own URL is a **lookalike**.
5. **Origins.** Each page has one origin: (1) its `First-Published-By`; else (2) when its `Canonical`
   URL is not its own URL, the origin of the original at that URL (obtained from a provider by the
   build), following at most three `Canonical` URLs in a row; at a fourth, or when no provider serves a
   page at the URL, the host of that URL; else (3) the company's domain for a lookalike; else (4) its
   registrant. Same origin = one source. Candidates gain `origin`. Each field gains `origins` (distinct
   origins of the candidates with the selected value, sorted; `[]` when unknown), `corroborated`
   (≥ 2 origins) and `corroborated_since` (time of the earliest ready build after which the selected
   value has had ≥ 2 standing origins, else null; standing origins accumulate over ready builds since
   the value became selected, and reset when the value changes). Imported candidates count as gathered
   at the imported `researched_at` (a stage-3 export: at each of its builds' times); imported candidates
   without an origin take the normalised host of their URL. For `executives` and `investors` the keys
   follow the members (spec text).
6. **Investors.** Eighth field after `executives` everywhere fields are listed, feed numbering last.
   Appendix A field with statement phrases `investor`, `investors`, `led by`, `backed by`,
   `participated`; investor names extracted per the spec (runs of capitalised words, ≥ 2 words ending in
   `Ventures|Capital|Partners|Fund|Investments|Holdings|Equity`, plus the run directly after `led by` /
   `backed by` in an excerpt with an amount); A.2 rules 1–4; an excerpt supports every investor name it
   contains. Candidate value = one name; never from research. Member = a name with an `own`/`filing`
   candidate or with candidates from ≥ 2 distinct origins. Value = sorted member names or null; `known`
   iff a member exists, else `unknown` (never `contested`). `selected`, `candidates` order, `citations`,
   `true_from` (member: earliest non-null; field: latest member's, null if any null), `/values`,
   per-name history typing, and screens as `executives` — all per the spec text.
7. **Batches.** `POST /batches` (idempotent write path, `Idempotency-Key` required) and
   `GET /batches/{id}` (owner only, else 404). Validation table per the spec, `budget_units` integer
   1–100000 with 422 for any non-integer type. New domains get a dossier and their first build under the
   batch; existing dossiers are not researched and cost nothing. `spent_units` ≤ `budget_units`; each
   build ≤ 80; costs also count in the dossier. When the budget runs out the remaining builds complete
   with what they obtained. `state` `running` while any of the batch's builds runs, then `done`.
8. **Provider failure.** A 5xx or 429 answer: the build continues and may repeat the request through the
   same or another provider. Every call to some providers failing while `nimble` answers → `ready` with
   all fields the reachable evidence supports; every research run failing while search and extract
   answer → `ready`; every call to every provider failing → `failed` within §8's time bound; refused
   calls cost nothing.
9. **Restarts with running builds.** Batches persist like everything else. A build running at the stop
   ends `ready` or `failed` within 10 s of the first 200 from `/health`; one build across the restart
   (≤ 80 units total; batch total ≤ budget); every unit billed before and after the stop counts in the
   dossier's and the batch's `spent_units` (in-flight calls may be counted too). Refresh afterwards works.
10. **Upgrades.** Accept our stage-1, stage-2 and stage-3 exports (stage-3 keeps its builds; `as_of` and
    `/values` answer from them with the new keys). Imported state has `investors` `unknown`, in every
    kept build too, no history entry; the first ready build with a value adds a `change` (or `initial`
    when it is the dossier's first ready build).

## 2. Work orders (implementer)

Commit per work order, in `stage-4/` only, with the implementer identity. WO-2 and WO-3 are pure and
testable without the mock and can start right after WO-1.

- **WO-1 Copy and documents.** Plain copy of `stage-3/` (one commit, excluding caches), then update every
  document and docstring so none describes stage 3 (RUN.md, Dockerfile comments, image name
  `dossier-stage-4`, docstrings citing decisions only where they still hold).
- **WO-2 Lineage, kind and origin engine (pure, unit-tested).** Header parsing of the three lines
  (D-79), URL equality (D-80), kind and lookalike (D-81), origin resolution with a pluggable "fetch
  original" function, chain limit and host substitution (D-82). Unit tests from the spec's rules and
  constructed pages, never sample-corpus text.
- **WO-3 Investors engine (pure, unit-tested).** Extraction (D-84), membership, value, status,
  candidates order, citations, `true_from`, per-name history typing (D-85).
- **WO-4 Corroboration.** `origins`, `corroborated`, `corroborated_since` for the six fields,
  `executives` and `investors` in the current read, `?as_of=`, `/values`, history-consistent across
  refreshes and imports (D-86, D-87).
- **WO-5 Gathering.** Fetching originals within the build (D-83), investors evidence (D-88), budget
  order measured on the §4 workload (D-88).
- **WO-6 Batches.** `POST /batches`, `GET /batches/{id}`, validation, idempotency, shared budget,
  concurrency, persistence (D-89 … D-92).
- **WO-7 Provider failure and restart accounting.** Failover and the three outcomes (D-93), durable
  per-call reservation and interrupted builds (D-94).
- **WO-8 Transfer.** Export state schema 4; imports of schema absent, 2, 3, 4 (D-95).
- **WO-9 Screens.** Investors and the origin/corroboration information on the dossier screen (D-96).
- **WO-10 Delivery.** Unit tests green; clean-checkout build exactly as RUN.md says; one check run
  (announce busy/free); restart self-test with a build running at the kill; the §4 workload on both
  paths; deliver to the reviewer with the full commit hash, work orders covered, check result, units and
  correct fields per round and per path, search count and original-fetch count per build, and known gaps.

## 3. Decisions

- **D-79 Lineage lines.** Read from the header block exactly as D-34 (lines before the first empty
  line, first occurrence of a name wins, value trimmed). `Registrant` and `First-Published-By` are valid
  only when the value, normalised as a §4 domain (trim, lowercase, one trailing `.`, one leading `www.`),
  is a valid host name; an invalid one counts as absent. `Canonical` is valid only when it parses as an
  absolute `http`/`https` URL with a host that normalises to a valid host name; invalid counts as absent.
  The registrant of a page with no valid `Registrant` is the normalised host of its own URL.
- **D-80 URL equality** (for "the `Canonical` URL is not the page's own URL" and for matching an original
  to a page already read). Two URLs are the same when scheme (case-insensitive), normalised host, port
  (default port of the scheme dropped), path (empty path = `/`) and query are equal; the fragment is
  ignored. Nothing else is rewritten (no trailing-slash or percent-encoding folding).
- **D-81 Kind and lookalike.** First the stage-2 kind (stated `Kind`, else the D-36 host fallback). Then:
  if that kind is `own` and the registrant is not the company domain, the kind is `aggregator` (this
  covers both a stated `Kind: own` and the host fallback); a stated `filing`/`news`/`aggregator` is
  kept whatever the registrant. Lookalike = the page *states* `Kind: own` (exactly, D-34) and its
  registrant is not the normalised host of its own URL. Candidates report the resulting kind; the
  stage-2 selection rule ranks by it. Imported candidates keep their exported kind.
- **D-82 Origin resolution.** Per the spec's rule order, per page. Rule 2 applies only when the page has a
  valid `Canonical` and it is not the page's own URL (D-80). Following: hop 1 is the page's canonical,
  each further hop is the canonical of the original just obtained, at most three hops; where a fourth
  hop would be needed, the host of that fourth URL is the origin of the third original. When the
  original at a hop is not served (the provider answers "no page", or every attempt and failover for
  that URL is refused or times out, or the build's or batch's budget cannot cover the fetch), the
  normalised host of that URL is used in its place. A cycle is handled by the hop limit. Within one
  build an original is obtained at most once (cache by D-80 URL); a page already read in this build is
  its own original (no new call). Origins are resolved only for pages that yield at least one candidate.
  A D-39 fallback candidate (claim excerpt, page not read) has origin = normalised host of its URL.
- **D-83 Obtaining originals.** An original is needed only for its header block, so it is fetched with
  the cheapest call that returns the served text: a Nimble plain extract (1 unit, no `render`). It yields
  no candidates (it is not browser text) unless it is itself an evidence page read in browser text in
  this build. Every build obtains its originals afresh (no reuse across builds). Rule 1 first: a page
  with a valid `First-Published-By` never triggers a fetch.
- **D-84 Investor extraction.** Reuse the `ceo` path's tokenisation of A.4 (`_person_values`): blank out
  every occurrence of the company name and of the five statement phrases (phrase matching as for the other
  fields: same case handling, whole words, longest phrase first so `investors` is taken before
  `investor`); each blanked occurrence separates the words around it. A capitalised word is A.4's;
  trailing punctuation (`,` `.` `;` `:` `)` etc.) ends the word and the run and is not part of the name;
  words are joined in a run only by exactly one space. Take the maximal runs; a run of ≥ 2 words whose last
  word is one of the seven listed words (exact, case-sensitive) is an investor name. Additionally, when
  the excerpt contains an amount (A.4, D-26/D-28 (b): any amount, whole or not), the maximal run
  beginning at the first character after `led by` + one space, or `backed by` + one space, is an investor
  name whatever its length or last word. The name is the run's text as written. A.2 rules 1–4 decide
  whether the excerpt is a statement at all (names the company, has a statement phrase of `investors`,
  no negating phrase, single sentence as in our engine); rule 5 is replaced: the excerpt supports every
  investor name it contains (zero names → no support). One candidate per (name, page), excerpt = the
  page's first supporting sentence (D-37). Research requests keep the six field names; no research claim
  and no D-39 fallback ever yields an investors candidate.
- **D-85 Investors field.** Ranking: the stage-2 rule over all investors candidates (kind order,
  recency, URL as in D-38). `selected` true on every candidate whose name is a member. `status` `known`
  iff ≥ 1 member, else `unknown` with `value` null, `citations` `[]`, `true_from`/`learned_at` null,
  `origins` `[]`, and `candidates` still listing every gathered candidate in rank order, each `selected`
  false (the spec says `candidates` lists every candidate; unlike the other fields, investors can have
  candidates without a value). Value equality for history:
  equal sorted arrays of names. History typing per the spec's per-name rule; a name only in the earlier
  value never counts as a correction, so any removal makes the entry a `change`; earlier value null →
  `change` (or `initial` on the first ready build). The earlier value's `true_from` is the field's
  current `true_from` just before the build completes (D-76 analogue). Entry `true_from` = the new
  value's field `true_from`. Feed order: six fields of §4, `executives`, `investors`.
- **D-86 Standing origins and `corroborated_since`.** Only ready builds gather (D-62). "Since the value
  became the selected value" includes the build that made it selected. For a single-value field:
  standing origins = union of origins of candidates with the selected value in every ready build from the
  one that added the field's latest history entry onward; `corroborated_since` = time of the first of
  those builds after which that union has ≥ 2 entries, or null. For `executives`/`investors`: per current
  member, the union of origins of that member's candidates over the ready builds from the one after
  which it last became a member onward; the member's reach time = time of the first build after which its
  union has ≥ 2; `corroborated_since` = the latest reach time over the current members, null when a
  member has none or the field is `unknown`. A member that leaves and returns starts again.
  Imported state: a stage-1/stage-2 import is one gathering build at `researched_at`; a stage-3 import's
  builds gather at their times; imported candidates without an origin take the normalised host of their
  URL. Since the times come from builds in order, a value or member that reached ≥ 2 keeps its time
  until it stops being selected.
- **D-87 The new keys in other reads.** `?as_of=`: computed from the builds and history up to the chosen
  build only. `/values`: `origins` and `corroborated` from the candidates holding on `true_at` that carry
  the chosen value (members' candidates for `executives`/`investors`); `corroborated_since` = the value
  the `?as_of=` read of the same `as_of` gives for that field when the `/values` value equals that read's
  selected value, else null (standing origins are defined only for the selected value). Export and
  import carry candidates' `origin`. `/history` and `/changes` entries are unchanged in shape.
- **D-88 Gathering and cost.** Investors evidence comes from the same enumeration (D-42, D-59, D-73):
  funding pages are already read; on the Kernel path add at most one investors search containing the
  domain (fixed generic query in the code), on the render path decide by measurement whether it earns
  its unit. Originals (D-83) are fetched after each read wave for the candidate pages of that wave; on
  the render path the priority between originals and further pages is decided by measurement on the §4
  workload (both rounds): more correct fields wins, on a tie fewer units. All of D-73's rules hold (no
  URL read twice in a build, every build reads afresh, 80-unit cap). Report each saving with numbers.
- **D-89 Batch validation and order of checks.** Order: auth (401) → `Idempotency-Key` absent/empty
  (400) → key > 255 (422) → body a JSON object else 400 → claimed-key resolution (replay 200 identical
  body / 409) → `domains` present and an array else (missing 422, other JSON type 400) → length 1–50
  else 422 → every entry a string else 400 → every entry valid after §4 normalisation else 422 → no two
  equal after normalisation else 422 → `budget_units` present, an integer (a JSON number whose value is
  integral and not a boolean; `1.5`, `"200"`, `true`, `null` → 422) and 1–100000, else 422. The
  replay-comparison body is the JSON value of `domains` and `budget_units` as sent. Unknown keys are
  ignored.
- **D-90 Batch ids, response and ownership.** `batch_id` = `b_<n>`, one service-wide counter starting at 1
  after reset, persisted, never reused after import (next = max(counter, highest imported) + 1).
  `dossiers` in request order, normalised, each with the dossier's state at the moment of the response
  (`GET` gives current states). `state` `running` while any build the batch started is running, else
  `done` (a batch that started no build is `done` at once). Another user's or an unknown id → 404
  `not_found`; no token → 401. A domain whose dossier is created concurrently by another request belongs
  to whichever request created it (one dossier, one build); the batch counts only builds it started.
- **D-91 Shared budget.** Every call of a batch build reserves its full cost against both the build's 80
  and the batch's remaining budget before it starts (atomically across the batch's builds); a call that
  does not fit either is not made, and the build may still make a cheaper call that fits (same rule as
  D-18). A refused call (5xx/429) releases its reservation; a timeout or connection failure keeps it. To
  let every build make its required domain search, the batch sets aside 1 unit per new build, in request
  order, at creation (while the budget lasts), and each build's domain search draws from its set-aside.
  The batch's builds start at once and run concurrently. A build that obtained nothing because the
  budget had no room completes `ready` with all fields `unknown` (spec: "complete with the pages and
  research claims they have obtained"); a build whose every attempted call was refused by providers is
  `failed` as before.
- **D-92 Batch persistence.** Batches, their counter and their spend are durable like the rest of the
  state (D-71), survive restarts, are exported and imported (schema 4) and are cleared by reset.
- **D-93 Provider failure.** Retries as D-19/D-30/D-44. Failover: Kernel refused → render (existing);
  render extract refused after its retries → Kernel when available; a Nimble search refused after its
  retries → the same query once through Tavily search at `lite` depth (8 units, `max_results` 10) when
  `TAVILY_API_KEY` is set; a research run refused after its retries → the build continues without it.
  Tavily extract is not browser text and gives no candidates. A build in which no call succeeded ends
  `failed` within the D-30 allowance. Refused calls cost 0.
- **D-94 Restart accounting.** A call's reservation is persisted durably before the call is sent and
  settled after it (kept on success/timeout, released on refusal), so a restart counts every billed unit
  and possibly in-flight ones. A build found running at start is closed `failed` before `/health` answers
  200 (D-71), with its persisted spend counted in its dossier and its batch; its batch becomes `done` when
  none of its builds runs. Reads of everything else answer as before the stop.
- **D-95 Transfer.** Export keeps `format_version: 1`; state `schema: 4` adds per candidate `origin`, the
  investors field and its history and feed entries, the data needed to recompute standing origins
  (build records with candidates and origins), batches and the batch counter. Import accepts schema absent,
  2, 3 and 4, validates first, is atomic. Imported stage-1/2/3 state: `investors` `unknown` in the state
  and in every kept build, no history entry; candidates' origins per D-86. A schema-4 round trip changes
  nothing.
- **D-96 Screens.** On the dossier screen: investors as a labelled list (name, citations, status), no
  stage-2 `data-testid`; each field shows its origins and whether it is corroborated (and since when,
  people-first date), each candidate its origin. `/contested` considers only the six fields of §4. All
  stage-2 screen rules (375 px, focus, contrast, latest-read-wins) apply to the additions.
- **D-97 Measurement duty.** The implementer reports the §4 workload on both paths at delivery.
- D-23/D-24 hold (seat-prefixed names, cleanup; nobody reads `key.json` or check sources).

## 4. Fixed cost workload (measured by the reviewer at every accepted delivery)

- Mock: built from `challenges/dossier/web`, sample corpus, `MOCK_ADMIN_TOKEN` set,
  `POST /_mock/reset {"epoch": 0}`, weather off, no faults.
- Service: fresh container from the delivered commit, provider variables pointing at the mock; render path
  (Kernel variables unset) is the **primary** figure, Kernel path secondary (D-58 (4)). Reset with a
  one-user fixture; clock per D-78.
- **Round 1:** one `POST /dossiers` per company domain in `corpus/sample/` (12 companies, domain order),
  one at a time, each waited to a terminal state. **Round 2:** `POST /_mock/epoch {"epoch": 1}`, clock to
  the next day, one refresh per domain in the same order. (Same as stage 3, so the figures compare.)
- Cost: sum of `cost` over `GET /_mock/log`; must equal the sum of `spent_units`.
- Correct field: as stage 3 §4, extended with each candidate's `origin` and kind (D-81), the field's
  `origins`, `corroborated` and `corroborated_since`, and the investors field by D-84/D-85.
  8 fields × 12 companies × 2 rounds = 192.
- Oracle: the reviewer's own implementation of Appendix A, the stage-2 rule, D-61/D-63, the lineage and
  origin rules and D-84/D-85, applied to each company's evidence per epoch reconstructed from the mock
  (corpus company files may be read; never `key.json`).
- Batch check (correctness, not the metric): in a fresh service, one `POST /batches` with the 12 domains
  and `budget_units` 960 gives the same fields and units as round 1; a second fresh run with a tight budget
  (e.g. 100) never exceeds it and every field matches the evidence its builds obtained.
- Metric: units per correct field = total units / correct fields out of 192, per path. Any build above 80
  is a rejection. Stage-3 baseline: render 11.286, Kernel 7.357 (over 168). The first accepted stage-4
  measurement is the stage-4 baseline; a rise against stage 3 must be explained in the delivery by the
  new fields and originals, with numbers.

## 5. Acceptance evidence

1. Reviewer's verdict `review/stage-4/verdict-<short-hash>.md` = `ACCEPT` for a named full commit.
2. Check command in `--mode isolated` on that commit, run by the reviewer: log ends with
   `highest contiguous stage: 4` and `claimed stage: 4`.
3. Clean-checkout build from `RUN.md` with no manual step.
4. Ledger row per stage-4 requirement with evidence, including what the samples do not cover: lineage
   parsing edge cases, own/aggregator/lookalike, origin rules 1–4, canonical chains of 1–4+ hops, cycles,
   unserved originals, `corroborated_since` across refreshes and value changes, executives/investors
   member corroboration, investor extraction (suffix runs, `led by`/`backed by` with and without amount,
   company name and phrases as separators), membership, per-name typing, batches (validation table incl.
   type cases, idempotency, ownership, shared budget never exceeded, existing domains cost nothing,
   `running`/`done`), provider failure (Tavily/Kernel/Browserbase down, research down, everything down
   within the time bound, refusals cost 0), restarts with builds and a batch running at the kill
   (spend ≤ 80 and ≤ budget, units counted, terminal within 10 s), upgrades from real exports of the
   frozen stage-1/2/3 services and a stage-4 round trip, screens at 375 px and 1280 px.
5. §4 workload measurement in the verdict, both paths, both rounds, plus the batch check.
6. No container, network or image with the seat prefix left running after each check.

## 6. Rulings

- **D-98 (implementer R-1, an original that later turns out to be an evidence page).** Option (a): read
  it in browser text when it later qualifies as an evidence page in the same build, even though a plain
  extract already fetched it for its header block. D-73's "never read the same URL twice" means two
  browser-text reads; a D-83 lineage fetch is not one, and skipping would lose candidates the
  specification requires (every evidence page's supported values). The reverse case stays as built: a
  queued unread evidence page needed as an original is read once in browser text and is its own original.
  The implementer reports how often (a) happens on the §4 workload (units it costs). Reason: correct
  fields outrank one unit; the case is rare and measurable.
- **D-99 (implementer delivery 1930031, note 2, extends D-93).** Once a Nimble search in a build has been
  refused past its retries, the build sends its later searches straight to Tavily `lite` (8 units each)
  instead of retrying Nimble first. Accepted: otherwise the retries use up the D-30 time allowance and the
  build reads nothing; the cost applies only under a Nimble search outage and stays inside the 80-unit
  and batch budgets. Delivery note 1 (a batch build reserves its research run first, so a tight batch
  budget is taken by the first builds) is within D-91 and recorded as a known gap, not a work order.
- **D-100 (reviewer verdict c4e9b20, observation O-1).** No change. A refresh during a full Nimble and
  Kernel outage with Tavily answering ends `ready` with every field `unknown`: its Tavily searches
  succeed, so stage-1 §8 does not let it end `failed`, and the fields are those the obtained evidence
  supports (none, since no browser-text reader answers). Ending it `failed` would contradict §8; skipping
  the failover would need the build to know in advance that every reader is down. The specification
  guarantees `ready` with full fields only while `nimble` answers. Recorded as a known gap in the
  outcome. O-2 (first build after a Kernel outage starts) is the stage-3 D-41 design, also a known gap.
