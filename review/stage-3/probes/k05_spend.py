"""K-05: render path, kill -9 after research and searches while extracts are delayed; the closed
build keeps the units spent before the kill (D-71). Preconditions: SVC_PATH=render env.sh svc <dir>."""
import sys, time
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probes3 as P, restart3 as R
from client import Svc, Mock
svc, mock = Svc(), Mock()
token, snaps = P.run_pc(svc, mock, epochs=[0])
d = "chronos-kilns.test"
st, g0 = P.get(svc, token, f"/dossiers/{d}")
P.epoch(mock, 1); P.clock(svc, P.T(1))
mock.fault("nimble", ["extract"], "delay", 8)
n0 = len(mock.log())
svc.req("POST", f"/dossiers/{d}/refresh", token=token, key=P.k())
deadline = time.time() + 20
while time.time() < deadline:
    calls = mock.log()[n0:]
    if any(c["method"] == "research" and c.get("status") == 200 for c in calls) and \
            sum(1 for c in calls if c["method"] == "search") >= 2:
        break
    time.sleep(0.2)
time.sleep(1.5)
spent_logged = sum(c.get("cost", 0) for c in mock.log()[n0:])
R.kill(); mock.fault("nimble", ["extract"], "none"); R.start()
st, g1 = P.get(svc, token, f"/dossiers/{d}")
print("before", g0["spent_units"], "logged during build (incl. in-flight extracts)", spent_logged, "after restart", g1["spent_units"], g1["state"])
ok = g1["state"] == "failed" and g1["spent_units"] > g0["spent_units"] + 25 and g1["spent_units"] <= g0["spent_units"] + spent_logged
print("PASS" if ok else "FAIL", "K-05 render path: units spent before the kill are recorded on the closed build")
