#!/bin/sh
# Deployment probes P-29..P-31 (ledger R-02, R-04..R-09). Never lets the service call the live web:
# builds are started only when NIMBLE_BASE_URL points at the mock.
# Usage: deploy.sh   (needs the image dossier-dark-factory-reviewer-svc and mockweb built by env.sh)
set -u
P=dossier-dark-factory-reviewer
IMG=$P-svc
MOCK_IMG=$P-mockweb
WEB=/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web
fail=0
say() { echo "$*"; }
wait_health() { # url seconds
  i=0; t0=$(date +%s.%N)
  until curl -fs "$1/health" >/dev/null 2>&1; do
    i=$((i+1)); [ $i -gt $(($2*4)) ] && { echo "TIMEOUT"; return 1; }; sleep 0.25
  done
  echo "$(echo "$(date +%s.%N) - $t0" | bc)"
}
cleanup() {
  docker rm -f $P-d29 $P-d29c $P-d30 $P-d30mock >/dev/null 2>&1
  docker network rm $P-internal >/dev/null 2>&1
}
cleanup

# P-29 alone with -e PORT and a port mapping only (no provider env); no build is started.
docker run -d --name $P-d29 -e PORT=28011 -p 127.0.0.1:28011:28011 $IMG >/dev/null
t=$(wait_health http://127.0.0.1:28011 60); say "P-29 health after ${t}s"
[ "$t" = TIMEOUT ] && fail=1
b=$(curl -s http://127.0.0.1:28011/health); say "P-29 body $b"
c=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
  -d '{"now":"2026-03-01T09:00:00+00:00","users":[{"id":"u1","email":"a@example.com","password":"correct horse","display_name":"A"}]}' \
  http://127.0.0.1:28011/_test/reset); say "P-29 reset $c"; [ "$c" = 204 ] || fail=1
c=$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' \
  -d '{"email":"a@example.com","password":"correct horse"}' http://127.0.0.1:28011/auth/login); say "P-29 login $c"
[ "$c" = 200 ] || fail=1

# P-29c no PORT: listens on 8080
docker run -d --name $P-d29c -p 127.0.0.1:28012:8080 $IMG >/dev/null
t=$(wait_health http://127.0.0.1:28012 60); say "P-29c default port 8080 health after ${t}s"
[ "$t" = TIMEOUT ] && fail=1

# P-30 internal network: only the mock is reachable; no TAVILY env (R-04); build must end ready.
docker network create --internal $P-internal >/dev/null
docker run -d --name $P-d30mock --network $P-internal -e MOCK_ADMIN_TOKEN=reviewer-admin \
  -v "$WEB/corpus/sample:/data/corpus:ro" $MOCK_IMG >/dev/null
docker run -d --name $P-d30 --network $P-internal --cpus 2 --memory 3g -e PORT=8080 \
  -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://$P-d30mock:8080/nimble $IMG >/dev/null
docker run --rm -i --network $P-internal $MOCK_IMG python - <<'EOF' || fail=1
import json, time, urllib.request as u
B = "http://dossier-dark-factory-reviewer-d30:8080"
def call(m, path, body=None, tok=None, key=None):
    h = {"Content-Type": "application/json"}
    if tok: h["Authorization"] = "Bearer " + tok
    if key: h["Idempotency-Key"] = key
    r = u.Request(B + path, method=m, data=json.dumps(body).encode() if body is not None else None, headers=h)
    try:
        with u.urlopen(r, timeout=10) as resp:
            t = resp.read(); return resp.status, (json.loads(t) if t else None)
    except u.HTTPError as e:
        return e.code, e.read().decode()[:200]
t0 = time.time()
while True:
    try:
        if call("GET", "/health")[0] == 200: break
    except Exception: pass
    if time.time() - t0 > 60: print("P-30 FAIL not healthy on internal network"); raise SystemExit(1)
    time.sleep(0.25)
print(f"P-30 healthy on internal network after {time.time()-t0:.1f}s")
assert call("POST", "/_test/reset", {"now": "2026-03-01T09:00:00+00:00", "users": [{"id": "u1", "email": "a@example.com", "password": "correct horse", "display_name": "A"}]})[0] == 204
tok = call("POST", "/auth/login", {"email": "a@example.com", "password": "correct horse"})[1]["token"]
print("P-30 create", call("POST", "/dossiers", {"domain": "quillmate.test"}, tok, "k1")[0])
t0 = time.time()
while True:
    s, d = call("GET", "/dossiers/quillmate.test", tok=tok)
    if d["state"] != "building": break
    if time.time() - t0 > 60: break
    time.sleep(0.3)
print(f"P-30 / R-04 build without TAVILY env: state {d['state']} after {time.time()-t0:.1f}s, spent {d['spent_units']}")
raise SystemExit(0 if d["state"] == "ready" else 1)
EOF
say "P-30 service memory: $(docker stats --no-stream --format '{{.MemUsage}}' $P-d30)"
cleanup
docker ps -a --format '{{.Names}}' | grep "^$P-d" && fail=1
[ $fail = 0 ] && say "deploy probes PASS" || say "deploy probes FAIL"
exit $fail
