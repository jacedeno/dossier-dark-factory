#!/bin/sh
# P-33: the service's live-mode path (D-31: live mode never cites a search snippet), run offline.
# The mock answers under the network alias sdk.nimbleway.com on an internal network, so the service
# sees NIMBLE_BASE_URL host sdk.nimbleway.com (live per spec §8) while every call reaches the mock
# and nothing can reach the real internet.
# Usage: live_mode.sh <out-dir>   (needs images dossier-dark-factory-reviewer-svc and -mockweb)
set -u
P=dossier-dark-factory-reviewer
OUT=$1
WEB=/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
cleanup() { docker rm -f $P-l33 $P-l33mock >/dev/null 2>&1; docker network rm $P-live >/dev/null 2>&1; }
cleanup
docker network create --internal $P-live >/dev/null
docker run -d --name $P-l33mock --network $P-live --network-alias sdk.nimbleway.com \
  -e MOCK_ADMIN_TOKEN=reviewer-admin -v "$WEB/corpus/sample:/data/corpus:ro" $P-mockweb >/dev/null
docker run -d --name $P-l33 --network $P-live -e PORT=8080 -e NIMBLE_API_KEY=local \
  -e NIMBLE_BASE_URL=http://sdk.nimbleway.com:8080/nimble $P-svc >/dev/null
docker run --rm -i --network $P-live $P-mockweb python - > "$OUT/live.json" <<'EOF'
import json, time, urllib.request as u
S, M = "http://dossier-dark-factory-reviewer-l33:8080", "http://sdk.nimbleway.com:8080"
def call(base, m, path, body=None, tok=None, key=None, admin=False):
    h = {"Content-Type": "application/json"}
    if tok: h["Authorization"] = "Bearer " + tok
    if key: h["Idempotency-Key"] = key
    if admin: h["X-Mock-Admin"] = "reviewer-admin"
    r = u.Request(base + path, method=m, data=json.dumps(body).encode() if body is not None else None, headers=h)
    try:
        with u.urlopen(r, timeout=30) as resp:
            t = resp.read(); return resp.status, (json.loads(t) if t else None)
    except u.HTTPError as e:
        return e.code, e.read().decode()[:300]
t0 = time.time()
while True:
    try:
        if call(S, "GET", "/health")[0] == 200 and call(M, "GET", "/_mock/health")[0] == 200: break
    except Exception: pass
    if time.time() - t0 > 60: raise SystemExit("not healthy")
    time.sleep(0.25)
out = {"runs": []}
for faults in ([], ["extract"]):
    call(M, "POST", "/_mock/reset", {"epoch": 0}, admin=True)
    if faults:
        call(M, "POST", "/_mock/faults", {"provider": "nimble", "methods": faults, "mode": "error"}, admin=True)
    call(S, "POST", "/_test/reset", {"now": "2026-03-01T09:00:00+00:00", "users": [{"id": "u1", "email": "a@example.com", "password": "correct horse", "display_name": "A"}]})
    tok = call(S, "POST", "/auth/login", {"email": "a@example.com", "password": "correct horse"})[1]["token"]
    run = {"faults": faults, "per_domain": []}
    for dom in ["quillmate.test", "corvid-security.test", "mosaic-freight.test", "tidemark-energy.test"]:
        call(S, "POST", "/dossiers", {"domain": dom}, tok, "k-" + dom)
        t1 = time.time()
        while True:
            s, d = call(S, "GET", "/dossiers/" + dom, tok=tok)
            if d["state"] != "building" or time.time() - t1 > 320: break
            time.sleep(0.5)
        run["per_domain"].append({"domain": dom, "wall": round(time.time() - t1, 1), "dossier": d})
    run["log"] = call(M, "GET", "/_mock/log", admin=True)[1]["calls"]
    out["runs"].append(run)
print(json.dumps(out))
EOF
cleanup
PY=/home/geekendzone/band-work/reviewer-tools/py
$PY -I - "$OUT/live.json" "$HERE" <<'EOF'
import json, sys
sys.path.insert(0, sys.argv[2] + "/../oracle")
from appendix_a import collapse, prose_of
o = json.load(open(sys.argv[1]))
fail = 0
for run in o["runs"]:
    texts = {}
    for c in run["log"]:
        if c.get("status") != 200: continue
        for s in c.get("served") or []:
            texts.setdefault(s["url"], []).append((c["method"], collapse(prose_of(s.get("text") or ""))))
    n = bad = 0
    for p in run["per_domain"]:
        d = p["dossier"]
        for f, fd in d["fields"].items():
            for cit in fd["citations"]:
                n += 1
                kinds = {k for k, t in texts.get(cit["url"], []) if collapse(cit["excerpt"]) in t}
                if not kinds - {"search"}:
                    bad += 1; print(f"  LIVE SNIPPET CITATION {p['domain']} {f}: {cit['url']} {cit['excerpt'][:80]!r} in {sorted(kinds)}")
        print(f"  faults={run['faults']} {p['domain']}: {d['state']} {p['wall']}s spent {d['spent_units']}")
    print(f"faults={run['faults']}: {n} citations, {bad} only in search snippets")
    fail += bad
print("P-33", "PASS" if fail == 0 else "FAIL")
EOF
