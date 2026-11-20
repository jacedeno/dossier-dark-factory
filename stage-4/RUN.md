# Dossier, stage 4: run instructions

An HTTP service that researches companies by web domain and keeps an eight-field dossier for each
(the six company facts, the executives and the investors): every value its evidence supports as
candidates, each with the independent origin behind it, one value selected per field by a fixed rule
and whether two or more origins corroborate it, each value's history over time with a change feed,
answers as the dossier stood at an earlier time, batches of companies researched under one shared
budget, and the dossier, evidence and contested-field screens in a browser. Python 3.12, one process; the state is kept in SQLite on the container's own filesystem and
survives a container restart. Every provider call goes through WebRouter (`web_router`).

## Build and start

From this folder (`stage-4/`), one command builds the image and starts the service on port 8080:

```sh
docker build -t dossier-stage-4 . && docker run --rm -p 8080:8080 -e PORT=8080 \
  -e NIMBLE_API_KEY -e NIMBLE_BASE_URL -e TAVILY_API_KEY -e TAVILY_BASE_URL \
  -e KERNEL_API_KEY -e KERNEL_BASE_URL -e BROWSERBASE_API_KEY -e BROWSERBASE_BASE_URL dossier-stage-4
```

The `-e NAME` flags pass the provider variables through from your shell; export them first (see
below). Leave a `*_BASE_URL` unset to use that provider's live endpoint; never set it empty.
`GET http://localhost:8080/health` answers `{"status": "ok"}` once the service is ready, and
`http://localhost:8080/` opens the browser screens (sign up first).

| Variable | Meaning |
|---|---|
| `PORT` | Port to listen on, default `8080` |
| `NIMBLE_API_KEY`, `NIMBLE_BASE_URL` | Nimble credential and endpoint: search, research and rendered extracts |
| `KERNEL_API_KEY`, `KERNEL_BASE_URL` | Kernel credential and endpoint: browser sessions that read pages as a browser shows them. Optional; without them every page is read through Nimble's rendered extract, and a rendered extract Nimble refuses is not read another way |
| `TAVILY_API_KEY`, `TAVILY_BASE_URL` | Tavily credential and endpoint: a search Nimble refuses is made once through Tavily instead. Optional; without them a refused search finds nothing |
| `BROWSERBASE_API_KEY`, `BROWSERBASE_BASE_URL` | Accepted; Browserbase is not called |

## Against the mock web

The mock web in `challenges/dossier/web` (sample corpus) stands in for the providers. From the
kickoff repository root:

```sh
docker build -t dossier-web challenges/dossier/web
docker network create dossier
docker run --rm -d --name web --network dossier -e MOCK_ADMIN_TOKEN=local-admin \
  -v "$PWD/challenges/dossier/web/corpus/sample:/data/corpus:ro" -p 18080:8080 dossier-web
```

Then, from this folder, start the service on the same network:

```sh
docker build -t dossier-stage-4 . && docker run --rm --network dossier -p 8080:8080 -e PORT=8080 \
  -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://web:8080/nimble \
  -e TAVILY_API_KEY=local -e TAVILY_BASE_URL=http://web:8080/tavily \
  -e KERNEL_API_KEY=local -e KERNEL_BASE_URL=http://web:8080/kernel \
  -e BROWSERBASE_API_KEY=local -e BROWSERBASE_BASE_URL=http://web:8080/browserbase dossier-stage-4
```

## Budgets

Every provider call reserves its cost before it is sent: a build spends at most 80 units, and the builds of
a batch (`POST /batches`) together spend at most the batch's `budget_units`. A call a provider refuses
costs nothing.

## State and restarts

The state (accounts, tokens, dossiers with every build, history and the change feed, batches,
idempotency records and a set clock) is kept in SQLite under `/srv/data` on the container's own filesystem; no
volume is needed. Every change the service acknowledges is on disk before its response is sent, so the
container may be stopped abruptly (`docker kill -s KILL <container>`) and started again
(`docker start <container>`) and the service answers as before; a build the stop interrupted ends
`failed` with the units it had reserved, counted in its dossier and its batch, before the service reports
healthy. A new container starts empty. To restart a container after a
stop, run it without `--rm` (with `--rm`, Docker removes the container, and its state, when it stops).

## Unit tests

```sh
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest httpx
.venv/bin/python -m pytest tests  # each test keeps its state in a temporary directory
```
