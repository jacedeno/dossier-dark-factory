# Stage 1 brief: company profiles (Dossier)

Coordinator: `coordinator`. Implementer: `implementer`. Reviewer: `reviewer`.

- Repository (shared, absolute): `/home/geekendzone/band-work/dossier-dark-factory`
- Increment folder: `stage-1/` (top level). Implementer owns it; `review/stage-1/` is the reviewer's.
- Specification (read-only, the only requirements source):
  `/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/spec/stage-1.md`.
  Nobody opens the specification of any later stage.
- Provider test double: `/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/README.md`
  (mock web, sample corpus `corpus/sample/`, admin API, call log `GET /_mock/log` with per-call cost).
- Check command (one run on the machine at a time, each takes minutes, `{out}` a new directory
  outside the repository every time, e.g. `/home/geekendzone/band-work/checks/dossier-dark-factory-<seat>-<n>`):

  ```sh
  cd /home/geekendzone/repos/sf-buildathon-2026 && .venv/bin/python -m harness run --track dossier \
    --repo /home/geekendzone/band-work/dossier-dark-factory --stage 1 --mode isolated --out {out}
  ```

  Pass: log ends with `highest contiguous stage: 1` and `claimed stage: 1`. Without `--mode isolated`
  it is a faster, less strict self-check.

## 1. Requirements in our words

The full specification text is handed to both seats verbatim; this is the summary we plan against.

1. **Service.** A containerised HTTP service in `stage-1/` with a `Dockerfile` and a `RUN.md` whose one
   command builds and starts it from a clean checkout, no manual step. Runs alone with
   `-e PORT=<port>` and a port mapping; listens on `0.0.0.0:$PORT` (default 8080). 2 vCPU, 3 GiB,
   healthy within 60 s, up to 50 requests in flight, 5 s per request (10 s for reset/export/import).
   At run time only the provider endpoints are reachable: every asset is in the image.
2. **Providers only through WebRouter** (`webrouter[search,extract,research]>=0.12.0` from PyPI,
   module `web_router`), listed in the folder's dependency manifest. Nimble is the default and must
   suffice alone; Tavily is optional. Env: `PORT`, `NIMBLE_API_KEY`, `NIMBLE_BASE_URL`,
   `TAVILY_API_KEY`, `TAVILY_BASE_URL`.
3. **Control endpoints** (no auth): `GET /health` (no provider call), `POST /_test/reset` (fixture
   replaces all state, sets the clock; duplicate emails 422 and nothing changes; a build running
   across a reset must not touch post-reset state), `POST /_test/clock` (monotonic, 422 on earlier
   `now`), `GET /_test/export`, `POST /_test/import` (atomic full replacement; preserves users,
   hashes, tokens, dossiers with ids/states/fields/citations/`researched_at`/`spent_units`, completed
   idempotent records; does not change the clock; a dossier mid-build is exported as it was before
   that build, and imports as its last completed build or `failed` with all fields unknown).
4. **Clock.** Moves only via reset and `/_test/clock`; system time before the first reset; stands
   still between calls; every recorded or returned timestamp comes from it.
5. **Auth.** Signup (201) / login (200) with bearer tokens that never expire; passwords hashed with a
   real password-hashing function; validation per §6; every other non-control endpoint 401 without a
   valid token, checked before the idempotency key.
6. **Domains.** Normalise (trim, lowercase, strip one trailing `.`, strip one leading `www.`), then
   validate as a host name; otherwise 422. Responses carry the normalised domain.
7. **Dossiers.** `POST /dossiers` (202 new + build, 200 existing, one dossier and one build under
   concurrency), `GET /dossiers/{domain}`, `POST /dossiers/{domain}/refresh` (202, no second build
   while one runs), `GET /dossiers` (q / limit / offset, ordered by domain, `has_more`). Six fields,
   each `{value, status, citations[]}`; states `building | ready | failed`; `researched_at`,
   `spent_units`.
8. **Idempotency** on the two write paths, per user, per §7, including concurrent identical requests
   and resolution of a claimed key before field validation.
9. **Errors** use the §5 envelope and codes; never a 5xx, also under load and provider errors.
10. **Research quality.** Every asserted value cites at least one excerpt that a provider served to
    this service and that supports it by Appendix A; a field is `known` exactly when the evidence
    supports a value. Exactly one successful search per build whose query is exactly the normalised
    domain. A research request names the company by its domain in its query and the fields by their
    §4 names as output-schema property names.
11. **Cost.** Never more than 80 units per build, by the §9 table (timeouts cost, refusals do not).
    Cost per correct field is judged against a benchmark: every unit saved without losing a correct
    field counts.
12. **Timing.** With providers answering within 1 s a build ends within 10 s. Against live providers
    the build waits at least 30 s on a call, does not stop gathering for time in its first 120 s, and
    ends within 300 s.

## 2. Work orders (implementer)

Commit per work order, in `stage-1/` only, with the implementer identity. Suggested order: WO-1,
WO-4 (pure, testable without the mock), WO-2, WO-3, WO-5, WO-6, WO-7.

- **WO-1 Skeleton.** `Dockerfile`, `RUN.md` (one command: build + run; document the mock run with the
  provider env vars from the mock README), dependency manifest listing `webrouter>=0.12.0`, server on
  `0.0.0.0:$PORT`, `GET /health`, JSON conventions (§3.5), §5 error envelope, catch-all so that no
  request ever yields a 5xx or a non-JSON error (including 404/405 for unknown routes and methods).
- **WO-2 Clock, reset, auth.** §3.3, §3.4, §6. Fixture validation, seeded users log in immediately with
  the fixture id as `user_id`.
- **WO-3 Dossier API and idempotency.** §4 domains, §7, §8 endpoints and states, §11 concurrency,
  reset-generation guard so a build started before a reset never writes after it.
- **WO-4 Support engine (Appendix A).** A pure module with unit tests: header/prose split (§4 Pages),
  sentence split (A.1), name/domain matching, statement and negating phrases (A.3), value formats
  (A.4), normalisation (A.5), headcount bucketing (§4). Unit tests use the spec's own examples and
  your own constructed sentences, never sentences copied from the sample corpus.
- **WO-5 Research pipeline.** WebRouter calls, gathering strategy (D-12 … D-17), cost accounting,
  80-unit cap, retries, `failed` semantics, timing (§8 Builds), value choice and citations.
- **WO-6 Export / import.** §10.
- **WO-7 Delivery.** Unit tests green; clean checkout build exactly as `RUN.md` says; run the check
  command once (announce machine busy / free in the room); measure the cost workload (§4 below) once
  yourself; deliver to the reviewer with the full commit hash, work orders covered, check result,
  units and correct fields measured, and known gaps.

## 3. Decisions

- **D-1 Language and stack.** Python 3.12 in-process with `web_router` (no helper process needed).
  Framework is the implementer's choice; it must serve 50 concurrent requests within 5 s each on
  2 vCPU. Builds run as background tasks in the same process. Reason: WebRouter is Python; one
  process keeps state simple.
- **D-2 Storage.** In-memory state guarded so every request is linearisable (§11). Reason: disk is
  ephemeral and state need not survive a restart.
- **D-3 Password hashing.** `hashlib.scrypt` (or bcrypt/argon2) with parameters chosen so that a reset
  seeding 100 users finishes well inside 10 s and 50 concurrent logins each answer inside 5 s on
  2 vCPU; hashing must not block the event loop for other requests. Reason: §6 needs a real KDF; the
  timeouts make an expensive cost factor a failure.
- **D-4 Emails.** Valid when the string has exactly one `@` with a non-empty local part and a non-empty
  domain part and no whitespace. Uniqueness and login compare emails case-insensitively after trimming.
  Applies to the fixture duplicate check too. `display_name` empty means empty after trimming
  whitespace; length is counted in characters. Password length is counted in characters.
- **D-5 Request validation order** (both write paths): auth (401) → `Idempotency-Key` absent or
  empty (400) → key longer than 255 (422) → body parses as a JSON object, else 400 (refresh ignores its
  body entirely) → claimed-key resolution (replay 200 / 409) → field validation (422 / 400 wrong type)
  → existence (404 for refresh). A request answered 4xx never claims its key.
- **D-6 Replay identity.** An idempotency record is identified by (user, method, raw request path,
  key); the comparison is on the JSON value of the known body fields only (`domain` for
  `POST /dossiers`, as sent, not normalised; nothing for refresh). Same key on a different path is an
  independent first use. Replay returns 200 with the original body, also when the original was 202.
  Concurrent identical first uses: one runs, the others wait for it and return 200 with its body.
- **D-7 Wrong types.** `domain`, `email`, `password`, `display_name`, `now` of a non-string JSON type,
  `users` not a list, a user not an object: 400 `malformed_request`. Missing required: 422. A JSON body
  that is not an object: 400.
- **D-8 Timestamps.** Output RFC 3339 with an explicit numeric offset (`+00:00`, never `Z`), in the
  offset of the `now` that last set the clock (UTC before any reset); seconds always present,
  fractional seconds only when non-zero. Accept `now` with `Z` or a numeric offset; a `now` without an
  offset is 422.
- **D-9 Clock equal time.** `POST /_test/clock` with `now` equal to the current clock time is accepted
  (204); only strictly earlier is 422.
- **D-10 Refresh of a dossier in `building`** returns 202 `{dossier_id, domain, state: "building"}`
  and starts nothing. `POST /dossiers` for an existing dossier returns 200 with its current state,
  whatever it is.
- **D-11 Query parameters.** `limit`/`offset` must match `^[0-9]+$` and fall in range, else 422; an
  empty `limit=` is 422. `q` is matched case-insensitively as a substring of the normalised domain or of
  the current `legal_name` value.
- **D-12 Providers used.** Nimble only. Tavily is not called in stage 1 (it costs 8–16× more per
  search, Nimble must suffice alone, and live judging has only a Nimble key). Its env vars are read
  and tolerated but unused. Revisit only with a measured reason.
- **D-13 The domain search.** Each build makes exactly one successful search whose query is the
  normalised domain, through Nimble, at the cheapest depth that serves the build (`lite`, 1 unit,
  `max_results` 10). Faulted attempts may be retried (they do not count). Every other search in the
  build uses a different query string.
- **D-14 Gathering.** Obtain full page texts by Nimble extract (1 unit per URL, never `render`) of
  search results worth reading, then add targeted cheap searches (different queries, e.g. the
  company name with a field's statement phrase) for fields still unknown, and extract new result
  URLs. Do not re-extract a URL already gathered in the same build. The strategy must be generic:
  nothing may depend on the sample corpus's domains, URLs, page counts or wording.
- **D-15 Research run.** A Nimble research run (25 units) is a fallback, used only when fields remain
  unknown after cheap gathering and the budget allows it. Its request names the company by its domain
  in the query and lists all six field names as the output-schema properties (same cost, more claims).
  A claim is asserted only when its citation excerpt, judged alone by Appendix A, supports exactly the
  claimed value; otherwise it is ignored. The implementer measures on the cost workload whether the
  fallback pays for itself and records the result in the delivery.
- **D-16 Citations.** Excerpts are whole sentences (A.1) of a page's prose, taken from the full served
  text of that page (extract or research citation), copied character for character except that a
  whitespace run may be written as one space, 1–500 characters. Truncated search snippets are used
  only to decide what to extract, never as citations. `provider` is the provider that served that
  text (`nimble`). Cite every distinct supporting excerpt gathered, at most 5 per field.
- **D-17 Several supported values.** Pick the value supported by the most distinct pages; break a tie
  by the earliest-gathered supporting excerpt. Cite only excerpts that support the chosen value.
- **D-18 Budget.** Before every call, reserve its full table cost; never start a call that would take
  the build above 80. Timed-out and connection-failed calls cost their units; refusals (error status)
  cost 0. `spent_units` sums every call of every build of the dossier, computed by the service from
  the §9 table (not read from the mock).
- **D-19 Retries and failure.** Retry a 429/5xx answer after at least 1.1 s, at most 3 retries per
  call, within the build's time allowance (10 s total when calls answer within 1 s). A build is
  `failed` only when none of its provider calls succeeded; a failed build keeps the previous fields
  and `researched_at` but still adds its spend.
- **D-20 Timeouts.** Per-call client timeout 45 s; the build never gives up on a call before 30 s and
  finishes `ready`/`failed` within 300 s. Against the mock, run independent calls (extracts, targeted
  searches) concurrently so the 10 s bound holds even with a 2 s delay fault.
- **D-21 Reset/import during a build.** Every build carries the state generation it started in; reset
  and import bump the generation, and a build whose generation is stale writes nothing.
- **D-22 Export of a building dossier** writes it with its last completed `ready` fields; its state in
  the export is that of the last completed build, or `failed` with all fields unknown when none
  completed. Its `spent_units` in the export is what had been spent when the export was taken.
- **D-23 Image and container names.** Every image, container and network a seat creates is named
  `dossier-dark-factory-<seat>-…` and removed when its check ends. `RUN.md` may use any image name, but
  seats running it locally substitute their prefixed name. Dev mocks may run beside a check but use
  seat-prefixed names and distinct host ports (implementer 18000–18999, reviewer 28000–28999).
- **D-24 Answer key and check sources.** Nobody reads `corpus/*/key.json` or the harness check sources.
  The reviewer's ground truth comes from its own independent Appendix A oracle (D-25).
- **D-25 Cost workload and oracle.** See §4.

## 4. Fixed cost workload (measured by the reviewer at every accepted delivery)

- Mock: built from `challenges/dossier/web`, sample corpus, `MOCK_ADMIN_TOKEN` set, `POST /_mock/reset
  {"epoch": 0}`, weather off, no faults.
- Service: fresh container from the delivered commit, reset with a one-user fixture.
- Workload: one `POST /dossiers` for each company domain in `corpus/sample/` (file names minus `.json`,
  excluding `key.json` and `traits.json`), in domain order, one at a time, each waited to a terminal
  state.
- Cost: sum of `cost` over `GET /_mock/log` for the run; also report it per domain and check it equals
  the sum of `spent_units`.
- Correct field: a field whose `known`/`unknown` status and value match the reviewer's oracle, and,
  for a known field, every citation is a verbatim prose sentence served to the service (present in
  the call log's `served` texts for that URL) that supports the value by Appendix A. An `unknown`
  field counts as correct when the oracle also says unknown.
- Oracle: the reviewer's own Appendix A implementation (written from the spec, not from the
  implementer's code) applied to the evidence of each company as §4 defines it, reconstructed from
  the mock: every page any search naming the company could return plus the research claims. The
  reviewer may read the corpus company files' pages and research entries for this purpose only.
- Metric: units per correct field = total units / correct fields; report correct fields out of 6 × the number of companies in the workload (72 for the 12 sample companies) and any
  build above 80 units (a rejection). The first accepted measurement is the baseline; later
  deliveries that raise units per correct field without a reason recorded here are rejected.

## 5. Acceptance evidence

1. Reviewer's verdict `review/stage-1/verdict-<short-hash>.md` = `ACCEPT` for a named full commit.
2. Check command in `--mode isolated` on that commit, run by the reviewer: log ends with
   `highest contiguous stage: 1` and `claimed stage: 1`.
3. Clean-checkout build from `RUN.md` with no manual step.
4. Ledger row per requirement with evidence, including probes the samples do not cover: validation
   and error codes, idempotency (replay, 409, per user, per path, concurrent), concurrency of
   `POST /dossiers`, reset mid-build, clock rules, export/import round trip with tokens and
   replays, provider faults (500, 429, throttle, delay) never giving a 5xx, 80-unit cap, citation
   validity against the call log.
5. Cost workload measurement (§4) recorded in the verdict.
6. No container, network or image with the seat prefix left running after each check.

## 6. Rulings

- **D-26 (R-1, non-whole amounts).** An amount that does not come to a whole number of dollars is not
  a value at all (A.5 says so literally): it is ignored when collecting the values in F's format, and
  does not block support. `Acme Robotics raised $12M at $0.5 per share.` supports `funding_total`
  `12000000`. A sentence whose only amounts are non-whole contains no value and supports nothing.
  Reason: A.5 classifies such an amount as "not a value", and A.2 rule 5 quantifies over values only.
- **D-27 (workload size).** The workload is every company file in `corpus/sample/` (12 companies at this
  writing), so the denominator is 72 fields, not 54. The 54 in §4 was a counting error in the brief.
  Unknown fields the oracle also says are unknown count as correct.
- **D-28 (oracle readings, reviewer).** Confirmed: (a) the evidence for a company is every searchable
  page served in the current epoch, anywhere in the corpus, plus the Nimble research claims of that
  epoch. A claim counts only when its excerpt supports the claimed value by Appendix A. (b) A non-whole
  amount is not a funding value (D-26), but it is still an amount, so the numbers inside it are "part of
  an amount" for `founded_year` and `headcount_range`. (c) When several values are supported, the
  field is correct when it holds any one of them and every citation supports that value; D-17's
  tie-break is the service's choice and not a correctness criterion.
- **D-29 (D-15 measurement, delivery 98a5027).** Keep the research fallback. §4 defines research claims
  as evidence, so a field that only research reaches must be `known`; dropping research would turn
  8 of 72 fields into wrong unknowns (about 64/72 correct). Unit savings must never cost a correct field.
  Allowed refinement of D-16: a lite snippet whose length shows it is the page's whole prose (shorter
  than the documented snippet cap) is complete served text and may be cited; a snippet that may be
  truncated is never cited. When it is unsure (live mode), the service extracts instead.
- **D-30 (10 s bound under refusals).** The 10 s bound of §8 applies whenever each provider call
  answers, with any status, within one second, so it also applies under 429/500 answers, throttle and
  weather. A build must keep a time allowance against non-live providers (finish ≤ about 9 s after
  the request): stop retrying and stop starting calls when the allowance is spent, then complete
  `ready` with what it has, or `failed` if no call succeeded. Run independent calls concurrently to
  cut sequential retry rounds. Live mode keeps the D-20 rules.
- **WO-8 (from D-30).** Make every build end within 10 s of its request when each call answers within
  1 s with any status, including permanent `rate_limit` on all methods, without losing fields when
  there are no faults. Add a probe or unit test for it, measure the cost workload again, and deliver.
- **D-31 (snippet citations, amends D-16; reviewer question on 98a5027).** Against non-live providers,
  whose snippet is documented as the first 300 characters of the page's prose:
  (1) a lite snippet shorter than the cap is the whole prose and its sentences may be cited (as D-29);
  (2) in a snippet at the cap, every sentence that the A.1 splitter closes *before* the cut (all but
  the last) is a complete sentence of the prose and may be cited; the last, possibly cut, sentence is
  never cited. Against live providers (`NIMBLE_BASE_URL` unset or host `sdk.nimbleway.com`) no search
  snippet is ever cited: their snippet is not documented as a prefix of the prose, so the service
  extracts the page and cites from the extracted text. Every snippet citation must still pass §4
  (verbatim from served text for that URL, from prose, 1–500 characters) and Appendix A.
- **WO-9 (from D-31).** Make sure live mode never cites from a search snippet (case 2 included); add a
  unit test for it. Deliver with WO-8.
- **D-32 (verdict c1e7580 on 98a5027, findings to work orders).** F-1 (13.5 s under permanent
  rate_limit) is upheld and is WO-8. F-2 is upheld only for live mode, which is WO-9. In non-live mode
  D-31 (2) governs: a sentence closed before the cut of a capped snippet may be cited. The five
  citations named in F-2 conform if each is verbatim served prose for its URL and passes Appendix A.
  The implementer keeps mock case (2). Reason: D-31 was ruled before the verdict and covers this case.
