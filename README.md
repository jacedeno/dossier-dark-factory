<p align="center">
  <img src="assets/cover.png" alt="Dossier Dark Factory: three agent seats in one Band room built a company-research service through all four stages, each accepted by their own reviewer" width="100%">
</p>

<h1 align="center">Dossier, built by a three-seat dark factory</h1>

<p align="center">
  <a href="plan/frozen"><img src="https://img.shields.io/badge/stages-4%2F4%20accepted-2ea44f?style=flat-square" alt="Stages: 4/4 accepted"></a>
  <a href="#how-the-run-went"><img src="https://img.shields.io/badge/human%20input-1%20dispatch%20per%20stage-f0a030?style=flat-square" alt="Human input: 1 dispatch per stage"></a>
  <a href="FACTORY.md#measured"><img src="https://img.shields.io/badge/delivery-324%20min-1f6feb?style=flat-square" alt="Delivery: 324 min"></a>
  <a href="review/stage-1/verdict-98a5027.md"><img src="https://img.shields.io/badge/reviewer-1%20real%20REJECT-cf222e?style=flat-square" alt="Reviewer: 1 real REJECT"></a>
  <a href="FACTORY.md#measured"><img src="https://img.shields.io/badge/research%20cost-9.8%20units%20per%20field-8957e5?style=flat-square" alt="Research cost: 9.8 units per correct field"></a>
  <a href="FACTORY.md#measured"><img src="https://img.shields.io/badge/spend-%24110%20list%20prices-6e7781?style=flat-square" alt="Spend: $110 at list prices"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Claude%20Code-3%20seats%2C%20Opus%205.5-d97757?style=flat-square&logo=claude&logoColor=white" alt="Claude Code: 3 seats, Opus 5.5">
  <img src="https://img.shields.io/badge/BAND-one%20room%20per%20stage-111827?style=flat-square" alt="BAND: one room per stage">
  <img src="https://img.shields.io/badge/Nimble-via%20WebRouter-0b7285?style=flat-square" alt="Nimble via WebRouter">
  <img src="https://img.shields.io/badge/Docker-clean%20container-2496ed?style=flat-square&logo=docker&logoColor=white" alt="Docker: clean container">
  <img src="https://img.shields.io/github/languages/top/jacedeno/dossier-dark-factory?style=flat-square&logo=python&logoColor=white" alt="Top language">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/jacedeno/dossier-dark-factory?style=flat-square" alt="License"></a>
  <img src="https://img.shields.io/github/last-commit/jacedeno/dossier-dark-factory?style=flat-square" alt="Last commit">
</p>

<p align="center"><a href="https://youtu.be/KBxR7qfuQa8"><img src="https://img.shields.io/badge/watch-the%203%20min%20video-ff0000?style=for-the-badge&logo=youtube&logoColor=white" alt="Watch the 3 minute video"></a></p>

Entry for the BAND x HackerSquad Dark Factory Buildathon, **Dossier** track.
Owner: Jose Cedeno (one person; the band is three Claude Code seats in Band Desktop).

**Result: all four stages reached**, each accepted by the band's own reviewer and frozen before the
next was opened. On a fresh clone the organizer's harness (`--mode isolated`) passes stages 1-4,
`highest contiguous stage: 4`.

## How the run went

The owner's only input was one dispatch per stage, each posted to a fresh room for that stage
(`room-1.json` … `room-4.json`). No seat asked the owner anything; the coordinator's owner messages
are its final reports.

| Stage | Room | Delivery time | Reviewer verdicts | Accepted | Research cost, primary path |
|---|---|---|---|---|---|
| 1 | `room-1.json` | 52 min | REJECT `98a5027`, ACCEPT `9ac966a` | `9ac966a` | 3.931 units per correct field |
| 2 | `room-2.json` | 152 min (about 90 min of it a usage-limit pause) | ACCEPT `30e0c3e` | `30e0c3e` | 13.182 |
| 3 | `room-3.json` | 59 min | ACCEPT `668eeb9` | `668eeb9` | 11.286 |
| 4 | `room-4.json` | 61 min | ACCEPT `1930031` | `1930031` | **9.775** (6.448 with browser sessions) |

Delivery time is the first to the last seat message in the room. Stage costs use each stage's own
workload and are not comparable across stages; stage 4's figure is on two rounds of the 12 sample
companies (178/192 fields correct, no build above 80 units). Detail: `FACTORY.md`, section
"Measured".

## How a stage runs

```mermaid
flowchart LR
    O(["Owner<br/>one dispatch"]) -->|"@coordinator"| C["coordinator<br/>brief, work orders, rulings"]
    C -->|"@implementer"| I["implementer<br/>one commit per work order<br/>in stage-N/"]
    C -->|"@reviewer"| R["reviewer<br/>own ledger, probes, cost runs<br/>from the spec"]
    I -->|"delivery: full commit hash"| R
    R -->|"REJECT + numbered findings"| C
    C -->|"new work orders"| I
    R -->|"ACCEPT"| F["coordinator freezes stage-N/<br/>final report"]
    F -.->|"next stage: new room,<br/>copy of the accepted folder"| O
```

Each stage gets its own room and one dispatch. A commit hook enforces who writes where: only the
implementer writes `stage-N/`, only the coordinator writes `plan/`, only the reviewer writes
`review/`, and nobody touches a folder listed in `plan/frozen`. Detail: `FACTORY.md`.

<table>
  <tr>
    <td width="55%"><img src="assets/band-room.png" alt="The stage-4 Band room: the implementer asks the coordinator for a ruling, and the coordinator hands the work orders to the implementer and the reviewer"></td>
    <td width="45%"><img src="assets/app-fields.png" alt="The stage-4 app: field cards with value, when it became true, when the service learned it, independent origins, corroboration and cited excerpts"></td>
  </tr>
  <tr>
    <td><sub>Stage 4 in Band: a ruling request from the implementer, then the coordinator's handoff to both seats.</sub></td>
    <td><sub>The stage-4 app against the mock web: each field with its origins, corroboration and cited excerpts.</sub></td>
  </tr>
</table>

## How to read this repository

| Path | What it is | Written by |
|---|---|---|
| `FACTORY.md` | The factory: seats, setup, how it works, how it catches bad work, measured cost, what failed | owner |
| `mandates/` | One mandate per seat, named as the room shows it, starting with harness, model and effort | owner |
| `factory/` | Seat tooling, team guidelines and the commit hook the band ran with | owner |
| `plan/stage-N/` | Briefs, work orders, numbered decisions, outcome of each stage; `plan/frozen` | coordinator |
| `review/stage-N/` | Requirement ledgers, probes, cost runs and verdicts | reviewer |
| `stage-1/` … `stage-4/` | One complete, buildable service per stage (`Dockerfile`, `RUN.md`, source, tests) | implementer |
| `room-1.json` … `room-4.json` | The four rooms, downloaded from Band unchanged | Band |
| `dossier-runway.com.json` | `GET /dossiers/runway.com` from `stage-4/`, built against the live web with Nimble | the service |

Good places to start:

- A stage end to end: `plan/stage-4/brief.md`, then `plan/stage-4/outcome.md`, then
  `review/stage-4/`.
- A real rejection: `review/stage-1/verdict-98a5027.md` and the fixes that followed (WO-8, WO-9).
- Measured choices: the "Rejected or withdrawn on the way" section of each `plan/stage-N/outcome.md`.
- Who did what: `git log --format='%an %s'`. Every commit under `stage-N/` is the implementer's, and
  the commit hook (`factory/hooks/pre-commit`) refuses anyone else there.

## Run a stage

Each folder builds and starts on its own from a clean container: follow its `RUN.md` (for example
`stage-4/RUN.md`, which also shows how to run it against the challenge's local mock web).

## The live runway.com dossier

Made with the procedure in the participant guide on `stage-4/` (Nimble key, the other providers
given placeholder keys): `ready` in 171 s, 80 units. It found the legal name, city, founding year
and CTO, contested the funding total, and left the CEO, headcount and investors unknown. Its log shows
why it came out thin: the placeholder Kernel key makes the first build plan the browser path, the
browser call is refused, and the 80-unit allowance goes on searches without reading the original
pages (stage-4 known gap O-2). The file is saved verbatim, as the guide requires.

## License

[MIT](LICENSE)
