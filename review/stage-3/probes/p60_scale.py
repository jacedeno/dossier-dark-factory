"""P-60: 200 extra dossiers via import; read latency before and after kill -9; restart time (D-71)."""
import sys, json, time, statistics, copy
import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probes3 as P, restart3 as R
from client import Svc, Mock
svc, mock = Svc(), Mock()
token, snaps = P.run_pc(svc, mock, epochs=[0, 1, 2, 3])
exp = svc.req("GET", "/_test/export").json()
st = exp["state"]
print("state keys", list(st), "dossier keys", list(st["dossiers"][0]) if isinstance(st["dossiers"], list) else type(st["dossiers"]))
src = next(x for x in st["dossiers"] if x["domain"] == "chronos-kilns.test")
txt = json.dumps(src)
for i in range(200):
    dom = f"clone-{i:03d}.test"
    c = json.loads(txt.replace("chronos-kilns.test", dom).replace(src["id"], f"d_clone{i:03d}") if "id" in src else txt.replace("chronos-kilns.test", dom))
    st["dossiers"].append(c)
t0 = time.monotonic(); r = svc.req("POST", "/_test/import", json_body=exp); ti = time.monotonic() - t0
print("import", r.status_code, f"{ti*1000:.0f} ms", len(st["dossiers"]), "dossiers")
def lat(path, n=30):
    xs = []
    for _ in range(n):
        t = time.monotonic(); rr = svc.req("GET", path, token=token); xs.append((time.monotonic() - t) * 1000)
        assert rr.status_code == 200, (path, rr.status_code, rr.text[:200])
    return statistics.median(xs), max(xs)
paths = ["/dossiers", "/dossiers/clone-150.test", "/dossiers/clone-150.test?as_of=" + P.q(P.T(2)),
         "/dossiers/clone-150.test/values?true_at=2022-07-01", "/dossiers/clone-150.test/history", "/changes?limit=200"]
for p in paths:
    print(p, "median %.1f ms max %.1f ms" % lat(p))
R.kill(); secs = R.start(); print("restart to healthy %.1f s" % secs)
for p in paths:
    print("after restart", p, "median %.1f ms max %.1f ms" % lat(p))
t = time.monotonic(); P.epoch(mock, 4); P.clock(svc, P.T(4)); P.build(svc, token, "clone-007.test", False); print("refresh of a clone %.1f s" % (time.monotonic() - t))
