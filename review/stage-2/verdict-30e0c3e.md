# Verdict: stage 2, delivery 30e0c3eeba104dbd3e04d23de37c6ad04d635595

**ACCEPT**

This delivery was reviewed against:
- `challenges/dossier/spec/stage-2.md`, together with the stage-1 rules it keeps;
- `plan/stage-2/brief.md` up to ruling D-59 (`1b95d810549f7f3f1d7b59cf42e6be264b8460fa`);
- the ledger `review/stage-2/ledger.md`, as amended for D-59 at `675f20663cec090f39ac99b908646f2ad75b5727`.

Every ledger row has evidence for this commit, listed in the ledger's Evidence column. This is the first
stage-2 verdict. Nothing needs to change, so there are no findings.

## Evidence

| Check | Result |
|---|---|
| Clean checkout | `git clone` of the repository, `git checkout 30e0c3eeba104dbd3e04d23de37c6ad04d635595`, in `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-s2-src` |
| Build from RUN.md | `docker build --no-cache` of `stage-2/`, then `docker run` with RUN.md's flags (the image renamed with the seat prefix): `/health` returned `{"status":"ok"}` and `/` returned `text/html; charset=utf-8`. Healthy in 1.4 s with `--cpus 2 --memory 3g` |
| Provided checks, `--mode isolated` (reviewer run s2-1) | stage 1 pass, **122/122**; stage 2 pass, **12/12**; `highest contiguous stage: 2`, `claimed stage: 2`. Report revision `30e0c3eeba104dbd3e04d23de37c6ad04d635595`, 0 leaks, 0 fabrications. Output in `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-s2-1`. (The stage-3 probe also runs and fails; that is the next stage's sample, not this one's.) |
| Unit tests | **258 passed** (`python:3.12-slim`, RUN.md's command) |
| Static inspection | `git diff 9ac966a -- stage-1/` is empty (stage 1 is frozen). Every `stage-2/` commit is by `implementer <implementer@seats.invalid>`, and every commit since 9ac966a stays inside its author's paths. No sample domain or company name appears in `stage-2/app` or `stage-2/tests`. No direct HTTP to a provider: every call goes through `web_router`, with the browser extra. No secrets, no CDN. RUN.md and the module docstrings describe stage 2; `research.py` describes D-58/D-59 |
| API probes `probes2.py` | **96/98 pass**, 0 5xx responses. The 2 failures are judged under "Notes" below. Output in `/home/geekendzone/band-work/checks/dossier-dark-factory-reviewer-s2-2/probes` |
| Browser probes `ui.py` | **561/561 pass**. Output in `.../reviewer-s2-2/ui`, screenshots in `.../ui/shots` |
| Stage-1 probes against stage 2 (S1) | P-01..P-09, P-14..P-16, P-19..P-22 pass, with 0 5xx responses. P-10..P-13, P-16b and P-17 fail only on stage-1 expectations that stage 2 changes on purpose: render extracts (R-55'), the `candidates` key (R-19'), and 429 waits excluded from the 10 s bound (R-47'; S-21 is checked by Q-12 instead) |
| Q-20/Q-21 deployment | Internal Docker network on which only the mock is reachable, no `TAVILY_*`/`BROWSERBASE_*` variables, `--cpus 2 --memory 3g`: healthy in 0.26 s, one build ended `ready` at 75 units, 61 MiB of memory, outbound traffic blocked (`ConnectError`) |
| UI read (V) | Screens checked at 375 px and 1280 px: list, empty list, no match, refused, uncertain, loading, dossier (known, unknown, contested), building, not found, uncertain before and after commit, evidence, contested, empty contested, signup, login and their errors. Value and status are the clearest information on each screen. Citations are quoted excerpts linking to their URLs. Each state is distinct (colour plus icon plus word). Formatting is meant for people (`$19,500,000`, `501-1,000 employees`, `1 Mar 2026, 09:00 UTC`, "Company site", "News report", "No publication date"). There is no horizontal scroll (Q-44) |
| Cleanup | No `dossier-dark-factory-reviewer-*` container, network or image left (`env.sh down`) |

## D-59 checks

1. **Kernel path, full enumeration (D-59 (1)).** I ran the mock with `HOME=/tmp` so that its Chromium
   starts, the service with `KERNEL_*` set, and the sample corpus at epoch 0. Every build made the domain
   search, the name search and the 6 domain+field searches (8 searches). Four builds also made the 6
   name+field searches (14 searches). No build stopped early: my `build_checks` "≥ 7 successful searches
   naming the domain" check gave no issue on any build. Scored against my full-enumeration oracle (every
   searchable page plus every page cited by research): **608 units, 72/72, 8.444 units per correct
   field**, max build 59.
2. **Render path (D-59 (2)).** `KERNEL_*` unset. The query order is a constant in the code:
   `[domain, name, *field_queries(domain), *field_queries(name)][:1 + 4]`, where `field_queries` follows
   `FIELDS` order and uses the Appendix A statement phrases. No sample data is in it. Searches per build:
   4,4,3,5,3,3,3,3,3,3,5,3. None exceeds 1 + 4.
   - With the stop rule (delivered): **870 units, 66/72, 13.182**, max build 79.
   - Without the stop rule (my own measurement of a copy with only the `break` disabled, outside the
     repository, since deleted): **891 units, 64/72, 13.922**, 5 searches in every build.
   - The stop rule has more correct fields and fewer units, so the delivered variant is the winner.
     Both figures match the implementer's to the unit.
3. **Plan A on both paths (D-59 (3)).** The research run is reserved first on both paths (`run()`).
4. **Harness-like Kernel (mock started without `HOME=/tmp`, as the harness starts it).** In the service
   log, the first build logs `kernel open failed (500): ... the browser did not start`. The mock log has
   exactly one `kernel.session` call, with status 500 and cost 0. That build ended on render extracts at
   75 units. The 11 builds after it took the render path without trying Kernel again. Total **874 units,
   66/72**, max build 79. This matches the evidence in the delivery.

## Cost workload (brief §4): stage-2 baseline

Sample corpus, epoch 0, weather off, no faults, fresh service, one-user fixture, the 12 domains in order,
one at a time. In every run, the sum of `spent_units` equals the mock log total.

| Domain | Render units | Render correct | Kernel units | Kernel correct |
|---|---|---|---|---|
| ashgrove-solar.test | 71 | 6 | 47 | 6 |
| brightwater-labs.test | 77 | 3 | 57 | 6 |
| corvid-security.test | 67 | 6 | 47 | 6 |
| ferncliff-foods.test | 78 | 6 | 59 | 6 |
| halvorsen-robotics.test | 70 | 6 | 47 | 6 |
| larkspur-health.test | 79 | 5 | 51 | 6 |
| mosaic-freight.test | 64 | 6 | 45 | 6 |
| ostrava-mobility.test | 70 | 6 | 48 | 6 |
| pemberton-analytics.test | 67 | 6 | 46 | 6 |
| quillmate.test | 79 | 6 | 56 | 6 |
| tidemark-energy.test | 78 | 4 | 57 | 6 |
| windrush-bakery.test | 70 | 6 | 48 | 6 |
| **Total** | **870** | **66 / 72** | **608** | **72 / 72** |

**Stage-2 baseline: primary (render path) 13.182 units per correct field (870 units, 66/72);
secondary (Kernel path) 8.444 (608 units, 72/72).** No build is above 80 units. There is no Tavily, no
Browserbase and no plain extract. No URL is loaded twice in a build.

The render path loses 6 fields against the full oracle:
- brightwater-labs: founded_year, headcount_range, funding_total;
- larkspur-health: funding_total;
- tidemark-energy: ceo, funding_total.

Their pages are found only by field searches beyond the cap of 4, or they do not fit in the 80-unit
budget at 3 units per URL. D-58 (2) and D-59 (2) keep that cap, so these losses are not a finding.
Later deliveries that raise either figure without a reason recorded in the brief are rejected.

## Notes (not findings)

1. **Q-10 and Q-15 (render fallback): 1 and 3 fields lost.** Q-10: 4 Kernel sessions held open, the open
   is answered 429, and the build goes to render (wall 0.21 s). Q-15: Kernel sessions are dead. Every
   build ends `ready` with no time lost (0.2-0.4 s), with 1 Kernel open over 4 builds. The lost
   fields (brightwater-labs funding_total in Q-10; brightwater-labs founded_year, headcount_range and
   funding_total in Q-15) are a subset of the render-path losses accepted above. My probe compared these
   builds with the full oracle. The correct reference is the render-path result.
2. **Export `format_version` (for `@coordinator`).** Brief D-47 says that export `format_version` is 2.
   The delivery exports `format_version: 1` with `state.schema: 2`, which carries every field's
   candidates. It accepts stage-1 states (no `schema`) and rejects other versions with 422. This follows
   stage-1.md §10, which stage 2 does not change ("`format_version: 1`"; "wrong track/version → 422"),
   so the specification overrides D-47 on this point. Q-53 now checks version 1 and a round trip that
   keeps candidates (4/4 pass). Please record the correction to D-47 in the brief.
3. **Render path when the domain search finds nothing worth reading.** The stop rule then ends the
   enumeration after the domain search, so the name search never runs. This follows D-59 (2) as
   written. It costs fields only for a company whose own pages are not searchable but which other sites
   name. The sample corpus and my probe corpus have no such company. If the coordinator wants the name
   search to run in that case, that needs a ruling.
4. **Known gaps in the delivery (2 and 3) match the brief.** A build that loses Kernel partway through
   keeps the Kernel query list and reads the rest through render (Q-10). A v1 import rebuilds only the exported citations,
   as D-57 says (Q-50, 23/23).

## Probe corrections made for this review (committed with this verdict)

- `probes2.py`: the stage-2 modules now come first on `sys.path`, because `review/stage-1/probes` also has
  a `workload.py`. The corpus probe now puts the sample corpus back in a `finally`. In the first run
  (discarded), the crash left the probe corpus loaded, and every later probe failed against it.
- `probes2.py` Q-53: checks `format_version` 1 (see note 2).
- `env.sh`: `MOCK_ARGS` passes `-e HOME=/tmp` to the mock for the Kernel-path figure. Leave it unset to
  start the mock as the harness does.
- `score2.py` `build_checks`: the Kernel-path search check applies only to builds that called Kernel. A build
  after a failed Kernel open takes the render path, as D-58 (1) requires.
