"""Reviewer API probes for stage 1, written from the specification (ledger P-nn).

Preconditions: env.sh up <stage-1 dir> (mock with the sample corpus on :28080, service on :28000).
Usage: probes.py <out-dir> [P-01 P-05 ...]    (default: all probes)
Each probe resets the mock and the service itself. Results go to <out-dir>/probes.json.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import sys
import time
import traceback
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from client import FIVEXX, FIXTURE_NOW, Mock, Svc, dump, fixture  # noqa: E402
from appendix_a import FIELDS  # noqa: E402
from score import build_checks  # noqa: E402

D1 = "quillmate.test"          # sample-corpus domains used only as build targets
D2 = "mosaic-freight.test"
D3 = "windrush-bakery.test"
RFC3339 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?[+-]\d{2}:\d{2}$")

svc, mock = Svc(), Mock()


class Probe:
    def __init__(self, pid):
        self.pid, self.fails, self.notes = pid, [], []

    def check(self, cond, msg):
        if not cond:
            self.fails.append(msg)
        return cond

    def status(self, r, code, err=None, msg=""):
        ok = r.status_code == code
        if ok and err is not None:
            try:
                body = r.json()
                ok = (isinstance(body, dict) and isinstance(body.get("error"), dict)
                      and body["error"].get("code") == err
                      and isinstance(body["error"].get("message"), str))
            except Exception:
                ok = False
        self.check(ok, f"{msg} {r.request.method} {r.request.url.path}: want {code} {err or ''}, "
                       f"got {r.status_code} {r.text[:200]}")
        return ok

    def note(self, s):
        self.notes.append(s)


def fresh(users=None, now=FIXTURE_NOW):
    mock.reset(0)
    svc.reset(fixture(users, now))


def two_users():
    return [{"id": "u_ada", "email": "ada@example.com", "password": "correct horse", "display_name": "Ada"},
            {"id": "u_bob", "email": "bob@example.com", "password": "correct horse", "display_name": "Bob"}]


def err_envelope(r):
    try:
        b = r.json()
        return isinstance(b["error"]["code"], str) and isinstance(b["error"]["message"], str)
    except Exception:
        return False


def key():
    return uuid.uuid4().hex


# ------------------------------------------------------------------ P-01 health
def p01(p):
    n = len(mock.log())
    r = svc.req("GET", "/health")
    p.status(r, 200)
    p.check(r.json() == {"status": "ok"}, f"health body {r.text}")
    p.check(len(mock.log()) == n, "health made a provider call")


# ------------------------------------------------------------------ P-02 unknown routes, methods
def p02(p):
    for m, path in [("GET", "/nope"), ("POST", "/health"), ("DELETE", "/dossiers"), ("PUT", "/auth/login"),
                    ("GET", "/_test/reset"), ("GET", "/dossiers/a.test/refresh"), ("PATCH", "/dossiers/x.test")]:
        r = svc.req(m, path)
        p.check(r.status_code < 500, f"{m} {path} -> {r.status_code}")
        p.check(400 <= r.status_code < 500 and err_envelope(r), f"{m} {path} -> {r.status_code} {r.text[:120]} (no envelope)")


# ------------------------------------------------------------------ P-03 reset
def p03(p):
    fresh(two_users())
    t_ada = svc.login("ada@example.com")
    r = svc.req("POST", "/auth/signup", json_body={"email": "zed@example.com", "password": "correct horse", "display_name": "Z"})
    p.status(r, 201)
    t_zed = r.json()["token"]
    svc.create(t_ada, D1)
    # duplicate email (case-insensitive per D-4) -> 422, nothing changes
    dup = fixture([{"id": "a", "email": "x@example.com", "password": "correct horse", "display_name": "A"},
                   {"id": "b", "email": "X@Example.com", "password": "correct horse", "display_name": "B"}])
    p.status(svc.req("POST", "/_test/reset", json_body=dup), 422, "validation_failed", "dup email")
    dup2 = fixture([{"id": "a", "email": "x@example.com", "password": "correct horse", "display_name": "A"},
                    {"id": "b", "email": "x@example.com", "password": "correct horse", "display_name": "B"}])
    p.status(svc.req("POST", "/_test/reset", json_body=dup2), 422, "validation_failed", "dup email exact")
    p.status(svc.req("GET", "/dossiers", token=t_zed), 200, msg="state kept after failed reset")
    p.check(svc.req("GET", f"/dossiers/{D1}", token=t_ada).status_code == 200, "dossier lost after failed reset")
    # missing now, wrong types, malformed
    p.status(svc.req("POST", "/_test/reset", json_body={"users": []}), 422, "validation_failed", "missing now")
    p.status(svc.req("POST", "/_test/reset", json_body={"now": 5, "users": []}), 400, "malformed_request", "now int")
    p.status(svc.req("POST", "/_test/reset", json_body={"now": FIXTURE_NOW, "users": {}}), 400, "malformed_request", "users obj")
    p.status(svc.req("POST", "/_test/reset", raw=b"{not json"), 400, "malformed_request", "bad json")
    p.status(svc.req("POST", "/_test/reset", json_body=[1]), 400, "malformed_request", "array body")
    p.check(svc.req("GET", "/dossiers", token=t_zed).status_code == 200, "state lost after bad resets")
    # a real reset clears everything
    t0 = time.monotonic()
    r = svc.req("POST", "/_test/reset", json_body=fixture(two_users()))
    p.check(time.monotonic() - t0 < 10, "reset slower than 10 s")
    p.status(r, 204)
    p.status(svc.req("GET", "/dossiers", token=t_ada), 401, "unauthenticated", "old token after reset")
    p.status(svc.req("GET", "/dossiers", token=t_zed), 401, "unauthenticated", "signup token after reset")
    p.status(svc.req("POST", "/auth/login", json_body={"email": "zed@example.com", "password": "correct horse"}),
             401, "unauthenticated", "signed-up user after reset")
    t = svc.login("ada@example.com")
    r = svc.req("GET", "/dossiers", token=t)
    p.check(r.status_code == 200 and r.json()["dossiers"] == [], f"dossiers after reset {r.text[:200]}")
    # 100 users reset within 10 s, then logins work
    users = [{"id": f"u{i}", "email": f"u{i}@example.com", "password": "password%03d" % i, "display_name": f"U{i}"}
             for i in range(100)]
    t0 = time.monotonic()
    r = svc.req("POST", "/_test/reset", json_body=fixture(users))
    dt = time.monotonic() - t0
    p.status(r, 204, msg="100-user reset")
    p.check(dt < 10, f"100-user reset took {dt:.1f}s")
    p.note(f"100-user reset {dt:.2f}s")
    r = svc.req("POST", "/auth/login", json_body={"email": "u42@example.com", "password": "password042"})
    p.check(r.status_code == 200 and r.json().get("user_id") == "u42", f"seeded login {r.text[:200]}")
    # unknown fields in fixture are ignored
    fx = fixture(two_users())
    fx["extra"] = {"x": 1}
    fx["users"][0]["role"] = "admin"
    p.status(svc.req("POST", "/_test/reset", json_body=fx), 204, msg="unknown fixture fields")


# ------------------------------------------------------------------ P-04 clock
def p04(p):
    fresh(now="2026-03-01T09:00:00+00:00")
    t = svc.login()
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-03-01T08:59:59+00:00"}), 422, "validation_failed", "earlier")
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-03-01T09:00:00+00:00"}), 204, msg="equal (D-9)")
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-03-01T10:00:00+01:00"}), 204, msg="equal other offset")
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-03-01T09:30:00+00:00"}), 204, msg="later")
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-03-01T09:29:00Z"}), 422, "validation_failed", "earlier Z")
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-03-01T09:40:00"}), 422, "validation_failed", "no offset")
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "yesterday"}), 422, "validation_failed", "garbage")
    p.status(svc.req("POST", "/_test/clock", json_body={}), 422, "validation_failed", "missing now")
    p.status(svc.req("POST", "/_test/clock", json_body={"now": 1}), 400, "malformed_request", "int now")
    p.status(svc.req("POST", "/_test/clock", raw=b"nope"), 400, "malformed_request", "bad json")
    # build time = clock at request; clock stands still
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-03-01T13:15:30+02:00"}), 204)
    svc.create(t, D1)
    d, _ = svc.wait(t, D1)
    ra = d.get("researched_at")
    p.check(isinstance(ra, str) and RFC3339.match(ra), f"researched_at format {ra!r}")
    p.check(ra == "2026-03-01T13:15:30+02:00", f"researched_at {ra!r} != clock 2026-03-01T13:15:30+02:00 (D-8 offset)")
    time.sleep(1.2)
    d2 = svc.req("GET", f"/dossiers/{D1}", token=t).json()
    p.check(d2.get("researched_at") == ra, "researched_at moved without a clock call")
    # refresh time follows the clock
    svc.req("POST", "/_test/clock", json_body={"now": "2026-04-01T00:00:00+00:00"})
    svc.req("POST", f"/dossiers/{D1}/refresh", token=t, key=key())
    d3, _ = svc.wait(t, D1)
    p.check(d3.get("researched_at") == "2026-04-01T00:00:00+00:00", f"refresh researched_at {d3.get('researched_at')}")
    # reset sets the clock back
    svc.reset(fixture(now="2026-01-01T00:00:00+00:00"))
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-01-01T00:00:01+00:00"}), 204, msg="after reset to earlier now")


# ------------------------------------------------------------------ P-05 auth
def p05(p):
    fresh(two_users())
    s = lambda b: svc.req("POST", "/auth/signup", json_body=b)  # noqa: E731
    r = s({"email": "c@example.com", "password": "12345678", "display_name": "Cee"})
    p.status(r, 201, msg="signup 8-char password")
    b = r.json()
    p.check(set(b) >= {"user_id", "display_name", "token"} and b["display_name"] == "Cee", f"signup body {b}")
    p.check(isinstance(b.get("user_id"), str) and len(b["user_id"]) <= 64, "user_id not an id string")
    p.status(s({"email": "c@example.com", "password": "12345678", "display_name": "C2"}), 409, "email_taken")
    p.status(s({"email": "C@Example.com", "password": "12345678", "display_name": "C2"}), 409, "email_taken", "case-insensitive (D-4)")
    p.status(s({"email": "d@example.com", "password": "1234567", "display_name": "D"}), 422, "validation_failed", "7-char pw")
    for e in ["noat", "@example.com", "a@", "a@@b.com", "a b@example.com", ""]:
        p.status(s({"email": e, "password": "12345678", "display_name": "D"}), 422, "validation_failed", f"email {e!r}")
    p.status(s({"email": "d@example.com", "password": "12345678", "display_name": ""}), 422, "validation_failed", "empty name")
    p.status(s({"email": "d@example.com", "password": "12345678", "display_name": "   "}), 422, "validation_failed", "blank name (D-4)")
    p.status(s({"email": "d@example.com", "password": "12345678", "display_name": "x" * 101}), 422, "validation_failed", "101 name")
    p.status(s({"email": "d@example.com", "password": "12345678", "display_name": "é" * 100}), 201, msg="100-char name")
    p.status(s({"email": "e@example.com", "password": "12345678"}), 422, "validation_failed", "missing name")
    p.status(s({"password": "12345678", "display_name": "E"}), 422, "validation_failed", "missing email")
    p.status(s({"email": "e@example.com", "password": 12345678, "display_name": "E"}), 400, "malformed_request", "int pw")
    p.status(s({"email": ["e@example.com"], "password": "12345678", "display_name": "E"}), 400, "malformed_request", "list email")
    p.status(svc.req("POST", "/auth/signup", raw=b'{"email": '), 400, "malformed_request", "bad json")
    p.status(s({"email": "f@example.com", "password": "12345678", "display_name": "F", "extra": [1]}), 201, msg="unknown field")
    # login
    lg = lambda e, pw: svc.req("POST", "/auth/login", json_body={"email": e, "password": pw})  # noqa: E731
    r = lg("ada@example.com", "correct horse")
    p.status(r, 200)
    p.check(r.json().get("user_id") == "u_ada" and r.json().get("display_name") == "Ada", f"seeded login {r.text}")
    p.status(lg("ada@example.com", "wrong horse"), 401, "unauthenticated", "wrong pw")
    p.status(lg("nobody@example.com", "correct horse"), 401, "unauthenticated", "unknown email")
    p.status(lg("c@example.com", "12345678"), 200, msg="signed-up login")
    p.status(svc.req("POST", "/auth/login", json_body={"email": "ada@example.com"}), 422, "validation_failed", "login missing pw")
    # multiple tokens valid
    t1, t2 = svc.login("ada@example.com"), svc.login("ada@example.com")
    p.status(svc.req("GET", "/dossiers", token=t1), 200, msg="token 1")
    p.status(svc.req("GET", "/dossiers", token=t2), 200, msg="token 2")
    p.status(svc.req("GET", "/dossiers", token=b["token"]), 200, msg="signup token")
    # concurrent signups with one email: exactly one 201
    with cf.ThreadPoolExecutor(10) as ex:
        rs = list(ex.map(lambda _: Svc().req("POST", "/auth/signup", json_body={
            "email": "race@example.com", "password": "12345678", "display_name": "R"}), range(10)))
    codes = sorted(r.status_code for r in rs)
    p.check(codes.count(201) == 1 and codes.count(409) == 9, f"concurrent signup codes {codes}")


# ------------------------------------------------------------------ P-06 bearer auth
def p06(p):
    fresh()
    bad = [None, "garbage", "Bearer", "Basic abc", "Bearer nope-token"]
    for h in bad:
        hdr = {} if h is None else {"Authorization": h}
        for m, path, body in [("GET", "/dossiers", None), ("GET", f"/dossiers/{D1}", None),
                              ("POST", "/dossiers", {"domain": D1}), ("POST", f"/dossiers/{D1}/refresh", None)]:
            r = svc.req(m, path, json_body=body, headers=hdr)  # no Idempotency-Key on purpose
            p.status(r, 401, "unauthenticated", f"auth {h!r}")
    p.check(len(mock.log()) == 0, "unauthenticated requests reached a provider")


# ------------------------------------------------------------------ P-07 POST /dossiers validation, domains
def p07(p):
    fresh()
    t = svc.login()
    post = lambda body, k="__auto", raw=None: svc.req(  # noqa: E731
        "POST", "/dossiers", token=t, key=(key() if k == "__auto" else k), json_body=body, raw=raw)
    p.status(post({"domain": D1}, k=None), 400, "missing_idempotency_key", "no key")
    p.status(post({"domain": D1}, k=""), 400, "missing_idempotency_key", "empty key")
    p.status(post({"domain": D1}, k="k" * 256), 422, "validation_failed", "256 key")
    p.status(post(None, raw=b"{bad"), 400, "malformed_request", "bad json")
    p.status(post([D1]), 400, "malformed_request", "array body")
    p.status(post({}), 422, "validation_failed", "missing domain")
    p.status(post({"domain": None}), 400, "malformed_request", "null domain")  # wrong JSON type
    p.status(post({"domain": 42}), 400, "malformed_request", "int domain")
    bad = ["", "   ", "localhost", "http://acme.test", "acme.test/about", "https://acme.test/", "acme..test",
           "-acme.test", "acme-.test", "ac_me.test", "a" * 64 + ".test", ("a" * 63 + ".") * 4 + "test",
           "acme.test..", "www.", "acme .test", ".acme.test", "acme.test:8080", "exa mple.test", "ümlaut.test"]
    for d in bad:
        p.status(post({"domain": d}), 422, "validation_failed", f"domain {d!r}")
    p.check(len(mock.log()) == 0, "invalid requests reached a provider")
    # 63-char label and 253-char host are valid; a key of 255 is valid
    ok63 = "a" * 63 + ".test"
    r = post({"domain": ok63}, k="k" * 255)
    p.status(r, 202, msg="63-char label + 255 key")
    host253 = ".".join(["b" * 63, "c" * 63, "d" * 63, "e" * 56, "test"])
    p.check(len(host253) == 253, "probe bug")
    p.status(post({"domain": host253}), 202, msg="253-char host")
    p.status(post({"domain": host253[:-4] + "tests"}), 422, "validation_failed", "254-char host")
    # normalisation
    r = post({"domain": "  WWW.Quillmate.TEST. "})
    p.status(r, 202, msg="normalised create")
    b = r.json()
    p.check(b.get("domain") == "quillmate.test" and b.get("state") == "building" and b.get("dossier_id"), f"body {b}")
    r2 = post({"domain": "quillmate.test"})
    p.status(r2, 200, msg="existing dossier")
    p.check(r2.json().get("dossier_id") == b.get("dossier_id"), "different dossier for same normalised domain")
    r3 = post({"domain": "www.www.quillmate.test"})
    p.check(r3.status_code == 202 and r3.json().get("domain") == "www.quillmate.test", f"one www only: {r3.text[:200]}")
    r4 = svc.req("GET", "/dossiers/WWW.QUILLMATE.TEST.", token=t)
    p.check(r4.status_code == 200 and r4.json().get("domain") == "quillmate.test", f"path normalisation {r4.status_code}")
    p.status(svc.req("GET", "/dossiers/not_a_domain", token=t), 422, "validation_failed", "invalid path domain")
    svc.wait(t, "quillmate.test")


# ------------------------------------------------------------------ P-08 create then existing
def p08(p):
    fresh()
    t = svc.login()
    r = svc.create(t, D1)
    p.status(r, 202)
    b = r.json()
    p.check(set(b) == {"dossier_id", "domain", "state"} or set(b) >= {"dossier_id", "domain", "state"}, f"keys {b}")
    r2 = svc.create(t, D1)
    p.status(r2, 200, msg="second create while building")
    p.check(r2.json().get("state") in ("building", "ready", "failed"), f"state {r2.text}")
    d, _ = svc.wait(t, D1)
    n = len(mock.log())
    r3 = svc.create(t, D1)
    p.status(r3, 200, msg="create after ready")
    p.check(r3.json() == {"dossier_id": b["dossier_id"], "domain": D1, "state": d["state"]}, f"body {r3.text}")
    time.sleep(1)
    p.check(len(mock.log()) == n, "existing-dossier POST made provider calls")


# ------------------------------------------------------------------ P-09 idempotency
def p09(p):
    fresh(two_users())
    ta, tb = svc.login("ada@example.com"), svc.login("bob@example.com")
    k = "same-key-1"
    r1 = svc.req("POST", "/dossiers", token=ta, key=k, json_body={"domain": D1})
    p.status(r1, 202)
    svc.wait(ta, D1)
    n = len(mock.log())
    r2 = svc.req("POST", "/dossiers", token=ta, key=k, raw=b'  {"domain" :  "quillmate.test", "zzz": 1}')
    p.status(r2, 200, msg="replay with unknown field + whitespace")
    p.check(r2.json() == r1.json(), f"replay body {r2.text} != {r1.text}")
    time.sleep(0.5)
    p.check(len(mock.log()) == n, "replay made provider calls")
    p.status(svc.req("POST", "/dossiers", token=ta, key=k, json_body={"domain": D2}), 409, "idempotency_key_reuse", "different body")
    p.status(svc.req("POST", "/dossiers", token=ta, key=k, json_body={"domain": "Quillmate.test"}), 409,
             "idempotency_key_reuse", "case-different body")
    p.status(svc.req("POST", "/dossiers", token=ta, key=k, json_body={"domain": "not a domain"}), 409,
             "idempotency_key_reuse", "claimed key before validation")
    p.status(svc.req("POST", "/dossiers", token=ta, key=k, json_body={}), 409,
             "idempotency_key_reuse", "claimed key, missing domain")
    # per user
    r = svc.req("POST", "/dossiers", token=tb, key=k, json_body={"domain": D1})
    p.status(r, 200, msg="other user same key -> normal (existing dossier)")
    r = svc.req("POST", "/dossiers", token=tb, key=k, json_body={"domain": D2})
    p.status(r, 409, "idempotency_key_reuse", "bob reuse with other body")
    # different path, same key
    r = svc.req("POST", f"/dossiers/{D1}/refresh", token=ta, key=k)
    p.status(r, 202, msg="same key on refresh path is a first use")
    rf = r.json()
    p.check(rf.get("state") == "building" and rf.get("domain") == D1, f"refresh body {rf}")
    svc.wait(ta, D1)
    n = len(mock.log())
    r = svc.req("POST", f"/dossiers/{D1}/refresh", token=ta, key=k, json_body={"anything": 1})
    p.status(r, 200, msg="refresh replay, body ignored")
    p.check(r.json() == rf, f"refresh replay body {r.text}")
    time.sleep(0.5)
    p.check(len(mock.log()) == n, "refresh replay made provider calls")
    # path variant: same key on /dossiers/QUILLMATE.test/refresh is a different request
    r = svc.req("POST", "/dossiers/QUILLMATE.test/refresh", token=ta, key=k)
    p.status(r, 202, msg="case-different path is a new request")
    svc.wait(ta, D1)
    # 4xx then reuse
    k2 = "fail-first"
    p.status(svc.req("POST", "/dossiers", token=ta, key=k2, json_body={"domain": "bad domain"}), 422, "validation_failed")
    p.status(svc.req("POST", "/dossiers", token=ta, key=k2, json_body={"domain": D2}), 202, msg="key reusable after 4xx")
    k3 = "fail-404"
    p.status(svc.req("POST", "/dossiers/none-such.test/refresh", token=ta, key=k3), 404, "not_found")
    p.status(svc.req("POST", "/dossiers", token=ta, key=k3, json_body={"domain": D3}), 202, msg="key reusable after 404")
    # replay of the original 202 after the dossier changed still returns the original body
    r = svc.req("POST", "/dossiers", token=ta, key=k, json_body={"domain": D1})
    p.check(r.status_code == 200 and r.json() == r1.json(), f"late replay {r.status_code} {r.text}")
    # missing key with refresh
    p.status(svc.req("POST", f"/dossiers/{D1}/refresh", token=ta), 400, "missing_idempotency_key")
    p.status(svc.req("POST", f"/dossiers/{D1}/refresh", token=ta, key="r" * 256), 422, "validation_failed")
    svc.wait(ta, D2)
    svc.wait(ta, D3)


# ------------------------------------------------------------------ P-10 concurrent identical key
def p10(p):
    fresh()
    t = svc.login()
    k = key()

    def go(_):
        return Svc().req("POST", "/dossiers", token=t, key=k, json_body={"domain": D1})
    with cf.ThreadPoolExecutor(12) as ex:
        rs = list(ex.map(go, range(12)))
    codes = sorted(r.status_code for r in rs)
    p.check(codes.count(202) == 1 and codes.count(200) == 11, f"codes {codes}")
    bodies = {json.dumps(r.json(), sort_keys=True) for r in rs if r.status_code in (200, 202)}
    p.check(len(bodies) == 1, f"bodies differ {bodies}")
    svc.wait(t, D1)
    time.sleep(0.5)
    _, issues = build_checks(mock.log(), D1)
    p.check(not issues, f"one build expected: {issues}")


# ------------------------------------------------------------------ P-11 concurrent same domain, distinct keys
def p11(p):
    fresh()
    t = svc.login()

    def go(i):
        return Svc().req("POST", "/dossiers", token=t, key=f"k{i}", json_body={"domain": "WWW.mosaic-freight.test" if i % 2 else D2})
    with cf.ThreadPoolExecutor(20) as ex:
        rs = list(ex.map(go, range(20)))
    codes = sorted(r.status_code for r in rs)
    p.check(codes.count(202) == 1 and codes.count(200) == 19, f"codes {codes}")
    ids = {r.json().get("dossier_id") for r in rs if r.status_code in (200, 202)}
    p.check(len(ids) == 1, f"dossier ids {ids}")
    svc.wait(t, D2)
    time.sleep(0.5)
    _, issues = build_checks(mock.log(), D2)
    p.check(not issues, f"one build expected: {issues}")
    r = svc.req("GET", "/dossiers", token=t)
    p.check(len(r.json()["dossiers"]) == 1, f"list {r.text[:300]}")


# ------------------------------------------------------------------ P-12 GET dossier shape
def p12(p):
    fresh()
    t = svc.login()
    p.status(svc.req("GET", "/dossiers/none-such.test", token=t), 404, "not_found")
    mock.fault("nimble", ["search", "extract", "research"], "delay", 3)
    svc.create(t, D1)
    r = svc.req("GET", f"/dossiers/{D1}", token=t)
    p.status(r, 200)
    d = r.json()
    p.check(d.get("state") == "building", f"state {d.get('state')}")
    p.check(d.get("researched_at") is None, "researched_at before ready")
    p.check(set((d.get("fields") or {})) == set(FIELDS), f"fields {list(d.get('fields') or {})}")
    for f in FIELDS:
        p.check(d["fields"][f] == {"value": None, "status": "unknown", "citations": []}, f"{f} before ready: {d['fields'][f]}")
    p.check(isinstance(d.get("spent_units"), int), f"spent_units {d.get('spent_units')!r}")
    p.check(isinstance(d.get("dossier_id"), str) and len(d["dossier_id"]) <= 64, "dossier_id")
    mock.fault("nimble", ["search", "extract", "research"], "none")
    d, wall = svc.wait(t, D1)
    p.check(d["state"] == "ready", f"final {d['state']}")
    p.note(f"build under 3 s delay ended after {wall:.1f}s")


# ------------------------------------------------------------------ P-13 refresh
def p13(p):
    fresh()
    t = svc.login()
    p.status(svc.req("POST", "/dossiers/none-such.test/refresh", token=t, key=key()), 404, "not_found")
    p.status(svc.req("POST", "/dossiers/bad_domain/refresh", token=t, key=key()), 422, "validation_failed")
    svc.create(t, D1)
    d1, _ = svc.wait(t, D1)
    s1 = d1["spent_units"]
    log1 = len(mock.log())
    mock.fault("nimble", ["search", "extract", "research"], "delay", 2)
    svc.req("POST", "/_test/clock", json_body={"now": "2026-03-02T09:00:00+00:00"})
    r = svc.req("POST", f"/dossiers/{D1}/refresh", token=t, key=key())
    p.status(r, 202)
    b = r.json()
    p.check(b == {"dossier_id": d1["dossier_id"], "domain": D1, "state": "building"}, f"refresh body {b}")
    r2 = svc.req("POST", f"/dossiers/{D1}/refresh", token=t, key=key())
    p.status(r2, 202, msg="refresh while building")
    p.check(r2.json() == b, f"second refresh body {r2.text}")
    g = svc.req("GET", f"/dossiers/{D1}", token=t).json()
    p.check(g["state"] == "building", "state during refresh")
    p.check(g["fields"] == d1["fields"] and g["researched_at"] == d1["researched_at"], "fields changed during refresh")
    mock.fault("nimble", ["search", "extract", "research"], "none")
    d2, _ = svc.wait(t, D1)
    time.sleep(0.5)
    calls = mock.log()[log1:]
    cost, issues = build_checks(calls, D1)
    p.check(not issues, f"refresh during build started a second build or broke rules: {issues}")
    p.check(d2["spent_units"] == s1 + cost, f"spent_units {d2['spent_units']} != {s1}+{cost}")
    p.check(cost > 0, "refresh made no provider calls")
    p.check(d2["researched_at"] == "2026-03-02T09:00:00+00:00", f"researched_at {d2['researched_at']}")


# ------------------------------------------------------------------ P-14 list
def p14(p):
    fresh()
    t = svc.login()
    doms = [D3, D1, D2, "ashgrove-solar.test"]
    for d in doms:
        svc.create(t, d)
    for d in doms:
        svc.wait(t, d)
    n = len(mock.log())
    L = lambda qs: svc.req("GET", "/dossiers" + qs, token=t)  # noqa: E731
    r = L("")
    p.status(r, 200)
    items = r.json()["dossiers"]
    p.check([i["domain"] for i in items] == sorted(doms), f"order {[i['domain'] for i in items]}")
    p.check(r.json().get("has_more") is False, "has_more")
    for i in items:
        p.check(set(i) >= {"dossier_id", "domain", "state", "legal_name", "researched_at", "spent_units"}, f"item keys {sorted(i)}")
        g = svc.req("GET", f"/dossiers/{i['domain']}", token=t).json()
        p.check(i["legal_name"] == g["fields"]["legal_name"]["value"], f"legal_name {i['legal_name']!r}")
        p.check(i["spent_units"] == g["spent_units"] and i["researched_at"] == g["researched_at"], "list/get mismatch")
    r = L("?limit=2&offset=1")
    p.check([i["domain"] for i in r.json()["dossiers"]] == sorted(doms)[1:3] and r.json()["has_more"] is True, f"page {r.text[:300]}")
    r = L("?limit=2&offset=2")
    p.check(r.json()["has_more"] is False and len(r.json()["dossiers"]) == 2, f"last page {r.text[:200]}")
    r = L("?offset=10")
    p.check(r.json() == {"dossiers": [], "has_more": False} or (r.json()["dossiers"] == [] and r.json()["has_more"] is False), "offset past end")
    r = L("?q=QUILL")
    p.check([i["domain"] for i in r.json()["dossiers"]] == [D1], f"q domain {r.text[:200]}")
    r = L("?q=")
    p.check(len(r.json()["dossiers"]) == 4, "empty q")
    r = L("?q=.test&unknown=1")
    p.check(len(r.json()["dossiers"]) == 4, "q .test + unknown param")
    # q on legal_name (only if a legal_name is known)
    names = [i["legal_name"] for i in items if i["legal_name"]]
    if names:
        frag = names[0].split()[-1].lower()  # the legal-form part, e.g. "ltd"
        r = L(f"?q={frag}")
        exp = sorted(i["domain"] for i in items if (i["legal_name"] and frag in i["legal_name"].lower()) or frag in i["domain"])
        p.check(sorted(i["domain"] for i in r.json()["dossiers"]) == exp, f"q legal_name {frag}: {r.text[:300]}")
    for qs in ["?limit=0", "?limit=201", "?limit=-1", "?limit=1e9", "?limit=4.0", "?limit=+4", "?limit=", "?limit=abc",
               "?offset=-1", "?offset=1.0", "?offset=", "?offset=x", "?limit=%204"]:
        p.status(L(qs), 422, "validation_failed", qs)
    p.status(L("?limit=200"), 200, msg="limit 200")
    p.status(L("?limit=1&offset=0"), 200)
    p.status(L("?limit=007"), 200, msg="leading zeros are digits")
    time.sleep(0.3)
    p.check(len(mock.log()) == n, "list made provider calls")


# ------------------------------------------------------------------ P-15 reset mid-build
def p15(p):
    fresh()
    t = svc.login()
    mock.fault("nimble", ["search", "extract", "research"], "delay", 4)
    svc.create(t, D1)
    time.sleep(0.5)
    svc.reset(fixture(now="2026-05-01T00:00:00+00:00"))
    mock.fault("nimble", ["search", "extract", "research"], "none")
    t = svc.login()
    p.status(svc.req("GET", f"/dossiers/{D1}", token=t), 404, "not_found", "after reset")
    # new build of the same domain in the new generation
    svc.create(t, D1)
    d, _ = svc.wait(t, D1)
    time.sleep(16)  # let the old delayed build finish everything it had in flight
    g = svc.req("GET", f"/dossiers/{D1}", token=t).json()
    p.check(g == d, f"stale build changed post-reset dossier:\n{json.dumps(d)[:300]}\n{json.dumps(g)[:300]}")
    r = svc.req("GET", "/dossiers", token=t).json()
    p.check(len(r["dossiers"]) == 1, "extra dossiers after reset")
    # spent_units of the new dossier counts only its own build
    log = mock.log()
    p.note(f"log entries {len(log)}; new dossier spent {g.get('spent_units')}")


# ------------------------------------------------------------------ P-16 export / import
def p16(p):
    fresh(two_users(), now="2026-03-01T09:00:00+00:00")
    ta = svc.login("ada@example.com")
    r = svc.req("POST", "/auth/signup", json_body={"email": "carol@example.com", "password": "carol-pass", "display_name": "Carol"})
    tc = r.json()["token"]
    r1 = svc.req("POST", "/dossiers", token=ta, key="exp-k1", json_body={"domain": D1})
    p.status(r1, 202)
    svc.wait(ta, D1)
    rr = svc.req("POST", f"/dossiers/{D1}/refresh", token=tc, key="exp-k2")
    svc.wait(ta, D1)
    p.status(svc.req("POST", "/dossiers", token=ta, key="exp-fail", json_body={"domain": "bad domain"}), 422)
    svc.req("POST", "/_test/clock", json_body={"now": "2026-03-05T00:00:00+00:00"})
    before = svc.req("GET", f"/dossiers/{D1}", token=ta).json()
    n = len(mock.log())
    t0 = time.monotonic()
    e = svc.req("GET", "/_test/export")
    p.check(time.monotonic() - t0 < 10, "export slow")
    p.status(e, 200)
    E = e.json()
    p.check(E.get("track") == "dossier" and E.get("format_version") == 1 and isinstance(E.get("state"), dict),
            f"export envelope {str(E)[:200]}")
    raw = json.dumps(E)
    p.check("correct horse" not in raw and "carol-pass" not in raw, "plaintext password in export")
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-03-05T00:00:00+00:00"}), 204,
             msg="clock unchanged by export")
    # later source writes do not change the held export (re-export differs, held one does not)
    svc.create(ta, D2)
    svc.wait(ta, D2)
    # destination: reset to a different fixture, then import
    svc.reset(fixture([{"id": "u_new", "email": "new@example.com", "password": "new-password", "display_name": "N"}],
                      now="2026-02-01T00:00:00+00:00"))
    t0 = time.monotonic()
    r = svc.req("POST", "/_test/import", json_body=E)
    p.check(time.monotonic() - t0 < 10, "import slow")
    p.status(r, 204, msg="import")
    # tokens, logins, users
    p.status(svc.req("GET", "/dossiers", token=ta), 200, msg="ada token after import")
    p.status(svc.req("GET", "/dossiers", token=tc), 200, msg="carol token after import")
    p.status(svc.req("POST", "/auth/login", json_body={"email": "carol@example.com", "password": "carol-pass"}), 200, msg="carol login")
    p.status(svc.req("POST", "/auth/login", json_body={"email": "new@example.com", "password": "new-password"}), 401,
             "unauthenticated", "previous destination user")
    after = svc.req("GET", f"/dossiers/{D1}", token=ta).json()
    p.check(after == before, f"dossier changed by round trip:\n{json.dumps(before)[:400]}\n{json.dumps(after)[:400]}")
    p.status(svc.req("GET", f"/dossiers/{D2}", token=ta), 404, "not_found", "post-export dossier present")
    # replays
    r = svc.req("POST", "/dossiers", token=ta, key="exp-k1", json_body={"domain": D1})
    p.check(r.status_code == 200 and r.json() == r1.json(), f"replay after import {r.status_code} {r.text}")
    r = svc.req("POST", f"/dossiers/{D1}/refresh", token=tc, key="exp-k2")
    p.check(r.status_code == 200 and r.json() == rr.json(), f"refresh replay after import {r.status_code} {r.text}")
    p.status(svc.req("POST", "/dossiers", token=ta, key="exp-k1", json_body={"domain": D2}), 409, "idempotency_key_reuse")
    # clock: import did not move it (reset set 2026-02-01, the source was at 2026-03-05)
    p.status(svc.req("POST", "/_test/clock", json_body={"now": "2026-02-01T00:00:00+00:00"}), 204,
             msg="clock unchanged by import (equal to reset now)")
    # import made no provider call
    m0 = len(mock.log())
    r = svc.req("POST", "/_test/import", json_body=E)
    p.status(r, 204, msg="repeat import")
    time.sleep(0.5)
    p.check(len(mock.log()) == m0, "import made provider calls")
    lst = svc.req("GET", "/dossiers", token=ta).json()["dossiers"]
    p.check([i["domain"] for i in lst] == [D1], f"repeat import duplicated: {lst}")
    # failed key reusable
    p.status(svc.req("POST", "/dossiers", token=ta, key="exp-fail", json_body={"domain": D3}), 202, msg="failed key reusable after import")
    svc.wait(ta, D3)
    # invalid imports change nothing
    for body, code in [(b"{nope", 400), (b"[]", 400), (b"{}", 422), (b'{"track":"dossier","format_version":1}', 422)]:
        p.status(svc.req("POST", "/_test/import", raw=body), code, "malformed_request" if code == 400 else "validation_failed", f"import {body[:40]!r}")
    for mut in [{"track": "other"}, {"format_version": 2}, {"format_version": "1"}, {"state": "garbage"}, {"state": 7}, {"state": None}]:
        bad = dict(E)
        bad.update(mut)
        r = svc.req("POST", "/_test/import", json_body=bad)
        lax = mut in ({"format_version": "1"}, {"state": None})
        p.check((r.status_code in (400, 422) if lax else r.status_code == 422) and err_envelope(r),
                f"import {mut} -> {r.status_code} {r.text[:120]}")
    p.status(svc.req("GET", f"/dossiers/{D3}", token=ta), 200, msg="state survived invalid imports")
    # reset clears imported state
    svc.reset(fixture())
    p.status(svc.req("GET", "/dossiers", token=ta), 401, "unauthenticated", "imported token after reset")


def p16b(p):
    """Export taken mid-build (first build): import gives failed with every field unknown."""
    fresh()
    t = svc.login()
    mock.fault("nimble", ["search", "extract", "research"], "delay", 4)
    svc.create(t, D1)
    time.sleep(0.5)
    E = svc.req("GET", "/_test/export").json()
    mock.fault("nimble", ["search", "extract", "research"], "none")
    svc.reset(fixture())
    p.status(svc.req("POST", "/_test/import", json_body=E), 204)
    t2 = t
    g = svc.req("GET", f"/dossiers/{D1}", token=t2)
    p.status(g, 200, msg="mid-build dossier after import")
    d = g.json()
    p.check(d.get("state") == "failed", f"state {d.get('state')} (want failed)")
    p.check(all(d["fields"][f] == {"value": None, "status": "unknown", "citations": []} for f in FIELDS), "fields not unknown")
    p.check(d.get("researched_at") is None, "researched_at")
    time.sleep(16)
    g2 = svc.req("GET", f"/dossiers/{D1}", token=t2).json()
    p.check(g2 == d, "pre-import build wrote after import")
    # refresh of the imported failed dossier works
    r = svc.req("POST", f"/dossiers/{D1}/refresh", token=t2, key=key())
    p.status(r, 202, msg="refresh imported failed dossier")
    d3, _ = svc.wait(t2, D1)
    p.check(d3["state"] == "ready", f"after refresh {d3['state']}")

    # export mid-refresh: last completed build kept
    mock.fault("nimble", ["search", "extract", "research"], "delay", 4)
    svc.req("POST", f"/dossiers/{D1}/refresh", token=t2, key=key())
    time.sleep(0.3)
    E2 = svc.req("GET", "/_test/export").json()
    mock.fault("nimble", ["search", "extract", "research"], "none")
    svc.reset(fixture())
    svc.req("POST", "/_test/import", json_body=E2)
    d4 = svc.req("GET", f"/dossiers/{D1}", token=t2).json()
    p.check(d4["state"] == "ready" and d4["fields"] == d3["fields"] and d4["researched_at"] == d3["researched_at"],
            f"mid-refresh export: {d4['state']} {d4['researched_at']}")
    time.sleep(16)


# ------------------------------------------------------------------ P-17 provider faults
def p17(p):
    fresh()
    t = svc.login()
    all3 = ["search", "extract", "research"]
    # a) every call errors -> failed, no 5xx, nothing spent
    mock.fault("nimble", all3, "error")
    svc.create(t, D1)
    d, wall = svc.wait(t, D1, timeout=60)
    p.check(d["state"] == "failed", f"all-error build state {d['state']}")
    p.check(d["researched_at"] is None and all(d["fields"][f]["status"] == "unknown" for f in FIELDS), "failed build fields")
    p.check(d["spent_units"] == 0, f"refused calls cost {d['spent_units']}")
    p.note(f"all-error build ended after {wall:.1f}s")
    # b) recover
    mock.fault("nimble", all3, "none")
    svc.req("POST", f"/dossiers/{D1}/refresh", token=t, key=key())
    good, _ = svc.wait(t, D1)
    p.check(good["state"] == "ready", f"recovery {good['state']}")
    # c) failed refresh keeps fields and researched_at
    mock.fault("nimble", all3, "error")
    svc.req("POST", "/_test/clock", json_body={"now": "2026-03-09T00:00:00+00:00"})
    svc.req("POST", f"/dossiers/{D1}/refresh", token=t, key=key())
    d, _ = svc.wait(t, D1, timeout=60)
    p.check(d["state"] == "failed", f"failed refresh state {d['state']}")
    p.check(d["fields"] == good["fields"] and d["researched_at"] == good["researched_at"], "failed refresh changed fields")
    p.check(d["spent_units"] == good["spent_units"], "refusals were charged")
    mock.fault("nimble", all3, "none")
    # d) delay 2 s on everything: build ends within 10 s
    mock.reset(0)
    mock.fault("nimble", all3, "delay", 2)
    svc.create(t, D2)
    t0 = time.monotonic()
    d, wall = svc.wait(t, D2, timeout=60)
    p.check(d["state"] == "ready", f"delay build {d['state']}")
    p.check(wall <= 10, f"build under 2 s delay took {wall:.1f}s (> 10 s)")
    p.note(f"2 s delay build {wall:.1f}s, {d['spent_units']} units")
    mock.fault("nimble", all3, "none")
    # e) rate_limit on search: 429 x3 then normal
    mock.reset(0)
    mock.fault("nimble", ["search"], "rate_limit")
    svc.create(t, D3)
    d, wall = svc.wait(t, D3, timeout=60)
    p.check(d["state"] == "ready", f"rate_limit build {d['state']}")
    _, issues = build_checks(mock.log(), D3)
    p.check(not issues, f"rate_limit build: {issues}")
    p.check(wall <= 10, f"rate_limit build took {wall:.1f}s")
    p.note(f"rate_limit search build {wall:.1f}s")
    mock.fault("nimble", ["search"], "none")
    # f) throttle all methods
    mock.reset(0)
    mock.fault("nimble", all3, "throttle")
    svc.create(t, "ashgrove-solar.test")
    d, wall = svc.wait(t, "ashgrove-solar.test", timeout=60)
    p.check(d["state"] == "ready", f"throttle build {d['state']}")
    _, issues = build_checks(mock.log(), "ashgrove-solar.test")
    p.check(not issues, f"throttle build: {issues}")
    p.check(wall <= 10, f"throttle build took {wall:.1f}s")
    p.note(f"throttle build {wall:.1f}s")
    mock.reset(0)
    # g) weather on, several builds
    mock.weather(True)
    for dom in ["corvid-security.test", "larkspur-health.test", "tidemark-energy.test"]:
        svc.create(t, dom)
        d, wall = svc.wait(t, dom, timeout=60)
        p.check(d["state"] == "ready", f"weather build {dom} {d['state']}")
        p.check(wall <= 10, f"weather build {dom} {wall:.1f}s")
    mock.reset(0)
    # h) research errors only: still ready
    mock.fault("nimble", ["research"], "error")
    svc.create(t, "pemberton-analytics.test")
    d, _ = svc.wait(t, "pemberton-analytics.test", timeout=60)
    p.check(d["state"] == "ready", f"research-error build {d['state']}")
    mock.reset(0)
    # j) D-30: permanent rate_limit on every method; calls answer within 1 s, so the build ends within 10 s
    mock.fault("nimble", all3, "rate_limit")
    svc.create(t, "brightwater-labs.test")
    d, wall = svc.wait(t, "brightwater-labs.test", timeout=60)
    p.check(wall <= 10, f"rate_limit-all build took {wall:.1f}s (> 10 s, D-30)")
    p.check(d["state"] in ("ready", "failed"), f"rate_limit-all state {d['state']}")
    p.note(f"rate_limit all-methods build {wall:.1f}s state {d['state']}")
    mock.reset(0)
    # k) D-30: permanent 500 on every method; ends within 10 s, failed
    mock.fault("nimble", all3, "error")
    svc.create(t, "halvorsen-robotics.test")
    d, wall = svc.wait(t, "halvorsen-robotics.test", timeout=60)
    p.check(wall <= 10, f"error-all build took {wall:.1f}s (> 10 s, D-30)")
    p.check(d["state"] == "failed", f"error-all state {d['state']}")
    p.note(f"error all-methods build {wall:.1f}s")
    mock.reset(0)
    # i) search errors only: the service must not 5xx; state is ready or failed by its calls
    mock.fault("nimble", ["search"], "error")
    svc.create(t, "ferncliff-foods.test")
    d, _ = svc.wait(t, "ferncliff-foods.test", timeout=60)
    p.note(f"search-error build state {d['state']}")
    mock.reset(0)


# ------------------------------------------------------------------ P-19 load
def p19(p):
    users = [{"id": f"l{i}", "email": f"l{i}@example.com", "password": "load-password", "display_name": f"L{i}"}
             for i in range(20)]
    fresh(users)
    t = svc.login("l0@example.com", "load-password")
    svc.create(t, D1)
    svc.wait(t, D1)
    doms = ["ashgrove-solar.test", "brightwater-labs.test", "corvid-security.test", "ferncliff-foods.test",
            "halvorsen-robotics.test", "larkspur-health.test", "mosaic-freight.test", "ostrava-mobility.test",
            "pemberton-analytics.test", "tidemark-energy.test"]
    jobs = ([("login", i) for i in range(20)] + [("list", i) for i in range(10)] + [("get", i) for i in range(10)]
            + [("post", i) for i in range(10)])

    def run(job):
        c = Svc(timeout=10)
        kind, i = job
        t0 = time.monotonic()
        if kind == "login":
            r = c.req("POST", "/auth/login", json_body={"email": f"l{i}@example.com", "password": "load-password"})
        elif kind == "list":
            r = c.req("GET", "/dossiers?q=a", token=t)
        elif kind == "get":
            r = c.req("GET", f"/dossiers/{D1}", token=t)
        else:
            r = c.req("POST", "/dossiers", token=t, key=key(), json_body={"domain": doms[i]})
        return kind, r.status_code, time.monotonic() - t0
    barrier_jobs = jobs
    with cf.ThreadPoolExecutor(50) as ex:
        res = list(ex.map(run, barrier_jobs))
    worst = max(x[2] for x in res)
    bad = [x for x in res if x[1] >= 500 or x[1] not in (200, 202)]
    p.check(not bad, f"bad statuses {bad[:5]}")
    p.check(worst < 5, f"slowest request {worst:.2f}s")
    p.note(f"50 concurrent: slowest {worst:.2f}s; by kind " +
           ", ".join(f"{k} {max(x[2] for x in res if x[0] == k):.2f}s" for k in ("login", "list", "get", "post")))
    for d in doms:
        dd, _ = svc.wait(t, d, timeout=120)
        p.check(dd["state"] == "ready", f"{d} {dd['state']}")
    for d in doms:
        g = svc.req("GET", f"/dossiers/{d}", token=t).json()
        p.check(g["spent_units"] <= 80, f"{d} spent {g['spent_units']} > 80")


# ------------------------------------------------------------------ P-20/27/28 conventions
def p20(p):
    fresh(now="2026-03-01T09:00:00-05:00")
    t = svc.login()
    svc.create(t, D3)
    d, _ = svc.wait(t, D3)
    ra = d["researched_at"]
    p.check(isinstance(ra, str) and RFC3339.match(ra), f"timestamp {ra!r} not RFC 3339 with offset")
    p.check(ra == "2026-03-01T09:00:00-05:00", f"timestamp {ra!r} (D-8: offset of last clock now)")
    r = svc.req("GET", f"/dossiers/{D3}", token=t)
    ct = r.headers.get("content-type", "")
    p.check(ct.replace(" ", "").lower() == "application/json;charset=utf-8", f"content-type {ct!r}")
    r = svc.req("GET", "/nope")
    p.check(r.headers.get("content-type", "").startswith("application/json"), f"404 content-type {r.headers.get('content-type')}")
    r = svc.req("GET", f"/dossiers/{D3}?foo=bar&limit=abc", token=t)
    p.status(r, 200, msg="unknown query params on GET")


# ------------------------------------------------------------------ P-21 failed first build
def p21(p):
    fresh()
    t = svc.login()
    mock.fault("nimble", ["search", "extract", "research"], "error")
    r = svc.create(t, D2)
    p.status(r, 202)
    d, _ = svc.wait(t, D2, timeout=60)
    p.check(d["state"] == "failed" and d["researched_at"] is None, f"{d['state']} {d['researched_at']}")
    lst = svc.req("GET", "/dossiers", token=t).json()["dossiers"]
    p.check(lst and lst[0]["state"] == "failed" and lst[0]["legal_name"] is None, f"list {lst}")
    r = svc.create(t, D2)
    p.check(r.status_code == 200 and r.json()["state"] == "failed", f"POST existing failed {r.status_code} {r.text}")
    mock.reset(0)


# ------------------------------------------------------------------ P-22 no provider calls on reads
def p22(p):
    fresh(two_users())
    t = svc.login("ada@example.com")
    svc.create(t, D1)
    svc.wait(t, D1)
    time.sleep(0.5)
    n = len(mock.log())
    svc.req("GET", "/health")
    svc.req("GET", f"/dossiers/{D1}", token=t)
    svc.req("GET", "/dossiers", token=t)
    svc.req("GET", "/dossiers?q=quill", token=t)
    svc.req("POST", "/auth/login", json_body={"email": "ada@example.com", "password": "correct horse"})
    svc.req("POST", "/auth/signup", json_body={"email": "q@example.com", "password": "12345678", "display_name": "Q"})
    svc.req("POST", "/_test/clock", json_body={"now": "2026-03-01T10:00:00+00:00"})
    E = svc.req("GET", "/_test/export").json()
    svc.req("POST", "/_test/import", json_body=E)
    svc.create(t, D1)  # existing: no build
    time.sleep(1)
    p.check(len(mock.log()) == n, f"{len(mock.log()) - n} provider calls on non-build requests")


PROBES = {"P-01": p01, "P-02": p02, "P-03": p03, "P-04": p04, "P-05": p05, "P-06": p06, "P-07": p07, "P-08": p08,
          "P-09": p09, "P-10": p10, "P-11": p11, "P-12": p12, "P-13": p13, "P-14": p14, "P-15": p15, "P-16": p16,
          "P-16b": p16b, "P-17": p17, "P-19": p19, "P-20": p20, "P-21": p21, "P-22": p22}


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    want = sys.argv[2:] or list(PROBES)
    results = {}
    for pid in want:
        p = Probe(pid)
        t0 = time.monotonic()
        try:
            PROBES[pid](p)
        except Exception as e:  # a crashed probe is a failure with its traceback
            p.fails.append(f"probe crashed: {e!r}\n{traceback.format_exc()[-1500:]}")
        mock.reset(0)
        dt = time.monotonic() - t0
        results[pid] = {"pass": not p.fails, "fails": p.fails, "notes": p.notes, "seconds": round(dt, 1)}
        print(f"{pid:6} {'PASS' if not p.fails else 'FAIL'} ({dt:.0f}s) {' | '.join(p.notes)}")
        for f in p.fails:
            print(f"    - {f}")
    results["_5xx"] = FIVEXX
    print(f"5xx responses seen: {len(FIVEXX)}")
    for x in FIVEXX:
        print(f"    - {x}")
    dump(os.path.join(out, "probes.json"), results)


if __name__ == "__main__":
    main()
