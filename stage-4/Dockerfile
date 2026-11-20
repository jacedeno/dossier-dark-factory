# Dossier stage-4 service. Builds a self-contained image: every runtime dependency is installed here,
# so the container needs no network at run time other than the provider endpoints.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080

WORKDIR /srv

# libatomic1: the Playwright driver (Node) that drives Kernel sessions over CDP links against it.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

# The durable state lives in /srv/data on the container's own filesystem: it survives a container
# restart, and a fresh container starts empty.
RUN useradd --system --no-create-home dossier && mkdir /srv/data && chown dossier /srv/data
USER dossier

EXPOSE 8080
CMD ["python", "-m", "app"]
