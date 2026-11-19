# Dossier, stage 1: run instructions

An HTTP service that researches companies by web domain and keeps a six-field dossier for each.
Python 3.12, one process, in-memory state; every provider call goes through WebRouter (`web_router`).

## Build and start

From this folder (`stage-1/`), one command builds the image and starts the service on port 8080:

```sh
docker build -t dossier-stage-1 . && docker run --rm -p 8080:8080 -e PORT=8080 \
  -e NIMBLE_API_KEY -e NIMBLE_BASE_URL -e TAVILY_API_KEY -e TAVILY_BASE_URL dossier-stage-1
```

The `-e NAME` flags pass the provider variables through from your shell; export them first (see
below). Leave `NIMBLE_BASE_URL` unset to use the live Nimble endpoint; never set it empty.
`GET http://localhost:8080/health` answers `{"status": "ok"}` once the service is ready.

| Variable | Meaning |
|---|---|
| `PORT` | Port to listen on, default `8080` |
| `NIMBLE_API_KEY`, `NIMBLE_BASE_URL` | Nimble credential and endpoint (the provider used for research) |
| `TAVILY_API_KEY`, `TAVILY_BASE_URL` | Accepted; Tavily is not called by this stage |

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
docker build -t dossier-stage-1 . && docker run --rm --network dossier -p 8080:8080 -e PORT=8080 \
  -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://web:8080/nimble \
  -e TAVILY_API_KEY=local -e TAVILY_BASE_URL=http://web:8080/tavily dossier-stage-1
```

## Unit tests

```sh
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest httpx
.venv/bin/python -m pytest tests
```
