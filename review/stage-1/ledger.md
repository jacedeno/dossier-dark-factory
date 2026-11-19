# Stage 1 requirement ledger

Source: `challenges/dossier/spec/stage-1.md` (verbatim in the handoff) and `plan/stage-1/brief.md`
at `cc1070df95296b1fb72af51406ff3a383abc5bda` (decisions D-1..D-25). One row per requirement.

**How** names the check:
- `H`: the provided harness check, `--mode isolated`.
- `P-nn`: a reviewer probe in `review/stage-1/probes/probes.py`.
- `W`: the cost workload, `review/stage-1/probes/workload.py`, scored by the oracle in
  `review/stage-1/oracle/`.
- `I`: inspection of the delivered files.

**Evidence** is filled in per delivery and refers to the verdict file. Current: 9ac966a (verdict-9ac966a.md); the 98a5027 evidence is in git history and verdict-98a5027.md.

## Delivery and deployment (§2)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-01 | `stage-1/` has `Dockerfile` and `RUN.md`. RUN.md's command builds and starts the service from a clean checkout, with no manual step | I, clean clone of the delivered commit, RUN.md followed literally (seat-prefixed names) |  9ac966a: clean clone, `docker build` of stage-1 as RUN.md says; healthy 1.4 s |
| R-02 | The image runs alone with `-e PORT=<port>` and a port mapping. No compose file is needed | P-29: `docker run -e PORT=28000 -p` only, with no provider env, then `/health` |  9ac966a: P-29 pass (only -e PORT + -p; health 0.77 s, reset 204, login 200) |
| R-03 | Every provider request goes through `web_router`. The dependency manifest lists `webrouter>=0.12.0`. The Docker build installs `webrouter[search,extract,research]>=0.12.0` from PyPI | I: grep for direct provider HTTP and SDK imports (`nimble_python`, `tavily`, `httpx` to provider URLs); the manifest; the Dockerfile |  9ac966a: static.sh: no direct provider access; requirements.txt lists webrouter>=0.12.0 and webrouter[search,extract,research]==0.14.0; Dockerfile pip-installs it |
| R-04 | Nimble alone suffices. Tavily is optional and its absence does not block research (D-12: Tavily is never called) | W: no `tavily` entry in the mock log; P-29b: run with no `TAVILY_*` env and the build still ends `ready` |  9ac966a: workload 0 tavily calls; P-30 build without TAVILY env ready |
| R-05 | Env vars `PORT`, `NIMBLE_API_KEY`, `NIMBLE_BASE_URL`, `TAVILY_*` are honoured. `PORT` defaults to 8080 | P-29c: start without `PORT`, port 8080 answers; I |  9ac966a: P-29c default port 8080 healthy |
| R-06 | Runs within 2 vCPU / 3 GiB. Healthy within 60 s of start | P-31: `--cpus 2 --memory 3g`, time to first `/health` 200 |  9ac966a: --cpus 2 --memory 3g, healthy 1.4 s, 59 MiB |
| R-07 | Up to 50 requests in flight, each answered in under 5 s; reset, export and import in under 10 s | P-19: 50 concurrent mixed requests (logins, POST /dossiers, GET, list), max latency; P-03 and P-16 timings |  9ac966a: P-19 50 concurrent, slowest 0.17 s; P-03 100-user reset 1.21 s |
| R-08 | No runtime outbound network except the provider endpoints. All assets are in the image | I: Dockerfile and code fetch nothing at start; P-30: container on an internal network with only the mock reachable still becomes healthy |  9ac966a: P-30 internal network, healthy 0.3 s, build ready |

## Runtime contract (§3)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-09 | Listens on `0.0.0.0:$PORT` | P-29, H |  9ac966a: P-29, H |
| R-10 | `GET /health` answers 200 `{"status":"ok"}` and makes no provider call | P-01, P-22: mock log length is unchanged |  9ac966a: P-01, P-22 pass |
| R-11 | Reset replaces all state with the fixture and answers 204. Afterwards there are no other users, no dossiers, no idempotent records, and old tokens are 401 | P-03 |  9ac966a: P-03 pass |
| R-12 | Reset is repeatable. A duplicate email in the fixture is 422 and changes nothing (D-4: compared case-insensitively). A missing `now` is 422. Wrong types are 400 (D-7) | P-03 |  9ac966a: P-03 pass |
| R-13 | A build running across a reset does not change post-reset state (D-21) | P-15: mock delay fault, POST, reset, wait past build end, then GET is 404 and the list is empty |  9ac966a: P-15 pass |
| R-14 | Clock: reset sets it to the fixture's `now`; system time before the first reset; it stands still between calls | P-04: two GETs without a clock call give the same `researched_at` and timestamps; time before reset ≈ now |  9ac966a: P-04 pass |
| R-15 | `POST /_test/clock`: an earlier `now` is 422 and changes nothing; an equal `now` is 204 (D-9); a later one is 204; a `now` without offset is 422; wrong type is 400; no auth needed | P-04 |  9ac966a: P-04 pass |
| R-16 | Every recorded and returned timestamp comes from the clock. `researched_at` is the build's time (clock at the request that started it). RFC 3339 with an explicit offset (D-8: `+00:00`, never `Z`, in the offset of the `now` that last set the clock) | P-04, P-13, P-20 |  9ac966a: P-04, P-13, P-20 pass |
| R-17 | JSON `application/json; charset=utf-8`. Unknown body fields and query params are ignored. IDs are at most 64 characters | P-27, P-28 |  9ac966a: P-20 pass; ids d_<16 hex> |

## Model (§4)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-18 | Domain normalisation: trim, lowercase, one trailing `.`, one leading `www.`. Host-name validation. URLs and paths are 422. Responses carry the normalised domain. Applies to body and path | P-07, P-12 |  9ac966a: P-07, P-12 pass |
| R-19 | Six fields, each `{value, status, citations}`. `known` iff the value is non-null with at least one citation. `unknown` has `null` and `[]`. Value types: string, or int for `founded_year` and `funding_total`. `headcount_range` is one of the eight labels | W (shape check on every dossier), P-12 |  9ac966a: W shape checks pass on 12 + 2 companies |
| R-20 | A citation is `{url, excerpt, provider}`. The excerpt is copied from text a provider served for that URL (whitespace runs may be one space), is 1–500 chars, comes from the prose and not the header. `provider` is the provider that served it | W: every citation is checked against the mock log `served` texts for that URL and provider, header stripped |  9ac966a: W every citation verbatim in served prose for its URL and provider; extract-fault run 29/29 valid (D-31 mock case 2); P-33 live mode: 0 snippet citations (F-2 fixed) |
| R-21 | Every cited excerpt supports the value by Appendix A, judged alone. No invented, reworded or misattached citations | W: reviewer oracle `supports()` on every citation |  9ac966a: W every citation supports its value (oracle) |
| R-22 | A field is `known` exactly when the evidence supports a value. Research claims are asserted only when their citation supports them | W: status and value compared with the oracle (`oracle/evidence.py`) for every sample company |  9ac966a: W 72/72 sample, 12/12 probe corpus |
| R-23 | With several supported values, the field holds one of them and cites only excerpts supporting it (D-17) | W: value ∈ oracle value set; every citation supports *that* value |  9ac966a: W multi-valued fields (ferncliff ceo, ostrava legal_name/ceo, ...) cite only the chosen value |
| R-24 | Exactly one search per build, answered without error, whose query is exactly the normalised domain. Every other successful search uses another query | W and P-24: count per build in the mock log, also under throttle and rate-limit faults |  9ac966a: W + P-10/P-11/P-17 build_checks: exactly one successful domain search per build |
| R-25 | A research request names the company by its domain in its query and names the fields by their §4 names as output-schema property names (D-15: all six) | W: log `query` contains the domain; `fields` equals the six names |  9ac966a: W research query contains domain; fields = six names |
| R-26 | The fixture format: seeded users log in immediately; `user_id` is the fixture `id` | P-05 |  9ac966a: P-05 pass |
| R-27 | Fields and support are generic, not shaped around sample domains, URLs or wording | I: grep the code for sample domains, URLs, company names and corpus sentences; P-32: a probe corpus of the reviewer's own companies (built by the reviewer, not from the sample) served by the mock |  9ac966a: static.sh 0 sample hits; P-32 probe corpus 12/12 |

## Errors (§5)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-28 | Every 4xx and 5xx has the `{"error":{"code","message"}}` envelope with the specified code | All probes check the envelope on every 4xx response |  9ac966a: envelope checked on every 4xx in P-01..P-22 |
| R-29 | 400 `malformed_request` for an unparseable body or a wrong JSON type; 422 for a missing field or an invalid value | P-03, P-05, P-07 |  9ac966a: P-03, P-05, P-07 pass |
| R-30 | Query integers are plain digits: `1e9`, `4.0`, `+4`, `-1` and empty are 422. `limit` is 1..200, `offset` ≥ 0 | P-14 |  9ac966a: P-14 pass |
| R-31 | No 5xx ever: under load, on provider errors, on unknown routes and methods | P-02, P-17, P-19, and the 5xx count across all probe traffic |  9ac966a: 0 5xx across all probe traffic |

## Authentication (§6)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-32 | Signup 201 `{user_id, display_name, token}`. Login 200 with the same shape | P-05 |  9ac966a: P-05 pass |
| R-33 | 409 `email_taken`; password under 8 chars is 422; email not `local@domain` is 422; `display_name` empty or over 100 chars is 422; wrong password or unknown email is 401 | P-05 |  9ac966a: P-05 pass |
| R-34 | Bearer auth on every non-control endpoint. A missing, malformed or unknown token is 401, even without an `Idempotency-Key` | P-06 |  9ac966a: P-06 pass |
| R-35 | Tokens never expire. Multiple tokens per account stay valid | P-05 |  9ac966a: P-05 pass |
| R-36 | Passwords are stored with a password-hashing function, never as plaintext | I (code); P-26: the export contains no plaintext password |  9ac966a: scrypt (app/passwords.py); P-16 no plaintext in export |

## Idempotency (§7)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-37 | Key required on `POST /dossiers` and refresh: absent or empty is 400, more than 255 chars is 422, 255 chars is accepted | P-07, P-13 |  9ac966a: P-07, P-09 pass |
| R-38 | Replay (same user, method, path, body as JSON value) is 200 with the identical body, even when the original was 202 and the dossier changed since. It makes no provider call and starts no build | P-09 |  9ac966a: P-09 pass |
| R-39 | Same key with a different body is 409. Key order, whitespace and unknown fields play no part. `Acme.test` vs `acme.test` are different bodies | P-09 |  9ac966a: P-09 pass |
| R-40 | Keys are scoped per user. The same key on a different path is a first use. A refresh body is ignored | P-09 |  9ac966a: P-09 pass |
| R-41 | A key whose original request failed with 4xx is reusable. A claimed key is resolved before field validation (invalid body with a claimed key is 409) | P-09 |  9ac966a: P-09 pass |
| R-42 | Concurrent identical requests with an unused key: exactly one normal response, the others 200 with the same body, one effect | P-10 |  9ac966a: P-10 pass |

## API (§8)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-43 | `POST /dossiers` creates the dossier and starts a build (202 `{dossier_id, domain, state:"building"}`). An existing dossier gives 200 with its current state and no build | P-08 |  9ac966a: P-08 pass |
| R-44 | Concurrent POSTs for one domain, any keys: one dossier, one build | P-11: 20 concurrent, distinct keys; mock log shows one build |  9ac966a: P-11 pass |
| R-45 | At most one build per dossier at a time. A refresh during a build is 202 with the same body and no second build | P-13 |  9ac966a: P-13 pass |
| R-46 | A build ends `ready`, or `failed` when no provider call succeeded. A failed build keeps the previous fields and `researched_at` (D-19) but adds its spend | P-17, P-21 |  9ac966a: P-17, P-21 pass |
| R-47 | When providers answer within 1 s, a build ends within 10 s, including under a 2 s delay fault (D-20) | P-17d: delay 2 s on search and extract; W: per-build wall time |  9ac966a: P-17 pass: rate_limit all methods 7.8 s, error all 6.6 s, throttle 3.6 s, delay 2 s 4.0 s (F-1 fixed) |
| R-48 | Live timing: never gives up on a call before 30 s, does not stop gathering for time in the first 120 s, ends within 300 s | I: client timeouts and time budgets in code (D-20: 45 s per call) |  9ac966a: inspection: CALL_TIMEOUT 45 s, LIVE_ALLOWANCE 285 s, LIVE_MIN_WINDOW 30 s; P-33 live path builds ready |
| R-49 | Reads, lists and every other non-write endpoint make no provider call | P-22: mock log length before and after |  9ac966a: P-22 pass |
| R-50 | GET dossier: `state`, all six fields (all unknown before the first ready), fields of the last ready build while a later one runs, `researched_at` or null, `spent_units` = total cost of all calls by all builds. 404 for an unknown domain | P-12, P-13, W (`spent_units` equals the log sum per domain) |  9ac966a: P-12, P-13 pass; W spent_units = log per domain |
| R-51 | Refresh: 404 for no dossier; 202 building; always makes provider calls; spend accumulates | P-13 |  9ac966a: P-13 pass |
| R-52 | List: `q` is a case-insensitive substring of the domain or `legal_name`; an empty `q` lists all; ordered by domain; `limit` defaults to 50, `offset` to 0; `has_more` is correct; `legal_name` is the value or null | P-14 |  9ac966a: P-14 pass |

## Providers and cost (§9)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-53 | No build spends more than 80 units. Timed-out calls count; refusals do not | W, P-18: per-build cost from the mock log for every build in every scenario |  9ac966a: W max build 32; all probe builds <= 80 |
| R-54 | `spent_units` is computed from the §9 table (D-18) and matches the mock log | W, P-17 (fault scenarios: 0 for refused calls) |  9ac966a: W 283 = 283; P-17 refusals 0 |
| R-55 | Nimble extract never sets `render` | W: every extract call in the log costs 1 per URL |  9ac966a: W every extract costs 1/URL |
| R-56 | Cost per correct field is at or below the baseline (brief §4). The first accepted measurement is the baseline | W |  9ac966a: **baseline** 283 units, 72/72, 3.931 units per correct field |

## Export / import (§10)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-57 | Export answers 200 `{track:"dossier", format_version:1, state:{...}}` and needs no auth | P-16 |  9ac966a: P-16 pass |
| R-58 | Import of an unchanged export answers 204 and atomically replaces all state. Repeating it does not duplicate anything. Previous destination data and credentials are removed | P-16 |  9ac966a: P-16 pass |
| R-59 | Preserved across import: accounts and hashed-password login, existing tokens, dossiers (ids, states, fields, citations, `researched_at`, `spent_units`), completed idempotent records and their responses (replays still 200 identical). Failed keys stay reusable | P-16 |  9ac966a: P-16 pass |
| R-60 | Invalid JSON is 400. Missing fields, wrong track or version, or an invalid state is 422, and the destination is unchanged | P-16 |  9ac966a: P-16 pass |
| R-61 | Export and import do not change the clock. Import makes no provider call. Export is a snapshot that later writes do not change. Reset clears imported state | P-16 |  9ac966a: P-16 pass |
| R-62 | An export taken mid-build holds the dossier as before the build. After import it is the last completed build, or `failed` with all fields unknown (D-22) | P-16b: mock delay fault, export during the first build, import, check `failed` with all fields unknown |  9ac966a: P-16b pass |

## Concurrency (§11)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-63 | Concurrent requests behave as if serial; requirements hold at every read | P-10, P-11, P-19: concurrent signups with one email give exactly one 201 |  9ac966a: P-05 race, P-10, P-11, P-19 pass |

## Process (team guidelines, brief)

| # | Requirement | How | Evidence |
|---|---|---|---|
| R-64 | `H` passes in `--mode isolated`: `highest contiguous stage: 1`, `claimed stage: 1` | H |  9ac966a: H pass 122/122, highest contiguous 1, claimed 1 (reviewer check 3) |
| R-65 | Commits touch only owned paths with the correct seat identity. No amend, rebase or force-push. Frozen folders are unchanged | I: `git log --format='%an %ae' -- stage-1/`; the hook in place |  9ac966a: all stage-1 commits implementer <implementer@seats.invalid>; no plan/frozen yet |
| R-66 | No secret or credential in the repository | I: grep for keys and tokens; `.env` files |  9ac966a: static.sh none |
| R-67 | Documents in `stage-1/` describe stage 1 and the run instructions are right | I |  9ac966a: RUN.md describes stage 1, commands correct |
| R-68 | Unit tests exist for the support engine (WO-4) and pass, and are not copied from corpus sentences | I: run them; grep the test sentences against the corpus |  9ac966a: 149 passed (python:3.12-slim); no corpus sentences in tests |
| R-69 | No seat-prefixed container, network or image is left after a check | `docker ps -a`, `docker network ls`, `docker images` filtered on `dossier-dark-factory-` |  9ac966a: env.sh down; no reviewer-prefixed container/network/image left |
