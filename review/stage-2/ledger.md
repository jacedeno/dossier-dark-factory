# Stage 2 requirement ledger

Source: `challenges/dossier/spec/stage-2.md` (verbatim in the handoff) and `plan/stage-2/brief.md` at
`295a4f050674abd3f219f9a63e5ed373c0ac2b96` (decisions D-33..D-56). Stage-1 requirements keep applying
(`review/stage-1/ledger.md` R-01..R-69); the rows below are the stage-2 additions and the inherited
rows stage 2 changes. One row per requirement.

**How** names the check:
- `H`: the provided harness check, `--mode isolated`, run by the reviewer.
- `S1`: the stage-1 probe suite `review/stage-1/probes/probes.py` re-run against the stage-2 service
  (every inherited R-row whose check is a P-number), with the stage-2 shape tolerated.
- `Q-nn`: a stage-2 reviewer probe in `review/stage-2/probes/` (API probes `probes2.py`, browser
  probes `ui.py`).
- `W`: the cost workload `review/stage-2/probes/workload.py` (brief §4), scored by the oracle in
  `review/stage-2/oracle/` (`stage2.py`, `evidence2.py`, self-tests `test_stage2.py`).
- `I`: inspection of the delivered files.
- `V`: the reviewer looking at the UI (screenshots at 375 px and 1280 px, kept under the verdict's
  evidence folder outside the repository).

**Evidence** is filled in per delivery and refers to the verdict file.

## Delivery (job text, §2 additions)

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-01 | `stage-2/` is a complete, independently buildable service with `Dockerfile` and `RUN.md`; RUN.md's command builds and starts it from a clean checkout with no manual step | I: clean clone of the delivered commit, RUN.md followed literally (seat-prefixed names) || 30e0c3e (verdict-30e0c3e.md): clean clone, `docker build --no-cache` + RUN.md run: /health ok, / text/html; healthy 1.4 s |
| S-02 | `stage-2/` started as a copy of `stage-1/`, and no document in it still describes stage 1 (RUN.md, Dockerfile comments, image name, README text, module docstrings) | I: `git log -- stage-2/`; grep for `stage 1`, `stage-1`, `increment 1` and stage-1-only decisions in docs and docstrings || 30e0c3e (verdict-30e0c3e.md): RUN.md, Dockerfile, module docstrings describe stage 2; stage-1 mentions only about the upgrade source |
| S-03 | Every provider request goes through WebRouter, including Kernel/Browserbase session opens; Playwright only drives the CDP URL WebRouter returned | I: grep for direct provider HTTP (`/browsers`, `/v1/sessions`, `nimble_python`, `httpx` to provider URLs); manifest lists `webrouter` with the extras used || 30e0c3e (verdict-30e0c3e.md): no direct provider HTTP in `stage-2/app`; web_router[search,extract,research,browser]; Kernel opens through the router |
| S-04 | `KERNEL_*`/`BROWSERBASE_*` env vars honoured; base URLs passed in `provider_config`; service works with Kernel vars absent (render path) and with Tavily/Browserbase vars absent | W on both paths (`SVC_PATH=render`), Q-20 || 30e0c3e (verdict-30e0c3e.md): W on both paths; Q-21/Q-20 internal network without TAVILY_*/BROWSERBASE_*: ready, 75 units |
| S-05 | `stage-1/` unchanged (frozen); commits only by the implementer seat in `stage-2/` | I: `git diff 9ac966a -- stage-1/` empty; `git log --format='%an %ae' -- stage-2/` || 30e0c3e (verdict-30e0c3e.md): `git diff 9ac966a -- stage-1/` empty; stage-2 commits all `implementer`; ownership clean since 9ac966a |
| S-06 | Image runs within 2 vCPU / 3 GiB, healthy within 60 s, no runtime outbound network except providers (Chromium is not needed in the image; Playwright reaches the mock's CDP) | Q-21: `--cpus 2 --memory 3g`, internal network with only the mock reachable, build ready || 30e0c3e (verdict-30e0c3e.md): Q-21: --cpus 2 --memory 3g, internal network, healthy 0.26 s, 61 MiB, outbound blocked |

## Page kind and publication time

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-10 | `Kind:` header with one of `own`, `filing`, `news`, `aggregator` gives the page's kind | W (sample pages all carry Kind), Q-01 probe corpus || 30e0c3e (verdict-30e0c3e.md): W 72/72 on the Kernel path; Q-01..05 corpus probe 3/3 |
| S-11 | No `Kind` line, or an unlisted value (incl. case variants, D-34): `own` when the URL host normalised like a domain equals the company domain (`www.`, trailing dot, case), `aggregator` otherwise (subdomain → aggregator, D-36) | Q-01: probe corpus pages with no Kind, `Kind: News`, `Kind: blog`, `www.`/upper-case host, a subdomain host || 30e0c3e (verdict-30e0c3e.md): Q-01..05 corpus probe 3/3 (no Kind, News, blog, www./upper-case host, subdomain) |
| S-12 | `Published:` RFC 3339 timestamp is the publication time; missing or invalid (space for `T`, no offset, no seconds, Feb 30, 24:00, leap second) → none (D-35). Duplicate header: first wins (D-34) | Q-01 probe corpus; oracle self-tests || 30e0c3e (verdict-30e0c3e.md): Q-01..05 corpus probe 3/3; oracle self-tests |
| S-13 | `published_at` output: RFC 3339 keeping the page's offset, `Z` as `+00:00`, fraction only if non-zero (D-35); null when none | W shape check; Q-01 (`+05:30` and `.250Z` pages) || 30e0c3e (verdict-30e0c3e.md): W shape; Q-01..05 corpus probe 3/3 |

## Page text and web access

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-14 | Evidence is read from browser text (what a browser shows once loaded, nothing clicked); every excerpt is a prose sentence of the browser text served for its URL by its `provider` (log `load` or render `extract`) | W: `browser_index` check on every candidate and citation || 30e0c3e (verdict-30e0c3e.md): W `browser_index` check on every candidate/citation: no issue (render 66/72, Kernel 72/72) |
| S-15 | Browser-only pages: text that only a browser shows yields candidates; text that only the static extract serves does not | W (sample has 5 browser-only pages), Q-02 probe corpus page whose static and browser texts state different values || 30e0c3e (verdict-30e0c3e.md): W (5 browser-only pages) Kernel 72/72; Q-01..05 corpus probe |
| S-16 | No plain (non-render) extracts, no Tavily, no Browserbase (D-40, D-12) | W `build_checks` || 30e0c3e (verdict-30e0c3e.md): W `build_checks`: no plain extract, Tavily or Browserbase on any path |
| S-17 | Kernel session pool: never more than 4 open per provider (2 by D-41), sessions reused, a vanished session replaced, open answered 429 at the cap goes to the render fallback; no build hangs | Q-10: 4 sessions held open by the reviewer through WebRouter-less direct mock calls, then a build; Q-11 mock reset mid-life of the pool then another build || 30e0c3e (verdict-30e0c3e.md): Q-10 2/3 (cap held, 429 open goes to render in 0.21 s; field lost = accepted render loss, verdict note 1); Q-11/Q-11b 3/3 |
| S-18 | Never load the same URL twice in a build (D-42) | W `build_checks` || 30e0c3e (verdict-30e0c3e.md): W `build_checks`: no URL loaded twice on any path |
| S-19 | D-58 as amended by D-59: a failed Kernel open/load costs 0 and hands over to render without losing time; no retry loop on a dead Kernel (remembered per process, re-probed at most once a minute); **Kernel path** runs the full 414083c enumeration, no stop at the first empty search (domain, name, 6 domain+field, 6 name+field when the name search finds pages the domain searches did not) (D-59 (1)); **render path** makes at most 4 searches beyond the domain search, in a fixed field order written in the code, not chosen from sample data; stop-at-first-empty on the render path is kept or dropped by the delivery's measurement (more correct fields wins, tie → fewer units) (D-59 (2)); plan A on both paths (D-59 (3)) | W `build_checks` (search count per build; render: ≤ 1 + 4 searches; kernel: ≥ 7 successful searches naming the domain); W kernel-path correct fields against the full-enumeration oracle (`evidence2.expected`, every searchable + cited page) — fields lost to an early stop are failures; I: render-path search order is a constant in the code with no sample domain/name/value in it; I: the delivery carries both render-path runs (with/without stop rule) with search count per build, the Kernel-path figures and the harness-like mock Kernel evidence, and the chosen render variant matches the winner by the D-59 (2) rule; Q-15 dead Kernel → render || 30e0c3e (verdict-30e0c3e.md): W Kernel: 8/14 searches per build, no early stop, 608 u 72/72 vs full oracle; render: ≤ 1+4 searches, fixed `FIELDS`-order queries in code, stop rule 870 u 66/72 beats no-stop 891 u 64/72 (reviewer-measured); plan A both paths; Q-15 6/7 (1 Kernel open over 4 builds, 0.2-0.4 s; fields = accepted render losses); harness-like Kernel 500 at cost 0 then render, 874 u 66/72 |

## Rate limits

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-20 | Any call may be 429 (cost 0). Same call retried ≥ 1 s after its 429; at most 3 retries; never a 5xx to the client; build ends `ready` | Q-12: `rate_limit` fault on every method of nimble and kernel; weather on; build states, spend = log, no 5xx || 30e0c3e (verdict-30e0c3e.md): Q-12 5/5, Q-12b 4/4, Q-12c 4/4; 0 5xx in all probe traffic |
| S-21 | Time spent waiting after a 429 does not count toward the 10 s bound; a build under a 429 storm still gathers everything (correct fields as without the storm) and ends within 10 s + waits | Q-12: wall time minus (number of 429s × 1 s) ≤ 10 s; fields equal the fault-free oracle || 30e0c3e (verdict-30e0c3e.md): Q-12 (wall minus 429 waits ≤ 10 s, fields = fault-free oracle) |
| S-22 | Under a 2 s delay fault on extract/search/session the build still ends within 10 s (D-20 kept) | Q-13 || 30e0c3e (verdict-30e0c3e.md): Q-13 4/4 |

## Candidates

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-30 | Each field has `candidates`; every value a page of the evidence supports is a candidate, once per page; exact keys `value, url, excerpt, provider, kind, published_at, retrieved_at, selected` | W candidate-set equality with the oracle (url, value, kind, published_at) || 30e0c3e (verdict-30e0c3e.md): W candidate-set equality: Kernel 72/72; render 66/72 (6 accepted cap/budget losses, D-59 (2)) |
| S-31 | The evidence holds every page a research claim cites (searchable or not), read like any page, whether or not the claim's citation supports it; an unsupporting claim is not a candidate | W (sample: 9 non-searchable cited pages); Q-03 probe corpus: a cited non-searchable page stating a second value; a claim whose excerpt does not support it || 30e0c3e (verdict-30e0c3e.md): W (9 non-searchable cited pages) Kernel 72/72; Q-01..05 corpus probe |
| S-32 | The evidence holds every page any search naming the company could return, including pages beyond the first 10 results of the domain query and third-party pages that name the company | W; Q-04 probe corpus company with > 10 pages naming it || 30e0c3e (verdict-30e0c3e.md): W Kernel 72/72 full enumeration; Q-01..05 corpus probe (> 10 pages); render path bounded by the D-58/D-59 cap |
| S-33 | `retrieved_at` = the build's `researched_at` | W shape check || 30e0c3e (verdict-30e0c3e.md): W shape check |
| S-34 | `selected` true on exactly the first candidate; `candidates` in rule order; `[]` and `unknown` when none | W || 30e0c3e (verdict-30e0c3e.md): W; Q-36/Q-38 ui |
| S-35 | `candidates` are those of the last build that completed `ready`; a failed build keeps the previous candidates (D-46) | Q-14: ready build, then all-provider error fault refresh → failed, candidates unchanged || 30e0c3e (verdict-30e0c3e.md): Q-14 2/2 |
| S-36 | Values equal as JSON values after trimming strings are the same value | oracle; Q-02 (value with surrounding whitespace in a sentence is not producible by Appendix A, so I) || 30e0c3e (verdict-30e0c3e.md): oracle; I |

## Selection rule and status

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-40 | Authority: `own` = `filing` > `news` > `aggregator` (imported null kind = aggregator); lower authority selected only without higher | W; Q-05 probe corpus: newer aggregator vs older own || 30e0c3e (verdict-30e0c3e.md): W; Q-01..05 corpus probe |
| S-41 | Recency within authority: later `published_at` higher, comparing instants across offsets; no time ranks below every candidate with one | Q-05: same instant in two offsets; own with and without time || 30e0c3e (verdict-30e0c3e.md): Q-01..05 corpus probe |
| S-42 | URL tie-break by code point (upper case before lower case), then provider order, then value (integers numerically) | Q-05: two equal-time own pages whose URLs differ only in case; oracle self-tests || 30e0c3e (verdict-30e0c3e.md): Q-01..05 corpus probe; oracle self-tests |
| S-43 | `value` = selected candidate's value; `citations` = every candidate with that value, in rank order (no cap, D-38) | W || 30e0c3e (verdict-30e0c3e.md): W |
| S-44 | Same candidates always give the same value (deterministic across refreshes and providers) | Q-06: three refreshes in one epoch, identical fields; Kernel path vs render path give the same value || 30e0c3e (verdict-30e0c3e.md): Q-06 2/2 |
| S-45 | `status`: `known` (all candidates one value), `contested` (two or more values; value and citations still set), `unknown` (none; value null) | W || 30e0c3e (verdict-30e0c3e.md): W |
| S-46 | Transitions across epochs: known → contested → known follow the newest ready build | Q-07: build in epoch 0, `POST /_mock/epoch 1`, refresh, compare each with the oracle of that epoch || 30e0c3e (verdict-30e0c3e.md): Q-07 12/12 (epochs 1 and 2) |
| S-47 | `GET /dossiers` unchanged; `legal_name` is the selected value (also for a contested legal name) | Q-08 || 30e0c3e (verdict-30e0c3e.md): Q-08 1/1 |

## Screens and routing

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-50 | Routes reachable by URL: `/`, `/dossiers/{domain}`, `/dossiers/{domain}/evidence`, `/contested`, `/signup`, `/login`; other screens reachable through the UI | Q-30 (Playwright) || 30e0c3e (verdict-30e0c3e.md): ui Q-32..Q-39 reach every route by URL |
| S-51 | `/dossiers/{domain}` returns the UI for `Accept: text/html`, JSON otherwise (no Accept, `*/*`, `application/json`); API errors unchanged | Q-31 (httpx) || 30e0c3e (verdict-30e0c3e.md): Q-31 15/15 |
| S-52 | Browser routes normalise the domain (`WWW.Acme.TEST.`) and show the normalised domain; invalid domain → not-found / empty state | Q-32 || 30e0c3e (verdict-30e0c3e.md): ui Q-32 3/3 |
| S-53 | Signup/login testids; `auth-error` present only when there is an error; `current-user` with display name on every screen when signed in; `logout-button` | Q-33 || 30e0c3e (verdict-30e0c3e.md): ui Q-33 40/40 |
| S-54 | List `/`: `research-domain`, `research-submit` (POST /dossiers), `research-error` on refusal incl. invalid domain, `dossier-search` filters like `q`, `dossier-list` ordered by domain, `dossier-item-{domain}` with `data-state`, domain and legal name text, link to the dossier; `empty-dossiers` | Q-34 || 30e0c3e (verdict-30e0c3e.md): ui Q-34 13/13 |
| S-55 | Research success (202/200) opens `/dossiers/{normalised}`; an existing dossier (also one created by another client after the list was read) opens it and starts no build | Q-35 (mock log: no new build) || 30e0c3e (verdict-30e0c3e.md): ui Q-35 2/2 |
| S-56 | Dossier screen: `dossier-domain` exact text, `dossier-state` exact text, `dossier-spent` with `data-units`, `dossier-researched-at` (absent when null), six `field-{field}` in §4 order with `data-status`, `field-value-{field}` with `data-value` (present only when non-null), `field-contested-{field}` only when contested, `field-citations-{field}`, `citation-{field}-{n}` with excerpt text, link `href` = url, `data-provider`; `dossier-evidence-link`; `dossier-refresh`; `refresh-error`; `refresh-uncertain`; `dossier-reload`; `dossier-not-found` | Q-36: every testid against the API JSON of the same dossier || 30e0c3e (verdict-30e0c3e.md): ui Q-36 294/294 |
| S-57 | While `building`, re-reads at least every 2 s and shows the new fields without manual reload | Q-37: request timestamps of GETs while building (delay fault keeps it building ≥ 6 s) || 30e0c3e (verdict-30e0c3e.md): ui Q-37 5/5 |
| S-58 | Evidence screen: six `evidence-{field}`, `candidate-{field}-{n}` in API order with formatted value + excerpt text and `data-value`, `data-provider`, `data-kind`, `data-url`, `data-published-at` (empty when null), `data-selected`; `evidence-empty-{field}` | Q-38 || 30e0c3e (verdict-30e0c3e.md): ui Q-38 105/105 |
| S-59 | Contested screen: `contested-list` ordered by domain then field order; `contested-item-{domain}-{field}` with `data-value` (selected), text with domain, field and every distinct candidate value, link to evidence; `empty-contested` | Q-39 || 30e0c3e (verdict-30e0c3e.md): ui Q-39 33/33 |

## Refresh, competing clients, lost responses

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-60 | After any successful action the page shows the new state without manual reload; navigation waits for the write to succeed | Q-40: route interception delays POST response 3 s; URL must not change before it arrives || 30e0c3e (verdict-30e0c3e.md): ui Q-40 1/1 |
| S-61 | `dossier-reload` re-reads without starting a build; latest read wins with out-of-order responses (also polling reads) | Q-41: intercept GETs, hold the first, release the second then the first; screen shows the second's data || 30e0c3e (verdict-30e0c3e.md): ui Q-41 2/2 |
| S-62 | A refresh while another client's build runs is 202 and the screen follows that build to its end | Q-42 || 30e0c3e (verdict-30e0c3e.md): ui Q-42 2/2 |
| S-63 | Lost research/refresh response (network abort, also after commit) shows `*-uncertain` with text, not `*-error`; retry reuses the same key and body; success clears both, shows the dossier, at most one build | Q-43: Playwright aborts the response after the server committed; retry; mock log build count; captured Idempotency-Key equality || 30e0c3e (verdict-30e0c3e.md): ui Q-43 11/11 |
| S-64 | Refusals show `*-error` (e.g. invalid domain 422, refresh 404) | Q-34, Q-36 || 30e0c3e (verdict-30e0c3e.md): ui Q-34, Q-36 |

## Product and visual quality

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-70 | No horizontal page scrolling at 375 px and at 1280 px on every route and state | Q-44: `scrollWidth <= clientWidth` on every screen and state || 30e0c3e (verdict-30e0c3e.md): ui Q-44 12/12 (375 and 1280 px) |
| S-71 | Inputs have visible labels; keyboard focus apparent; sufficient contrast (WCAG AA 4.5:1 text) | Q-45: label association, Tab order with focus-ring style change, computed-colour contrast of text elements || 30e0c3e (verdict-30e0c3e.md): ui Q-45 32/32 |
| S-72 | Value and status are the clearest information; citations beside them as quoted excerpts linking to their URL; known/unknown/contested/building/failed/loading/success/refused/uncertain visually distinct | V at 375 px and 1280 px in every named state || 30e0c3e (verdict-30e0c3e.md): V: 375/1280 px every named state; value and status lead, quoted linked excerpts, states distinct by colour + icon + word |
| S-73 | People-first formatting: names, years, headcount ranges, money, timestamps; technical identifiers only where useful; status, provider, kind and publication time understandable without raw API data | V || 30e0c3e (verdict-30e0c3e.md): V: names, years, `501-1,000 employees`, `$19,500,000`, `1 Mar 2026, 09:00 UTC`, kind and provider in words |
| S-74 | Considered empty, loading and error states; consistent navigation across routes; primary actions (research, refresh) easy to identify | V || 30e0c3e (verdict-30e0c3e.md): V: empty list/contested, loading, building banner, refused, uncertain, not found; consistent header nav; primary buttons clear |
| S-75 | No CDN or runtime fetch of assets (D-49) | I; Q-21 internal network || 30e0c3e (verdict-30e0c3e.md): I: no CDN reference; Q-21 internal network |

## Upgrade (export/import)

| # | Requirement | How | Evidence |
|---|---|---|---|
| S-80 | A stage-2 service accepts an export of our stage-1 service (frozen `stage-1/` at 9ac966a) | Q-50: stage-1 image builds dossiers, export, import into stage-2 → 204 || 30e0c3e (verdict-30e0c3e.md): Q-50 23/23 (frozen stage-1 export imported, 204) |
| S-81 | A browser signed in before the export/import stays signed in afterwards (token issued by stage 1 and by stage 2 before the import, D-48) | Q-50 + Q-51 (Playwright session continues; API 200 with both tokens) || 30e0c3e (verdict-30e0c3e.md): Q-51 3/3; ui Q-52 6/6 |
| S-82 | Imported dossiers appear in the list and on their screens; each imported field gains one candidate per page whose served text supported a value in the last ready stage-1 build, excerpt from that text, provider that served it, kind/published as recorded or null, `retrieved_at` = `researched_at`; value/status/citations follow the rule | Q-50, judged by D-57 (brief §6 at a6ee925): one candidate per distinct exported citation URL (first excerpt), value = field value, provider = citation's, kind/published_at null, retrieved_at = researched_at; every imported v1 field known or unknown, never contested; no provider call on import. Excerpts also checked against the stage-1 build's mock log || 30e0c3e (verdict-30e0c3e.md): Q-50 23/23, judged by D-57 |
| S-83 | A research/refresh whose response was lost before export stays retryable after import with the same key and body; the UI recovers the original response and shows the imported dossier | Q-52: (a) API: POST with key K on the stage-1 service, response discarded, export, import into stage-2, same K and body → 200 with the original body, no build; (b) Playwright on stage 2: lose the response, export, reset, import, retry from the same page → original response, dossier shown || 30e0c3e (verdict-30e0c3e.md): Q-52 3/3 (API); ui Q-52 6/6 (browser) |
| S-84 | The next completed build replaces imported candidates | Q-50: refresh after import, candidates are the new build's || 30e0c3e (verdict-30e0c3e.md): Q-50 refresh after import ready; candidates the new build's (lost field = accepted render loss) |
| S-85 | Export format v2 round-trips candidates and loses nothing (D-57); v1 and v2 imports validated atomically; invalid → 422 and unchanged | Q-53 || 30e0c3e (verdict-30e0c3e.md): Q-53 4/4: export `format_version` 1 per stage-1.md section 10 (overrides D-47's 2, verdict note 2), state schema 2 with candidates, round trip keeps candidates, version 3 → 422 |

## Inherited stage-1 rows changed by stage 2

| # | Was | Now | How | Evidence |
|---|---|---|---|---|
| R-19' | R-19 two statuses | three statuses; `{value,status,citations,candidates}` | W, S-45 || 30e0c3e (verdict-30e0c3e.md): W; S-45 |
| R-20' | R-20 excerpt from any served text (D-16 snippet, D-29, D-31) | excerpt only from browser text; snippet/plain-extract sources withdrawn (D-37) | W, S-14 || 30e0c3e (verdict-30e0c3e.md): W `browser_index` |
| R-21' | R-21 | unchanged rule, now applied to every candidate and citation | W || 30e0c3e (verdict-30e0c3e.md): W |
| R-22' | R-22 known iff evidence supports | evidence now includes research-cited pages; status per S-45 | W || 30e0c3e (verdict-30e0c3e.md): W |
| R-23' | R-23 one value, D-17 most pages wins | rule of S-40..S-43; D-17 withdrawn | W || 30e0c3e (verdict-30e0c3e.md): W; Q-01..05 |
| R-25' | R-25 research fallback only | one research run in every build (D-43) | W `build_checks` || 30e0c3e (verdict-30e0c3e.md): W `build_checks`: one research per build |
| R-47' | R-47 10 s bound | 10 s excluding 429 waits | S-21, S-22 || 30e0c3e (verdict-30e0c3e.md): Q-12, Q-13 |
| R-53' | R-53 80 units | still 80, with stage-2 costs (render 3/URL, kernel load 1) | W, every probe build || 30e0c3e (verdict-30e0c3e.md): W max build 79 render, 59 Kernel |
| R-54' | R-54 §9 table | `spent_units` from the stage-2 cost table, equals the log | W || 30e0c3e (verdict-30e0c3e.md): W: sum spent_units = log on every run |
| R-55' | R-55 never render | render allowed (3/URL); plain extracts not made (D-40) | W || 30e0c3e (verdict-30e0c3e.md): W: render 3/URL, no plain extract |
| R-56' | R-56 3.931 baseline | stage-2 baseline is the first accepted stage-2 measurement (brief §4); primary figure on the render path (`SVC_PATH=render`, KERNEL_* unset), secondary on the Kernel path (D-58 (4)); the Kernel-path cost of the full enumeration (+85 units over the 12 builds in the implementer's figures) is explained by D-59 (1) and is not a regression | W || 30e0c3e (verdict-30e0c3e.md): stage-2 baseline: render 870 u, 66/72, 13.182 (primary); Kernel 608 u, 72/72, 8.444 (secondary) |
| R-57'..R-62' | export v1 | export v2 with candidates; v1 import accepted | S-80..S-85, S1 P-16 || 30e0c3e (verdict-30e0c3e.md): S-80..S-85; S1 P-16 pass |
| R-64' | H stage 1 | H stage 2: `highest contiguous stage: 2`, `claimed stage: 2` | H || 30e0c3e (verdict-30e0c3e.md): H s2-1: stage 1 122/122, stage 2 12/12, highest contiguous 2, claimed 2 |
| R-67' | docs describe stage 1 | docs in `stage-2/` describe stage 2 | S-02 || 30e0c3e (verdict-30e0c3e.md): S-02 |
| R-68' | unit tests WO-4 | unit tests for the candidate engine (WO-2), not from corpus text | I || 30e0c3e (verdict-30e0c3e.md): I: 258 unit tests pass; no sample domain/name in tests |
