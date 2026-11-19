"""Small HTTP helpers shared by the reviewer's probes and workload. Standard library plus httpx."""
from __future__ import annotations

import json
import os
import sys
import time
import uuid

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "oracle"))

SVC = os.environ.get("SVC_URL", "http://127.0.0.1:28000")
MOCK = os.environ.get("MOCK_URL", "http://127.0.0.1:28080")
ADMIN = os.environ.get("MOCK_ADMIN_TOKEN", "reviewer-admin")

FIXTURE_NOW = "2026-03-01T09:00:00+00:00"
FIVEXX: list[str] = []  # every 5xx any probe client saw


def _hook(r):
    if r.status_code >= 500:
        FIVEXX.append(f"{r.request.method} {r.request.url} {r.status_code}")


def fixture(users=None, now=FIXTURE_NOW):
    if users is None:
        users = [{"id": "u_rev", "email": "rev@example.com", "password": "correct horse",
                  "display_name": "Rev"}]
    return {"now": now, "users": users}


class Svc:
    def __init__(self, base=SVC, timeout=30.0):
        self.c = httpx.Client(base_url=base, timeout=timeout, event_hooks={"response": [_hook]})

    def req(self, method, path, token=None, key=None, json_body=None, raw=None, headers=None):
        h = dict(headers or {})
        if token is not None:
            h["Authorization"] = f"Bearer {token}"
        if key is not None:
            h["Idempotency-Key"] = key
        if raw is not None:
            h.setdefault("Content-Type", "application/json")
            return self.c.request(method, path, content=raw, headers=h)
        if json_body is not None:
            return self.c.request(method, path, json=json_body, headers=h)
        return self.c.request(method, path, headers=h)

    def reset(self, fx=None):
        r = self.req("POST", "/_test/reset", json_body=fx or fixture())
        assert r.status_code == 204, (r.status_code, r.text)

    def login(self, email="rev@example.com", password="correct horse"):
        r = self.req("POST", "/auth/login", json_body={"email": email, "password": password})
        assert r.status_code == 200, (r.status_code, r.text)
        return r.json()["token"]

    def create(self, token, domain, key=None):
        return self.req("POST", "/dossiers", token=token, key=key or uuid.uuid4().hex,
                        json_body={"domain": domain})

    def wait(self, token, domain, timeout=300.0, poll=0.2):
        t0 = time.monotonic()
        while True:
            r = self.req("GET", f"/dossiers/{domain}", token=token)
            if r.status_code == 200 and r.json().get("state") != "building":
                return r.json(), time.monotonic() - t0
            if time.monotonic() - t0 > timeout:
                raise TimeoutError(f"{domain} still building after {timeout}s: {r.text[:300]}")
            time.sleep(poll)


class Mock:
    def __init__(self, base=MOCK, token=ADMIN):
        self.c = httpx.Client(base_url=base, timeout=30.0, headers={"X-Mock-Admin": token})

    def reset(self, epoch=0):
        r = self.c.post("/_mock/reset", json={"epoch": epoch})
        assert r.status_code == 204, r.text

    def fault(self, provider, methods, mode, seconds=None):
        body = {"provider": provider, "methods": methods, "mode": mode}
        if seconds is not None:
            body["seconds"] = seconds
        r = self.c.post("/_mock/faults", json=body)
        assert r.status_code == 204, r.text

    def weather(self, on):
        r = self.c.post("/_mock/weather", json={"on": on})
        assert r.status_code == 204, r.text

    def log(self):
        r = self.c.get("/_mock/log")
        assert r.status_code == 200, r.text
        return r.json()["calls"]


def dump(path, obj):
    with open(path, "w") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False, default=str)
