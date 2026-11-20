"""Reviewer's stage-3 restart probes (ledger T-90..T-96): abrupt stop with `docker kill -s KILL`
and `docker start` of the same container (same filesystem), then every Restarts guarantee.

Preconditions: env.sh up <stage-3 dir> (any corpus; the probe corpus is mounted by probes3.run_pc).
Usage: restart3.py <out-dir> [K-01 K-02 K-03 K-04]
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probes3 as P  # noqa: E402
from probes3 import DOMS, EPOCHS, USERS, Res, T, _reads, clock, epoch, get, k, q  # noqa: E402
from client import Mock, Svc, dump, fixture  # noqa: E402

ENV = P.ENV
CONTAINER = "dossier-dark-factory-reviewer-svc"


def kill():
    subprocess.run(["docker", "kill", "-s", "KILL", CONTAINER], check=True, stdout=subprocess.DEVNULL)


def start():
    t0 = time.monotonic()
    subprocess.run(["sh", ENV, "start"], check=True, stdout=subprocess.DEVNULL)
    return time.monotonic() - t0


def k01(r: Res, out):
    """Rich state (probe corpus, 7 builds per dossier, feed), a set clock, a completed idempotent
    request; kill -9; start; every read identical; replay; clock; seq continues."""
    svc, mock = Svc(), Mock()
    token, snaps = P.run_pc(svc, mock)
    t2 = Svc().login("two@example.com")
    # a completed idempotent request (a refresh in the current epoch: same values, no feed entry)
    key = k()
    rr = svc.req("POST", "/dossiers/chronos-kilns.test/refresh", token=token, key=key)
    first = (rr.status_code, rr.json())
    svc.wait(token, "chronos-kilns.test")
    clock(svc, P.shift(T(6), 4321.5))
    times = [T(e) for e in EPOCHS]
    before = _reads(svc, token, DOMS, times)
    st, v = get(svc, token, "/dossiers/chronos-kilns.test/values?true_at=2024-01-01")
    clock_before = v.get("as_of") if isinstance(v, dict) else None
    kill()
    secs = start()
    r.check("K-01 service healthy again after kill -9 and start", True, f"{secs:.1f} s")
    for email in ("rev@example.com", "two@example.com"):
        rr = svc.req("POST", "/auth/login", json_body={"email": email, "password": "correct horse"})
        r.check(f"K-01 {email} signs in with its password", rr.status_code == 200, rr.status_code)
    for name, tok in (("first token", token), ("second user's token", t2)):
        r.check(f"K-01 {name} still valid", svc.req("GET", "/dossiers", token=tok).status_code == 200)
    after = _reads(svc, token, DOMS, times)
    diff = [kk for kk in before if before[kk] != after[kk]]
    r.check("K-01 every read identical (list, GET with and without as_of, /values, /history, /changes)", not diff,
            {kk: (str(before[kk])[:160], str(after[kk])[:160]) for kk in diff[:4]})
    st, v = get(svc, token, "/dossiers/chronos-kilns.test/values?true_at=2024-01-01")
    r.check("K-01 clock reads the time it read before the stop", st == 200 and v.get("as_of") == clock_before,
            (clock_before, v.get("as_of") if isinstance(v, dict) else v))
    n0 = len(mock.log())
    rr = svc.req("POST", "/dossiers/chronos-kilns.test/refresh", token=token, key=key)
    time.sleep(0.5)
    r.check("K-01 completed idempotent request replays its response, no new build", rr.status_code == 200 and rr.json() == first[1]  # stage-1 §7: replay 200, identical body
            and len(mock.log()) == n0, (rr.status_code, rr.text[:200]))
    maxseq = max(c["seq"] for c in before["feed"][1]["changes"])
    epoch(mock, 5)
    P.build(svc, token, "chronos-kilns.test", False)
    st, f = get(svc, token, f"/changes?since={maxseq}")
    r.check("K-01 entry added after the restart has a larger seq", st == 200 and f["changes"]
            and min(c["seq"] for c in f["changes"]) > maxseq, (st, f))
    dump(os.path.join(out, "k01-before.json"), before)


def k03(r: Res, out):
    """Acknowledged writes survive a kill right after the response (D-71)."""
    svc, mock = Svc(), Mock()
    P.mock_corpus(P.PC)
    mock.reset(0)
    svc.reset(fixture(USERS, now=T(0)))
    kill(); start()
    r.check("K-03 reset survives a kill (fixture user signs in)", svc.req(
        "POST", "/auth/login", json_body={"email": "rev@example.com", "password": "correct horse"}).status_code == 200)
    rr = svc.req("POST", "/auth/signup", json_body={"email": "new@example.com", "password": "another horse",
                                                    "display_name": "New"})
    kill(); start()
    rr2 = svc.req("POST", "/auth/login", json_body={"email": "new@example.com", "password": "another horse"})
    r.check("K-03 signup acknowledged then kill: account signs in", rr.status_code in (200, 201) and rr2.status_code == 200,
            (rr.status_code, rr2.status_code))
    token = rr2.json().get("token") if rr2.status_code == 200 else None
    kill(); start()
    r.check("K-03 login token acknowledged then kill: still valid",
            token is not None and svc.req("GET", "/dossiers", token=token).status_code == 200)
    clock(svc, T(3))
    kill(); start()
    # the clock is visible as the default as_of of /values once a dossier exists; build one first
    P.build(svc, token, "chronos-kilns.test", True)
    st, v = get(svc, token, "/dossiers/chronos-kilns.test")
    r.check("K-03 clock set then kill: next build's time is the set clock", v.get("researched_at") == T(3), v.get("researched_at"))
    # research acceptance then kill during the build: dossier exists, replay gives the original 202,
    # the interrupted build is closed failed (K-04 checks the details)
    mock.fault("nimble", ["search"], "delay", 5)
    mock.fault("kernel", ["session"], "delay", 5)
    key = k()
    rr = svc.req("POST", "/dossiers", token=token, key=key, json_body={"domain": "boardroom-ink.test"})
    kill()
    mock.fault("nimble", ["search"], "none")
    mock.fault("kernel", ["session"], "none")
    start()
    st, d = get(svc, token, "/dossiers/boardroom-ink.test")
    r.check("K-03 research accepted then kill: the dossier exists and is not stuck building",
            rr.status_code == 202 and st == 200 and d.get("state") in ("failed", "ready"), (rr.status_code, st, d.get("state") if isinstance(d, dict) else d))
    rr2 = svc.req("POST", "/dossiers", token=token, key=key, json_body={"domain": "boardroom-ink.test"})
    r.check("K-03 replay of the accepted research after the restart answers the original response",
            rr2.status_code == 200 and rr2.json() == rr.json(), (rr2.status_code, rr2.text[:200]))
    exp = svc.req("GET", "/_test/export").json()
    svc.reset(fixture(USERS, now=T(0)))
    rr = svc.req("POST", "/_test/import", json_body=exp)
    kill(); start()
    st, d = get(svc, token, "/dossiers/chronos-kilns.test")
    r.check("K-03 import acknowledged then kill: imported state present", rr.status_code == 204 and st == 200, (rr.status_code, st))


def k04(r: Res, out):
    """Kill mid-build: closed as failed at start, previous fields kept, nothing in history/feed,
    refreshable afterwards."""
    svc, mock = Svc(), Mock()
    token, snaps = P.run_pc(svc, mock, epochs=[0, 1])
    d = "chronos-kilns.test"
    st, g0 = get(svc, token, f"/dossiers/{d}")
    st, h0 = get(svc, token, f"/dossiers/{d}/history")
    st, f0 = get(svc, token, "/changes?limit=200")
    epoch(mock, 2)
    clock(svc, T(2))
    # every build searches: delay the searches (and research, extracts, session opens) so the build
    # is still running when the kill comes, on either path
    mock.fault("nimble", ["search", "research", "extract"], "delay", 6)
    mock.fault("kernel", ["session"], "delay", 6)
    svc.req("POST", f"/dossiers/{d}/refresh", token=token, key=k())
    time.sleep(2.0)
    st, mid = get(svc, token, f"/dossiers/{d}")
    r.check("K-04 build still running at the kill", mid.get("state") == "building", mid.get("state"))
    kill()
    mock.fault("nimble", ["search", "research", "extract"], "none")
    mock.fault("kernel", ["session"], "none")
    start()
    st, g1 = get(svc, token, f"/dossiers/{d}")
    st, h1 = get(svc, token, f"/dossiers/{d}/history")
    st, f1 = get(svc, token, "/changes?limit=200")
    r.check("K-04 interrupted build closed as failed, previous fields kept",
            g1.get("state") == "failed" and g1.get("fields") == g0.get("fields"), g1.get("state"))
    r.check("K-04 interrupted build adds nothing to history or feed", h1 == h0 and f1 == f0)
    r.check("K-04 spent_units records the units spent so far (not less than before)",
            (g1.get("spent_units") or 0) >= (g0.get("spent_units") or 0), (g0.get("spent_units"), g1.get("spent_units")))
    st, a = get(svc, token, f"/dossiers/{d}?as_of={q(T(2))}")
    r.check("K-04 as_of after the interrupted build: last ready build, spent counts the closed build",
            st == 200 and a.get("fields") == g0.get("fields") and a.get("spent_units") == g1.get("spent_units"),
            (st, a.get("spent_units") if isinstance(a, dict) else a))
    g2 = P.build(svc, token, d, False)
    r.check("K-04 dossier refreshable after the restart", g2.get("state") == "ready", g2.get("state"))


def k02(r: Res, out):
    """Before the first reset the clock follows system time, also across a restart (fresh container)."""
    subprocess.run(["sh", ENV, "svc", os.environ.get("SVC_DIR", os.path.join(P.REPO, "stage-3"))], check=True)
    svc = Svc()
    rr = svc.req("POST", "/auth/signup", json_body={"email": "k2@example.com", "password": "correct horse", "display_name": "K2"})
    tok = svc.login("k2@example.com")
    P.mock_corpus(P.PC)
    Mock().reset(0)
    d1 = P.build(svc, tok, "chronos-kilns.test", True)
    kill(); start(); time.sleep(2)
    d2 = P.build(svc, tok, "chronos-kilns.test", False)
    from datetime import datetime, timezone
    a, b = (datetime.fromisoformat(x["researched_at"]) for x in (d1, d2))
    now = datetime.now(timezone.utc)
    r.check("K-02 unset clock follows system time across a restart", rr.status_code in (200, 201) and b > a
            and abs((now - b).total_seconds()) < 120, (d1["researched_at"], d2["researched_at"]))


PROBES = {"K-01": k01, "K-03": k03, "K-04": k04, "K-02": k02}


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    names = sys.argv[2:] or list(PROBES)
    r = Res()
    for n in names:
        print(f"== {n}")
        try:
            PROBES[n](r, out)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            r.check(f"{n} crashed", False, repr(e))
    dump(os.path.join(out, "restart3.json"), r.rows)
    fails = [x for x in r.rows if not x["ok"]]
    print(f"{len(r.rows) - len(fails)} pass, {len(fails)} fail")


if __name__ == "__main__":
    main()
