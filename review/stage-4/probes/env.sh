#!/bin/sh
# Reviewer stage-4 test environment: mock web plus the delivered service, all seat-prefixed (D-23).
#
#   env.sh up <service-dir> [corpus-dir]   build both images, start the mock and the service
#   env.sh svc <service-dir>               rebuild and restart only the service (fresh state)
#   SVC_PATH=render env.sh svc <dir>       same, without the KERNEL_* variables (render path, D-56)
#   env.sh svc1 <stage-1-dir>              start the frozen stage-1 service beside it on :28001 (upgrade probes)
#   env.sh svc2 <stage-2-dir>              start the frozen stage-2 service beside it on :28002 (upgrade probes)
#   env.sh svc3 <stage-3-dir>              start the frozen stage-3 service beside it on :28003 (upgrade probes)
#   env.sh kill                            abrupt stop of the service container (SIGKILL, no warning)
#   env.sh start                           start the same container again (same filesystem), wait for /health
#   env.sh mock [corpus-dir]               restart only the mock (e.g. another corpus)
#   env.sh down                            remove containers, network and images
#
# Host ports: service 28000, mock 28080 (reviewer range 28000-28999).
set -eu
P=dossier-dark-factory-reviewer
NET=$P-net
MOCK=$P-mock
SVC=$P-svc
MOCK_IMG=$P-mockweb
SVC_IMG=$P-svc
WEB=/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web
ADMIN=${MOCK_ADMIN_TOKEN:-reviewer-admin}
EXTRA_ARGS=${EXTRA_ARGS:-}
MOCK_ARGS=${MOCK_ARGS:-}  # e.g. "-e HOME=/tmp" lets the mock start Chromium for Kernel sessions (dev mock); unset = as the harness starts it
SVC_PORT=28000
MOCK_PORT=28080

start_mock() {
  corpus=${1:-$WEB/corpus/sample}
  docker rm -f $MOCK >/dev/null 2>&1 || true
  docker network inspect $NET >/dev/null 2>&1 || docker network create $NET >/dev/null
  docker image inspect $MOCK_IMG >/dev/null 2>&1 || docker build -q -t $MOCK_IMG $WEB >/dev/null
  docker run -d --name $MOCK --network $NET -e MOCK_ADMIN_TOKEN=$ADMIN $MOCK_ARGS \
    -v "$corpus:/data/corpus:ro" -p 127.0.0.1:$MOCK_PORT:8080 $MOCK_IMG >/dev/null
  i=0
  until curl -fs http://127.0.0.1:$MOCK_PORT/_mock/health >/dev/null 2>&1; do
    i=$((i+1)); [ $i -gt 60 ] && { echo "mock not healthy" >&2; exit 1; }; sleep 0.5
  done
  echo "mock up on :$MOCK_PORT (corpus $corpus)"
}

start_svc() {
  src=$1
  if [ "${SVC_PATH:-kernel}" = render ]; then KERNEL_ENV=""
  else KERNEL_ENV="-e KERNEL_API_KEY=local -e KERNEL_BASE_URL=http://$MOCK:8080/kernel"; fi
  docker rm -f $SVC >/dev/null 2>&1 || true
  docker build -q -t $SVC_IMG "$src" >/dev/null
  t0=$(date +%s.%N)
  docker run -d --name $SVC --network $NET --cpus 2 --memory 3g $EXTRA_ARGS \
    -p 127.0.0.1:$SVC_PORT:$SVC_PORT -e PORT=$SVC_PORT \
    -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://$MOCK:8080/nimble \
    -e TAVILY_API_KEY=local -e TAVILY_BASE_URL=http://$MOCK:8080/tavily \
    $KERNEL_ENV \
    -e BROWSERBASE_API_KEY=local -e BROWSERBASE_BASE_URL=http://$MOCK:8080/browserbase \
    $SVC_IMG >/dev/null
  i=0
  until curl -fs http://127.0.0.1:$SVC_PORT/health >/dev/null 2>&1; do
    i=$((i+1)); [ $i -gt 130 ] && { echo "service not healthy within 65 s" >&2; docker logs --tail 50 $SVC >&2; exit 1; }; sleep 0.5
  done
  t1=$(date +%s.%N)
  echo "service up on :$SVC_PORT, healthy after $(echo "$t1 - $t0" | bc) s"
}

wait_health() {
  t0=$(date +%s.%N); i=0
  until curl -fs http://127.0.0.1:$1/health >/dev/null 2>&1; do
    i=$((i+1)); [ $i -gt 260 ] && { echo "not healthy on :$1" >&2; exit 1; }; sleep 0.25
  done
  echo "healthy on :$1 after $(echo "$(date +%s.%N) - $t0" | bc) s"
}

start_svc2() {
  docker rm -f $P-svc2 >/dev/null 2>&1 || true
  docker build -q -t $P-svc2 "$1" >/dev/null
  docker run -d --name $P-svc2 --network $NET -p 127.0.0.1:28002:28002 -e PORT=28002 \
    -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://$MOCK:8080/nimble $P-svc2 >/dev/null
  wait_health 28002
}

start_svc3() {
  docker rm -f $P-svc3 >/dev/null 2>&1 || true
  docker build -q -t $P-svc3 "$1" >/dev/null
  docker run -d --name $P-svc3 --network $NET -p 127.0.0.1:28003:28003 -e PORT=28003 \
    -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://$MOCK:8080/nimble $P-svc3 >/dev/null
  wait_health 28003
}

start_svc1() {
  docker rm -f $P-svc1 >/dev/null 2>&1 || true
  docker build -q -t $P-svc1 "$1" >/dev/null
  docker run -d --name $P-svc1 --network $NET -p 127.0.0.1:28001:28001 -e PORT=28001 \
    -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://$MOCK:8080/nimble $P-svc1 >/dev/null
  i=0
  until curl -fs http://127.0.0.1:28001/health >/dev/null 2>&1; do
    i=$((i+1)); [ $i -gt 130 ] && { echo "stage-1 service not healthy" >&2; exit 1; }; sleep 0.5
  done
  echo "stage-1 service up on :28001"
}

case ${1:-} in
  up)   start_mock "${3:-}"; start_svc "$2" ;;
  svc)  start_svc "$2" ;;
  svc1) start_svc1 "$2" ;;
  svc2) start_svc2 "$2" ;;
  svc3) start_svc3 "$2" ;;
  kill) docker kill -s KILL $SVC >/dev/null; echo "killed $SVC" ;;
  start) docker start $SVC >/dev/null; wait_health $SVC_PORT ;;
  mock) start_mock "${2:-}" ;;
  down)
    docker rm -f $SVC $MOCK $P-svc1 $P-svc2 $P-svc3 >/dev/null 2>&1 || true
    for c in $(docker ps -aq --filter name=$P); do docker rm -f "$c" >/dev/null; done
    docker network rm $NET >/dev/null 2>&1 || true
    docker rmi -f $SVC_IMG $MOCK_IMG $P-svc1 $P-svc2 $P-svc3 >/dev/null 2>&1 || true
    docker ps -a --format '{{.Names}}' | grep "^$P" || true
    docker network ls --format '{{.Name}}' | grep "^$P" || true
    docker images --format '{{.Repository}}' | grep "^$P" || true
    echo "down" ;;
  *) echo "usage: env.sh up <dir> [corpus] | svc <dir> | svc1 <dir> | svc2 <dir> | svc3 <dir> | kill | start | mock [corpus] | down" >&2; exit 2 ;;
esac
