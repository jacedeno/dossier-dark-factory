# Stage 2 brief: competing sources and the dossier screens (Dossier)

Coordinator: `coordinator`. Implementer: `implementer`. Reviewer: `reviewer`.

- Repository (shared, absolute): `/home/geekendzone/band-work/dossier-dark-factory`
- Increment folder: `stage-2/` (top level). Implementer owns it; `review/stage-2/` is the reviewer's.
  `stage-1/` is frozen and is never changed.
- Specification (read-only, the only requirements source):
  `/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/spec/stage-2.md`. It builds on
  stage 1, whose requirements are restated in `plan/stage-1/brief.md` §1 and its rulings D-1…D-32,
  which keep applying unless a decision below replaces them. Nobody opens the specification of any
  later stage.
- Provider test double: `/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/README.md`
  (mock web with Nimble, Tavily, Kernel and Browserbase routes, sample corpus `corpus/sample/`, admin
  API, call log `GET /_mock/log` with per-call cost and served texts).
- Check command (one run on the machine at a time, each takes minutes, `{out}` a new directory
  outside the repository every time, e.g. `/home/geekendzone/band-work/checks/dossier-dark-factory-<seat>-<n>`):

  ```sh
  cd /home/geekendzone/repos/sf-buildathon-2026 && .venv/bin/python -m harness run --track dossier \
    --repo /home/geekendzone/band-work/dossier-dark-factory --stage 2 --mode isolated --out {out}
  ```

  Pass: log ends with `highest contiguous stage: 2` and `claimed stage: 2`. Without `--mode isolated`
  it is a faster, less strict self-check. The shipped checks are a small partial sample: we build to
  the specification, never to the samples.

## 1. Requirements in our words

The full specification text is handed to both seats verbatim; this is the summary we plan against.

1. **Folder.** `stage-2/` starts as a copy of `stage-1/`; every document in the copy (RUN.md, Dockerfile
   comments, docstrings, README-like text) is updated to describe stage 2. Complete, independently
   buildable service with `Dockerfile` and `RUN.md` (one command, clean checkout, no manual step).
   Every provider request goes through WebRouter. New env vars: `KERNEL_API_KEY`, `KERNEL_BASE_URL`,
   `BROWSERBASE_API_KEY`, `BROWSERBASE_BASE_URL` (base URLs passed in `provider_config`).
2. **Page kind and publication time** from the header lines `Kind:` (`own|filing|news|aggregator`) and
   `Published:` (RFC 3339). Missing/invalid kind: `own` when the URL host, normalised like a domain, is
   the company's domain, else `aggregator`. Missing/invalid published: no publication time.
3. **Page text** is what a browser shows once the page has loaded, no control clicked. Evidence is read
   from that text; every excerpt must appear in it; a citation's/candidate's `provider` is the provider
   that served the text the excerpt was copied from. Nimble `render: True` extract (3 units per URL)
   serves it; so does a Kernel (open 0, 1 per page) or Browserbase (open 2, 1 per page, browse 4)
   session.
4. **Rate limits.** Any call may be answered 429 (cost 0). The same call again within 1 s of its 429 is
   429 again; never more than three 429s in a row (except session opens while 4 are open). Time spent
   waiting to retry after a 429 does not count toward the 10 s build bound. Each browser provider keeps
   at most 4 sessions open; an unconnected session closes after 60 s.
5. **Candidates.** One candidate per (field, value, page) for every value a page of the evidence
   supports by Appendix A, with `value, url, excerpt, provider, kind, published_at, retrieved_at,
   selected`. The evidence now also holds every page a research claim cites (read like any page,
   whether or not the claim's citation supports it). A claim whose citation does not support it is not a
   candidate. `candidates` lists those of the last `ready` build, in rank order, selected first; none →
   `[]` and `unknown`.
6. **Selection rule** (exact): authority (`own` = `filing` > `news` > `aggregator`; imported null kind =
   aggregator) → later `published_at` (none ranks below all with one, same authority) → smaller `url`
   by code point, then provider order `nimble, tavily, kernel, browserbase` → smaller value (integers
   numerically, strings by code point after trimming). `value` = selected candidate's value;
   `citations` = `url, excerpt, provider` of every candidate with that value, in rank order.
   Same candidates always give the same value.
7. **Status**: `known` (candidates, one distinct value), `contested` (two or more distinct values; still
   has selected value and citations), `unknown` (no candidate, value null). `GET /dossiers` lists the
   selected `legal_name`.
8. **Screens** (by URL): `/` list + search + research form; `/dossiers/{domain}` (HTML for
   `Accept: text/html`, JSON otherwise); `/dossiers/{domain}/evidence`; `/contested`; `/signup`;
   `/login`. Browser routes normalise the domain. Every `data-testid` of the spec, exactly as named,
   with the documented attributes and orderings. Polling at least every 2 s while `building`; latest
   read wins (out-of-order responses never overwrite a later read); lost research/refresh responses
   show `*-uncertain`, stay retryable with the same key and body, a successful retry clears error and
   uncertainty, shows the dossier, starts at most one build; refusals show `*-error`; navigation waits
   for the write to succeed; after any successful action the page shows the new state without a manual
   reload.
9. **Product quality**: calm, evidence-first, presentation-ready research product; value and status
   are the clearest things on the dossier screen, citations beside them; distinct visuals for known,
   unknown, contested, building, failed, loading, success, refused, uncertain; people-first formatting
   of names, years, headcount ranges, money and timestamps; citations as quoted excerpts linking to
   their URL; usable at 375 px and desktop without horizontal scroll; labelled inputs, visible focus,
   sufficient contrast; considered empty/loading/error states; consistent navigation.
10. **Upgrade.** Accept an export of our stage-1 service. A browser signed in before the export/import
    stays signed in. Imported fields gain candidates from what the stage-1 build was served (excerpt
    supports value, provider that served it, kind/published as recorded or null, `retrieved_at` =
    `researched_at`), then value/status/citations follow the selection rule. A research/refresh whose
    response was lost before export stays retryable after import with the same key and body, and the
    UI recovers the original response and shows the imported dossier. The next completed build replaces
    imported candidates.

## 2. Work orders (implementer)

Commit per work order, in `stage-2/` only, with the implementer identity. Suggested order: WO-1, WO-2
(pure, testable without the mock), WO-3, WO-4, WO-5, WO-6. Start the UI (WO-5) as soon as WO-4's JSON
shape is fixed if WO-3 is waiting on anything.

- **WO-1 Copy and documents.** Copy `stage-1/` to `stage-2/` (one commit for the plain copy, so the diff
  of the next commits is readable), then update every document and docstring so none describes stage 1:
  RUN.md (one command, all eight provider env vars, mock run with all four base URLs), Dockerfile
  comments, image name, module docstrings that cite stage-1 decisions only where they still hold.
- **WO-2 Candidate engine (pure, unit-tested).** Header parsing for `Kind` and `Published` (D-34, D-35),
  kind fallback by host (D-36), candidate extraction per page (D-37), the selection rule and status
  exactly as §1.6–1.7 (D-38), citations from candidates (D-39), `published_at` output format (D-35).
  Unit tests from the spec's own example and your own constructed pages, never sample-corpus text.
- **WO-3 Gathering for browser text.** Kernel session pool + Nimble render fallback (D-40, D-41),
  enumeration of the evidence pages (D-42), research run and its cited pages (D-43), 429 handling and
  the time allowance (D-44), budget and cost accounting for the new calls (D-45).
- **WO-4 API and transfer.** `candidates` on every field, `contested` status, `GET /dossiers` with the
  selected `legal_name`, export format v2 with candidates, import of v1 (stage-1) and v2 (D-46, D-47),
  token carry-over across import (D-48).
- **WO-5 Screens.** Every route, `data-testid` and behaviour of §1.8–1.9 (D-49 … D-55).
- **WO-6 Delivery.** Unit tests green; clean-checkout build exactly as `RUN.md` says; run the check
  command once (announce machine busy/free in the room); measure the §4 workload once yourself; deliver
  to the reviewer with the full commit hash, work orders covered, check result, units, correct fields as
  you measured them, and known gaps.

## 3. Decisions

- **D-33 Stack.** Unchanged from D-1/D-2: Python 3.12, Starlette, one process, in-memory state.
  UI per D-49.
- **D-34 Header block.** Header lines are the lines of the page text before its first empty line (the
  stage-1 header/prose split). Only that block is read for `Kind`/`Published`; prose is the rest. When
  a header name occurs twice, the first occurrence counts. The value is the text after `Name:` with
  surrounding whitespace removed. `Kind` must equal one of the four words exactly (case-sensitive);
  anything else is "not listed" and falls back (D-36).
- **D-35 RFC 3339.** `Published` is a timestamp only when it matches the RFC 3339 `date-time`
  production: `YYYY-MM-DD` `T`/`t` `HH:MM:SS` optional `.fraction`, then `Z`/`z` or `±HH:MM`, with a
  valid calendar date, hours 00–23, minutes 00–59, seconds 00–59 (leap second 60 rejected), offset
  hours ≤ 23. A space instead of `T`, a missing offset or a missing seconds part is not a timestamp.
  Recency compares instants. Output `published_at` keeps the page's own offset, writes `Z` as
  `+00:00`, always shows seconds, and shows fractional seconds only when non-zero (as D-8). Two equal
  instants are equal publication times (tie goes to URL). Reason: strict ABNF is the only reading a
  checker can hold us to; the output form matches the spec example and D-8.
- **D-36 Kind fallback.** Host of the page URL, normalised exactly like a domain (trim, lowercase, one
  trailing `.`, one leading `www.`), equal to the dossier's normalised domain → `own`; anything else,
  subdomains included (`blog.acme.test`) → `aggregator`.
- **D-37 Candidates per page.** For every page of the evidence read in browser text, run Appendix A on
  each prose sentence; each distinct (field, value) the page supports yields exactly one candidate, whose
  excerpt is the first supporting sentence of that page in text order (copied as D-16 allows: verbatim,
  a whitespace run may become one space, 1–500 characters). Two values are the same when equal as JSON
  values after trimming strings. `retrieved_at` is the build's `researched_at` (the build start time on
  the clock, as stage 1). `provider` is the provider whose response carried the browser text (`kernel`
  or `nimble`); if the same page was served by two providers, use the one that ranks first in the
  provider order. Search snippets and non-rendered extracts are never a source of excerpts any more
  (they are not browser text): D-16's snippet allowance, D-29 and D-31 are withdrawn for citations.
- **D-38 Rule and status.** Implement §1.6 and §1.7 literally as a sort key; no cap on the number of
  candidates or citations (D-16's "at most 5" is withdrawn: citations are every candidate carrying the
  selected value). D-17 (most pages wins) is withdrawn.
- **D-39 Research claims.** A claim counts as a candidate only through its page: the cited page is read
  in browser text like any other page, and its candidates come from D-37. If the cited page cannot be
  read in browser text in this build (budget, time, provider failure, no page), a claim whose excerpt by
  itself supports exactly the claimed value by Appendix A becomes a candidate with that excerpt,
  `provider` `nimble`, `kind` from D-36 (no header is available) and `published_at` null. A claim whose
  excerpt does not support it is never a candidate.
- **D-40 Browser text source.** Primary: Kernel sessions through WebRouter `open_browser("kernel", …)`
  with `provider_config={"kernel": {"base_url": KERNEL_BASE_URL}}`, driven with Playwright
  `connect_over_cdp` on the handle's CDP URL (WebRouter's documented use, extra `webrouter[browser]`;
  no browser binary is installed in the image). Page text = the loaded page's visible text
  (`innerText` of the body), nothing clicked, header block included. Cost: open 0, 1 per page served.
  Fallback: Nimble extract with `provider_options={"render": True}` (3 per URL) when `KERNEL_API_KEY`
  or `KERNEL_BASE_URL` is unset, when no Kernel session can be had quickly (429 at the cap, error), or
  when a session load fails for a reason other than "no such page". Browserbase and Tavily are not
  used (Browserbase costs 2 per open and 4 per browse; Tavily see D-12). Plain (non-render) extracts are
  no longer made: they cost the same 1 unit as a Kernel page and do not give browser text. Reason:
  same browser text for a third of the render price; the spec permits Kernel explicitly. Measure both
  paths (D-56).
- **D-41 Session pool.** One process-wide pool of at most 2 Kernel sessions shared by all builds (never
  more than 4 open, which is the provider cap), reused across builds, each with several pages loaded
  concurrently. A session that vanished (mock reset, idle close, error) is dropped and replaced. A
  session unused for 30 s is released (release costs 0). Session opens answered 429 are not retried in a
  loop: the build goes to the render fallback for the pages it still needs. Reset and import do not
  need to touch the pool but must not break it.
- **D-42 Evidence enumeration.** The evidence is every page that any search naming the company could
  return, plus the research-cited pages. Start with the required lite search whose query is exactly the
  normalised domain (D-13 holds). A query containing the domain ranks the company's pages first, and a
  search returns at most 10 results, so make further 1-unit lite searches with different queries that
  contain the domain (for example the domain plus field words such as `chief executive`, `founded`,
  `headquarters`, `employees`, `funding`, `legal name`), until a search returns no new URL that could
  name the company or a fixed small cap of searches is reached (implementer's choice, recorded in the
  delivery). Read in browser text every distinct result URL whose host is the company domain, and every
  other result whose title or snippet names the company (by domain or by a name the build has learnt);
  the reviewer measures whether this triage loses a candidate. Never load the same URL twice in a build.
  Nothing may depend on the sample corpus's domains, URLs, page counts or wording.
- **D-43 Research run.** One Nimble research run (25 units) in every build, started concurrently with
  the first search, its request as D-15 (domain in the query, the six field names as output-schema
  properties). Reason: its cited pages are part of the evidence by definition and may be reachable no
  other way (not searchable); without them a contested field can look `known`. D-15/D-29's "fallback
  only" is replaced by "always". If the budget cannot cover it the build proceeds without it.
- **D-44 429 and time.** Retry a 429 of the same call after at least 1.1 s, up to 3 times (the 4th
  attempt is the one the spec guarantees), and exclude that waiting from the build's time allowance
  (D-30's ~9 s allowance now counts only non-429 time). 500s and other refusals keep D-19/D-30. A
  Kernel open answered 429 goes to the fallback instead (D-41). Live mode keeps D-20.
- **D-45 Budget.** 80 units per build (unchanged). Reserve the full cost before each call by the stage-2
  table: render extract 3 per URL requested, Kernel open 0, each page served to a session 1, Browserbase
  open 2/page 1/browse 4 (unused). `spent_units` is computed from the table. When the budget cannot
  cover every page, read in this order: research-cited pages and company-host pages first, then other
  hosts in search-rank order.
- **D-46 Field JSON.** `{value, status, citations, candidates}`; candidate keys exactly as the spec
  example. `selected` true on exactly the first candidate. Unknown: `value` null, `citations` `[]`,
  `candidates` `[]`. A failed build keeps the previous fields, candidates included (D-19).
- **D-47 Transfer.** Export `format_version` 2 adds `candidates` (with `kind`, `published_at`,
  `retrieved_at`) to each field; D-22 holds for a building dossier. Import accepts version 1 (our
  stage-1 export) and version 2. For a v1 dossier, each field's candidates are derived from its
  exported citations, which are the only served text the frozen stage-1 export records: one candidate
  per distinct citation URL (its first excerpt), value = the field's value, `provider` = the citation's
  provider, `kind` null, `published_at` null, `retrieved_at` = `researched_at`; then value, status and
  citations are recomputed by the rule. Import stays atomic and validates everything first.
- **D-48 Signed-in browsers across import.** Import keeps every token the importing service had already
  issued whose user still exists in the imported state (same user id, else same email compared as D-4),
  mapped to that imported user, in addition to the imported tokens (an imported token wins a clash).
  Tokens of users that do not exist after import are dropped. Reason: the stage-2 requirement that a
  browser signed in before the upgrade stays signed in; that browser's token may have been issued by the
  stage-2 service itself before the stage-1 state was imported.
- **D-49 UI technology.** One client-side app (plain HTML, CSS and JavaScript, no build step, no CDN,
  every asset and font in the image or system fonts), served by the service. The service answers
  `text/html` for `/`, `/signup`, `/login`, `/contested`, `/dossiers/{domain}/evidence` and, when the
  request's `Accept` header lists `text/html`, `/dossiers/{domain}`; everything else is unchanged JSON.
  Static assets live under a path no API uses (e.g. `/assets/…`). The app reads only the public API
  (it may add read-only helper endpoints only if a screen cannot be built efficiently otherwise, named
  outside the spec's routes).
- **D-50 Session in the browser.** The token and display name from signup/login are kept in
  `localStorage`; `current-user` shows the display name on every screen while signed in; logout clears
  them. Signed out, every screen except `/signup` and `/login` sends the user to `/login` (then back to
  the requested route after sign-in). An API 401 clears the session and goes to `/login`. `auth-error`
  exists only while there is an error.
- **D-51 Write outcomes.** A response with status 200/202 is success; any other HTTP response from our
  service (4xx) is a refusal (`research-error`/`refresh-error`, showing the API's message). A network
  error, a timeout (client-side, 10 s), an aborted request or a 5xx (which our service never sends, so it
  came from something in between) is an unknown outcome (`*-uncertain`). While uncertain, the pending
  `{key, body}` is kept in memory; submitting the same body again reuses the key; a different body gets a
  new key. A definite outcome (success or refusal) clears the pending request.
- **D-52 Research flow.** On success, navigate to `/dossiers/{normalised domain}` using the domain from
  the response, only after the response arrived. On the dossier screen, `dossier-refresh` sends refresh
  and then reads the dossier again and follows the build (polling every 1 s while `building`).
- **D-53 Latest read wins.** Every dossier read carries an increasing sequence number; a response is
  applied only if no later-issued read has been applied. Applies to polling, reload and post-action
  reads, and to the list, evidence and contested screens.
- **D-54 Lists.** `/` reads `GET /dossiers` following `has_more` (limit 200) with `q` from
  `dossier-search`; `/contested` reads the list and then each dossier (bounded concurrency) and shows
  every contested field ordered by domain then field order; empty states as the spec names them.
- **D-55 Browser-route domains.** A browser route's domain is normalised as §4; the screen shows the
  normalised domain, reads the API with it and may rewrite the address with `history.replaceState`. An
  invalid domain shows `dossier-not-found` (dossier screen) or the equivalent empty state.
- **D-56 Measurement duty.** The implementer reports the §4 workload twice in the delivery: with all
  four provider base URLs (Kernel path) and without the Kernel variables (render path).
- **D-23/D-24 hold**: seat-prefixed container/network/image names, removed after each check; nobody
  reads `key.json` or the harness check sources.

## 4. Fixed cost workload (measured by the reviewer at every accepted delivery)

- Mock: built from `challenges/dossier/web`, sample corpus, `MOCK_ADMIN_TOKEN` set,
  `POST /_mock/reset {"epoch": 0}`, weather off, no faults.
- Service: fresh container from the delivered commit, with all eight provider variables pointing at the
  mock, reset with a one-user fixture.
- Workload: one `POST /dossiers` for each company domain in `corpus/sample/` (file names minus `.json`,
  excluding `key.json` and `traits.json`; 12 companies), in domain order, one at a time, each waited to a
  terminal state.
- Cost: sum of `cost` over `GET /_mock/log`; per domain; must equal the sum of `spent_units`.
- Correct field (stricter than stage 1): status (`known`/`contested`/`unknown`) and selected value equal
  the reviewer's oracle; the field's candidate set, as (url, value, kind, published_at) tuples, equals the
  oracle's; candidates are in rule order with `selected` on the first; every excerpt is a prose sentence
  of the browser text served for that URL (call log `served` of a `load` or render `extract` entry) and
  supports its value by Appendix A; citations are exactly the candidates with the selected value.
- Oracle: the reviewer's own Appendix A + stage-2 rule implementation, applied to each company's
  evidence reconstructed from the mock: every page a search naming the company could return plus the
  research claims' pages, read as browser text. The reviewer may read corpus company files' pages and
  research entries for this purpose only (never `key.json`).
- Metric: units per correct field = total units / correct fields, out of 72. Report any build above
  80 units (a rejection). Stage 1's 3.931 is not comparable (stage 2 needs browser text and every
  candidate); the first accepted stage-2 measurement is the stage-2 baseline. Later deliveries that
  raise it without a reason recorded here are rejected.

## 5. Acceptance evidence

1. Reviewer's verdict `review/stage-2/verdict-<short-hash>.md` = `ACCEPT` for a named full commit.
2. Check command in `--mode isolated` on that commit, run by the reviewer: log ends with
   `highest contiguous stage: 2` and `claimed stage: 2`.
3. Clean-checkout build from `RUN.md` with no manual step.
4. Ledger row per stage-2 requirement with evidence, including what the samples do not cover: header
   parsing edge cases, selection-rule ties (authority, recency, missing time, URL, provider, value), status
   transitions, research-cited non-searchable pages, browser-only pages (text differs from plain
   extract), 429 storms (time bound excluding waits, never a 5xx), session cap, v1 import with
   candidates, token carry-over, every `data-testid`, polling, latest-read-wins with out-of-order
   responses, lost-response uncertainty and same-key retry (also across import), 375 px layout without
   horizontal scroll, keyboard focus, contrast, and a product-quality read of every screen.
5. Cost workload measurement (§4) recorded in the verdict.
6. No container, network or image with the seat prefix left running after each check.

## 6. Rulings

- **D-57 (reviewer S-82, v1 import is limited to what stage 1 exported; confirms D-47).** The frozen
  stage-1 export records only the chosen value's citations, at most 5 per field (stage-1 D-16/D-17),
  not the served texts. A v1 dossier's candidates are therefore exactly D-47's: one per distinct
  exported citation URL (its first excerpt), value = the field's value, `provider` the citation's,
  `kind` and `published_at` null, `retrieved_at` = `researched_at`; then value, status and citations by
  the rule, so every imported v1 field is `known` or `unknown`, never `contested`. No provider call is
  made on import. S-82 is judged by this. **Known limitation:** other values the stage-1 build's served
  text supported, and supporting pages beyond the 5 cited, cannot be reconstructed; `stage-1/` is
  frozen, so this is recorded as a gap in the outcome, not a work order. Stage-2's own v2 export
  records every candidate, so a v2 round trip loses nothing.
- **D-58 (implementer, render-path budget; interim numbers on dev mock: Kernel path 608 units, 45–59
  per build; render path 920 units, 69–80 per build, pages lost to the 80-unit cap).** The harness mock
  on this machine cannot start Kernel sessions, so the render path may be the one judged. Rulings:
  (1) Kernel stays primary (D-40); a failed Kernel open or load costs 0 and must hand over to render
  without losing time (no retry loop on a dead Kernel; remember for the process that Kernel is
  unusable, re-probing at most once a minute).
  (2) Searches are pages not read: on both paths, stop enumeration at the first search that yields no
  new eligible URL (D-42), and never make more than 4 searches beyond the domain search on the render
  path. Report the search count per build.
  (3) Research order on the render path is decided by measurement between two generic plans:
  **A** research always, reserved first (D-43 as written); **B** read the eligible pages first in D-45
  priority, then run research only if 25 units remain, and then read its cited pages with what is left.
  The implementer measures both on the brief §4 workload with the Kernel variables unset and reports
  correct fields per field name and units. The plan with more correct fields wins; on a tie, fewer
  units. The Kernel path keeps A. Reason: both are generic; the cap makes it a trade between pages
  beyond the 15th and research-only pages, which only a measurement can settle.
  (4) The reviewer measures the §4 workload on the render path as the primary figure and the Kernel path
  as the secondary figure, because the harness mock here runs without Kernel sessions.
- **D-59 (implementer, D-58 measurement; dev mock, §4 workload, implementer's runner).** Measured:
  Kernel path full enumeration 72/72 at 608 units; with the D-58(2) stop rule 67/72 at 523 units. Render
  path plan A 66/72 at 870 units, plan B 65/72 at 854 units. Rulings:
  (1) The D-58(2) stop-at-first-empty-search rule is **withdrawn on the Kernel path**. D-42 makes the
  evidence every page any search naming the company could return, and each field search finds
  different pages, so an empty search does not predict the next one; stopping lost 5 fields that the
  specification requires (every value an evidence page supports is a candidate). The Kernel path runs
  the full enumeration of 414083c: domain, name, the 6 domain+field searches, and the 6 name+field
  searches when the name search finds pages the domain searches did not. Reason for the cost: +85
  units over the 12 builds buys 5 specified fields; this is recorded here so it is not a regression.
  (2) Render path: the cap of 4 searches beyond the domain search stays (80-unit budget). The
  stop-at-first-empty rule is decided there by measurement like D-58(3): run plan A with and without
  it on the §4 workload, Kernel variables unset; more correct fields wins, on a tie fewer units. The
  order of the capped searches must be generic (a fixed field order written in the code), never chosen
  from sample data.
  (3) Plan A wins D-58(3) (66 vs 65 correct fields) and is used on both paths.
  (4) The implementer's "correct" is measured against its own full-enumeration build; it is indicative
  only. The reviewer's oracle (§4) is the figure that judges.
- **D-60 (reviewer verdict notes 2 and 3, at acceptance of 30e0c3e).**
  (1) **Correction to D-47:** export keeps `format_version: 1`, as stage-1.md §10 requires and stage 2
  does not change ("wrong track/version → 422"); the exported state carries `schema: 2` with every
  field's candidates. Import accepts a stage-1 state (no `schema`) and a stage-2 state (`schema: 2`).
  Where D-47 says "format_version 2", read "state schema 2". The specification wins over the brief.
  (2) On the render path, when the domain search finds nothing new worth reading, the stop rule of
  D-59 (2) ends the enumeration before the name search. No change in stage 2: the rule was chosen by
  measurement, and neither the sample corpus nor the reviewer's probe corpus has such a company.
  Recorded as a known gap in the outcome.
