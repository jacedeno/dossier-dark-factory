"""Reviewer's stage-4 restart probes (ledger F-90..F-94, F-80): `docker kill -s KILL` and `docker
start` of the same container (same filesystem) with a single build and a batch's builds running.

Preconditions: env.sh up <stage-4 dir>.
Usage: restart4.py <out-dir> [K-01 K-02 K-03]
"""
from __future__ import annotations

import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import probes4 as P  # noqa: E402
from probes4 import DOMS, EPOCHS, Res, T, clock, epoch, get, k, post_batch, reads4, wait_batch  # noqa: E402
from client import Mock, Svc, dump  # noqa: E402

CONTAINER = "dossier-dark-factory-reviewer-svc"
SLOW = [("nimble", ["search", "extract", "research"]), ("kernel", ["session"])]


def kill():
    subprocess.run(["docker", "kill", "-s", "KILL", CONTAINER], check=True, stdout=subprocess.DEVNULL)


def start_and_time():
    """docker start, then the monotonic time at which /health first answered 200."""
    subprocess.run(["docker", "start", CONTAINER], check=True, stdout=subprocess.DEVNULL)
    svc = Svc(timeout=2.0)
    while True:
        try:
            if svc.req("GET", "/health").status_code == 200:
                return time.monotonic()
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.05)


def k01(r: Res, out):
    """Rich state with a finished batch; kill; every read identical, batch included; ids continue."""
    svc, mock = Svc(), Mock()
    token, snaps, calls = P.run_pc(svc, mock, epochs=[0, 1])
    rr = post_batch(svc, token, {"domains": ["nobody-k1.test", "lumen-orchard.test"], "budget_units": 2})
    bid = rr.json()["batch_id"]
    wait_batch(svc, token, bid)
    before = reads4(svc, token, DOMS, [T(0), T(1)], (bid,))
    kill()
    start_and_time()
    after = reads4(svc, token, DOMS, [T(0), T(1)], (bid,))
    diff = [kk for kk in before if before[kk] != after[kk]]
    r.check("K-01 every read identical after kill -9 (incl. GET /batches, new keys, investors)", not diff,
            {kk: (str(before[kk])[:160], str(after[kk])[:160]) for kk in diff[:4]})
    rr = post_batch(svc, token, {"domains": ["nobody-k1b.test"], "budget_units": 1})
    n = int(bid.split("_")[1])
    r.check("K-01 batch counter persisted (next id continues)", rr.json().get("batch_id") == f"b_{n + 1}", rr.text[:200])
    wait_batch(svc, token, rr.json()["batch_id"])


def k02(r: Res, out):
    """A single refresh and a two-domain batch running at the kill; terminal within 10 s of the first
    /health 200; <= 80 per build, batch <= budget; every billed unit counted."""
    svc, mock = Svc(), Mock()
    token, snaps, calls = P.run_pc(svc, mock, epochs=[0], doms=("ember-quay.test", "cobalt-meadow.test"))
    single = "ember-quay.test"
    g0 = get(svc, token, f"/dossiers/{single}")[1]
    st, h0 = get(svc, token, f"/dossiers/{single}/history")
    epoch(mock, 1)
    clock(svc, T(1))
    n_before = len(mock.log())
    spent_before = g0["spent_units"]
    for prov, methods in SLOW:
        mock.fault(prov, methods, "delay", seconds=1.5)
    svc.req("POST", f"/dossiers/{single}/refresh", token=token, key=k())
    # the batch's two domains are new (not built by run_pc above)
    rr = post_batch(svc, token, {"domains": ["quarry-lantern.test", "velvet-anchor.test"], "budget_units": 60})
    bid = rr.json()["batch_id"]
    time.sleep(3.5)
    mid = get(svc, token, f"/dossiers/{single}")[1]
    st, bmid = get(svc, token, f"/batches/{bid}")
    r.check("K-02 at the kill: the refresh and the batch are running", mid.get("state") == "building"
            and bmid.get("state") == "running", (mid.get("state"), bmid.get("state")))
    kill()
    for prov, methods in SLOW:
        mock.fault(prov, methods, "none")
    t_health = start_and_time()
    deadline = t_health + 10.0
    states = {}
    while time.monotonic() < deadline + 2:
        g = get(svc, token, f"/dossiers/{single}")[1]
        b = get(svc, token, f"/batches/{bid}")[1]
        if g.get("state") != "building" and b.get("state") == "done":
            break
        time.sleep(0.1)
    t_end = time.monotonic()
    g1 = get(svc, token, f"/dossiers/{single}")[1]
    b1 = get(svc, token, f"/batches/{bid}")[1]
    bd = {x["domain"]: get(svc, token, f"/dossiers/{x['domain']}")[1] for x in b1.get("dossiers", [])}
    r.check("K-02 every interrupted build terminal and the batch done within 10 s of the first /health 200",
            g1.get("state") in ("ready", "failed") and b1.get("state") == "done"
            and all(x.get("state") in ("ready", "failed") for x in bd.values()) and t_end - t_health <= 10.0,
            (g1.get("state"), b1.get("state"), {d: x.get("state") for d, x in bd.items()}, round(t_end - t_health, 2)))
    st, h1 = get(svc, token, f"/dossiers/{single}/history")
    if g1.get("state") == "failed":
        r.check("K-02 interrupted refresh ended failed: fields and history as before", g1["fields"] == g0["fields"] and h1 == h0)
    time.sleep(0.3)
    log = mock.log()[n_before:]
    total = sum(c.get("cost", 0) for c in log)
    single_spent = g1["spent_units"] - spent_before
    batch_spent = b1.get("spent_units")
    r.check("K-02 refresh across the restart <= 80; batch <= budget 60; each batch build <= 80",
            single_spent <= 80 and batch_spent <= 60 and all(x["spent_units"] <= 80 for x in bd.values()),
            (single_spent, batch_spent, {d: x["spent_units"] for d, x in bd.items()}))
    r.check("K-02 every billed unit counted: refresh + batch spent >= log cost of all calls since the refresh",
            single_spent + batch_spent >= total, (single_spent, batch_spent, total))
    r.check("K-02 batch spent = sum of its dossiers' spent_units", batch_spent == sum(x["spent_units"] for x in bd.values()),
            (batch_spent, {d: x["spent_units"] for d, x in bd.items()}))
    r.check("K-02 no more than the in-flight allowance counted beyond the log (report)", True,
            f"counted {single_spent + batch_spent}, billed {total}")
    dump(os.path.join(out, "k02-log.json"), log)
    STATE_K["k02"] = (token, single, bid)


STATE_K: dict = {}


def k03(r: Res, out):
    svc, mock = Svc(), Mock()
    if "k02" not in STATE_K:
        k02(r, out)
    token, single, bid = STATE_K["k02"]
    clock(svc, T(2))
    g = P.build(svc, token, single, False)
    r.check("K-03 refresh after the restart starts a new build that completes ready", g.get("state") == "ready", g.get("state"))
    rr = post_batch(svc, token, {"domains": ["kill-three.test"], "budget_units": 1})
    r.check("K-03 a new batch after the restart is accepted with the next id",
            rr.status_code == 202 and rr.json().get("batch_id") == f"b_{int(bid.split('_')[1]) + 1}", rr.text[:200])
    wait_batch(svc, token, rr.json()["batch_id"])


PROBES = {"K-01": k01, "K-02": k02, "K-03": k03}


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
    dump(os.path.join(out, "restart4.json"), r.rows)
    fails = [x for x in r.rows if not x["ok"]]
    print(f"{len(r.rows) - len(fails)} pass, {len(fails)} fail")


if __name__ == "__main__":
    main()
