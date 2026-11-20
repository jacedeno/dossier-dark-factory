# Factory

A three-seat software factory for Band Desktop. The owner writes one dispatch; a coordinator plans
and rules, an implementer builds, a reviewer checks independently, and the band works through the
job increment by increment without the owner until the coordinator's final report.

Nothing in the mandates, the team guidelines or the tooling names a particular problem. Everything
specific to a job goes into the dispatch.

## Seats

| Seat | Harness, model, effort | Owns | Never does |
|---|---|---|---|
| `coordinator` | Claude Code, `claude-opus-5-5`, high | `plan/`: briefs with numbered work orders and decisions, rulings, freezes (`plan/frozen`), outcomes, final report | write product code, review it, ask the owner anything |
| `implementer` | Claude Code, `claude-opus-5-5`, high | increment folders: code, build, run instructions, unit tests; deliveries naming a commit | edit frozen folders, the plan or the review |
| `reviewer` | Claude Code, `claude-opus-5-5`, high | `review/`: requirement ledger, own probes, verdicts | write product code, accept without evidence |

The mandates (`mandates/<seat>.md`) start with the exact harness, model and effort; `factory-seats`
reads those lines to configure each seat, so the header is what the seat really runs.

## Stand it up

Requirements: Band Desktop 0.4.18+ signed in (`band whoami`), its daemon running, Claude Code
installed and signed in, Git, Docker, Python 3.12+.

```sh
# 1. A fresh result repository with the factory in it. <regex> matches the increment folders.
bin/factory-new /abs/path/result --increments '^stage-[0-9]+/' \
    --owner-name "Your Name" --owner-email you@users.noreply.github.com

# 2. Seats, team and room in Band Desktop (state goes to ~/band-work/state/<run>.env).
/abs/path/result/factory/bin/factory-seats create /abs/path/result <run>

# 3. Write the dispatch (the whole job: paths, requirements or where to read them, checks,
#    environment facts) and post it. It is the only owner message of the run.
/abs/path/result/factory/bin/factory-dispatch <run> dispatch.md

# 4. After the final report: download the room (Band console, Download full session) as
#    room.json, then measure and take the band down.
/abs/path/result/factory/bin/factory-report <run>
/abs/path/result/factory/bin/factory-seats remove <run> --room-downloaded
```

`factory-lint <mandates-dir> [--vocabulary file.json] [--words file]` checks that every mandate
has its header and names nothing from a given problem's vocabulary; `factory-new` and
`factory-seats` run it first and refuse on a finding.

## How it works

1. **Dispatch.** The owner posts one message to `@coordinator`: the job, the repository path, the
   increments and where their requirements are, how to check them, and facts about the environment.
2. **Brief.** For each increment the coordinator restates the requirements, splits them into
   numbered work orders, rules on every ambiguity as a numbered decision, defines the evidence it
   will accept, and commits all of it before work starts.
3. **Handoff.** The coordinator sends the complete task to both seats by `@handle`, in numbered
   parts when long. A pointer to an earlier message is not a handoff.
4. **Build and prepare in parallel.** The implementer copies the last accepted increment forward
   (and updates every document in the copy), then builds one work order per commit. Meanwhile the
   reviewer writes its requirement ledger and its own probes from the specification.
5. **Delivery.** The implementer builds from a clean checkout, runs the provided checks once, and
   posts the commit hash with what it covers.
6. **Review.** The reviewer checks out exactly that commit, builds it clean, runs the provided checks
   in grading mode, its own probes and the ledger row by row, and commits a numbered `ACCEPT` or
   `REJECT` verdict with evidence.
7. **Loop or freeze.** Findings go back as work orders; an acceptance is frozen in `plan/frozen` and
   written up as the increment's outcome. The next increment's requirements are opened only then.
8. **Final report** to the owner: per increment the accepted commit, verdict, checks, deliveries and
   rejections, cost, known gaps.

## How it catches bad work

- **Independent review against the specification, not the samples.** The reviewer writes probes for
  what the provided checks never exercise and rejects code shaped around sample checks or data.
- **Clean-build rule.** Both the implementer (before delivery) and the reviewer (before verdict)
  build from a clean checkout following the run instructions.
- **Commit hook** (`factory/hooks/pre-commit`, installed by `factory-new`): a seat can commit only
  to the paths it owns, nobody can change a frozen folder, and the owner cannot commit inside an
  increment folder.
- **Stale documents are a rejection.** A copied-forward folder must not describe the previous
  increment anywhere.
- **Cost workload.** When the job has a measurable cost, the brief fixes a workload and the
  reviewer measures cost per correct result on it every increment; an unexplained regression is a
  rejection.
- **Recovery.** Each mandate says how to rebuild state from the repository and the room after an
  interruption, so a seat that restarts continues the open work order instead of starting over.

## Design choices and what they cost

- **Three seats, one each of plan, build, check.** The smallest band where nobody reviews their own
  work and planning is not interrupted by building. Cost: the implementer is the bottleneck; the
  coordinator keeps the reviewer busy preparing while code is written.
- **Band-native setup.** Seats, team and room are created with `band agent create`, `band team` and
  `band chat`, with the mandate live-linked as each seat's instructions. No custom launcher to
  maintain; another team needs only Band Desktop and this folder.
- **Everything in Git.** Briefs, decisions, ledgers, probes and verdicts are committed by the seat
  that owns them, so the history shows who did what and every code commit traces to a work order.
- **One check run at a time.** Parallel container checks overload a workstation and time out.

- **One room and one dispatch per increment** (`factory-seats room`, then `factory-dispatch`). The
  seats, team and mandates stay the same; each room holds exactly one increment. Cost: the owner
  posts one dispatch per increment instead of one for the whole job. In return a usage limit or an
  interruption costs at most one increment, and each room reads on its own.
- **A sign-in probe before every dispatch.** `factory-dispatch` makes one tiny model call first and
  refuses if it fails, because a seat whose sign-in has expired drops the dispatch with its failed
  turn.

## Measured

Submitted run `dossier-dark-factory`, Dossier track, 2026-11-19. Three seats, Claude Code,
`claude-opus-5-5`, effort high. One room and one dispatch per stage. Each dispatch was posted at the
start of a fresh 5-hour usage window, except stage 2.

**Time.** Measured as the judges do: first to last seat message in the room.

| Stage | Delivery time | Deliveries | Rejections | Seat text messages | Commits |
|---|---|---|---|---|---|
| 1 | 52 min | 2 | 1 | 39 | 24 |
| 2 | 152 min | 1 | 0 | 27 | 25 |
| 3 | 59 min | 1 | 0 | 24 | 21 |
| 4 | 61 min | 1 | 0 | 22 | 20 |
| **Total** | **324 min** | 5 | 1 | 112 | 90 (seats) |

About 90 of stage 2's minutes are a pause: every seat hit the account's 5-hour usage limit. They
were restarted after the reset, and Band redelivered the dropped messages, so nobody resent
anything. Without the pause the four stages took about 3 h 54 min. Commits per stage are the seat
commits up to and including that stage's freeze commit.

**Model spend.** Band's per-room estimate at list prices, for the agent sessions of the room.

| Seat | Stage 1 | Stage 2 | Stage 3 | Stage 4 | Total |
|---|---|---|---|---|---|
| coordinator | $3.89 | $4.56 | $3.01 | $2.65 | $14.11 |
| implementer | $13.33 | $13.63 | $13.64 | $14.04 | $54.64 |
| reviewer | $9.90 | $9.12 | $10.86 | $11.77 | $41.65 |
| **Total** | $27.13 | $27.31 | $27.51 | $28.46 | **$110.41** |

Tokens are almost all cache reads, about 69-74 M per room. The seats ran on a Claude subscription,
so the dollars are list-price equivalents, not money spent. The implementer costs most, and the
reviewer comes close: in this factory review is not a cheap afterthought.

**Work split.** Commits: implementer 44, coordinator 24, reviewer 22. Every seat mentions every
other seat in every room. The owner's only messages are the four dispatches.

**Research cost** (the band's own measurement, reviewer's oracle). The brief fixes a workload, and
the reviewer reruns it every increment. Stage 4 workload: 12 sample companies, a build and a
refresh one day later.

| Path | Units | Correct fields | Units per correct field | Max build |
|---|---|---|---|---|
| Page render (primary) | 1740 | 178 / 192 | 9.775 | 80 |
| Browser sessions available | 1238 | 192 / 192 | 6.448 | 60 |

Each stage had a larger workload, and per correct field it still went down: 13.182 → 11.286 →
9.775 on the render path, 8.444 → 7.357 → 6.448 with browser sessions. The 14 render-path misses are
pages the 80-unit allowance does not reach. None of them is a wrong value.

**Bad work it caught** (from the verdicts and outcomes in `review/` and `plan/`):

- Stage 1, first delivery `98a5027`: the provided checks passed 122/122, yet the reviewer rejected
  it. A build took 13.5 s under a permanent rate limit, against a 10 s bound, and it cited search
  snippets that could be truncated. Two work orders fixed both. The second delivery was accepted
  with the build at 7.8 s.
- Stage 2: the brief had fixed an export version that contradicted the stage-1 specification; it
  was caught during the stage, the export fixed (`414083c`) and the brief corrected by a numbered
  decision (D-60).
- Measured choices replaced guesses. In stage 2 a stop rule was dropped on the browser path,
  because it lost 5 required fields to save 85 units. In stage 4 an extra search was measured
  (+11 units, one field fewer) and withdrawn.

## What we tried that failed

Rehearsals of this factory, before the submitted run, and what changed because of each:

1. **One dispatch for the whole job in one room.** A full four-stage rehearsal with three Opus
   seats hit the 5-hour usage limit in the middle of the last stage. The builder's turn failed, the
   message waiting for it was dropped, and no seat had anything left to wake it. Restarting the room
   took an owner message, which counts as steering. Changed to one room and one dispatch per
   increment, each posted at the start of a fresh usage window. In the submitted run stage 2 was
   still started inside a window and paused for 90 minutes. Stages 3 and 4 then waited for a fresh
   window and ran without a pause.
2. **An expired harness sign-in lost the first dispatch.** After the seats were restarted the owner
   resent it, but the restart had already redelivered the dropped message, so it arrived twice and
   Band logged the copy as steering. Changed: `factory-dispatch` probes the sign-in first, and the
   rule is never to resend after a restart.
3. **The coordinator acknowledged the dispatch to the owner.** That is an owner exchange the job
   does not need. The mandate now keeps the coordinator silent to the owner until its final report.
4. **Seats left 13 test containers running for two days.** The dispatch now requires every
   container, network and image to carry a `<run>-<seat>-` prefix and be removed afterwards, and the
   reviewer checks that none are left.
5. **A copied-forward folder still described the previous increment.** A rehearsal's last folder
   said "stage 1" in its `RUN.md` and image tag. Stale documents are now an explicit rejection
   reason, and the dispatch tells the implementer to update every document in the copy.
6. **Band's usage view did not attribute spend** to agents made with `band agent create`.
   `factory-report` reads the seats' own transcripts for tokens, and also prints Band's per-room
   estimate, which is the spend table above.

Still open after the submitted run:

- **The live `runway.com` dossier came out thin.** It found 4 of 8 fields, contested 1 and left 3
  unknown. The guide's procedure gives the browser provider a placeholder key. With that key the
  service plans its first build for the browser path, the browser call is refused, and the 80 units
  go on searches without reading the original pages. The band had recorded this as a known gap
  (stage-4 outcome, O-2), measured only against the mock. The factory has no stage that runs the
  live procedure itself, which would have made the band fix it.
