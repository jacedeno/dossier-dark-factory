#!/bin/sh
# Static inspection of a delivered checkout (ledger R-03, R-27, R-36, R-65, R-66, R-68).
# Usage: static.sh <clean checkout root> <commit>
set -u
ROOT=$1
COMMIT=$2
S=$ROOT/stage-1
PY=/home/geekendzone/band-work/reviewer-tools/py
CORPUS=/home/geekendzone/repos/sf-buildathon-2026/challenges/dossier/web/corpus/sample
cd "$ROOT" || exit 2

echo "== R-03 manifest and Dockerfile"
grep -rn "webrouter" "$S" --include='*.txt' --include='*.toml' --include='*.cfg' --include='Dockerfile' 2>/dev/null
echo "== R-03 direct provider access (expect nothing outside web_router use)"
grep -rnE "nimbleway|api\.tavily|tavily-python|from tavily|import tavily|TavilyClient|nimble_python|from nimble|import nimble|requests\.(get|post)|aiohttp|urllib\.request|httpx\.(get|post|AsyncClient|Client)" \
  "$S" --include='*.py' | grep -v "/tests\?/" || echo "(none)"
echo "== R-27 sample-corpus names, domains, URLs in the code"
$PY -I - "$S" "$CORPUS" <<'EOF'
import glob, json, os, re, sys
root, corpus = sys.argv[1], sys.argv[2]
needles = set()
sentences = set()
for f in glob.glob(os.path.join(corpus, "*.test.json")):
    d = json.load(open(f))
    needles.add(d["domain"]); needles.update(d["names"])
    for p in d["pages"]:
        needles.add(p["url"])
        for line in p["text"].split("\n"):
            for s in re.split(r"(?<=[.!?])\s+", line):
                if len(s) > 30: sentences.add(s.strip())
hits = 0
for dp, dn, fn in os.walk(root):
    if "/.git" in dp: continue
    for n in fn:
        path = os.path.join(dp, n)
        try: txt = open(path, encoding="utf-8").read()
        except Exception: continue
        for x in needles:
            if x in txt:
                hits += 1; print(f"  {os.path.relpath(path, root)}: names {x!r}")
        for s in sentences:
            if s in txt:
                hits += 1; print(f"  {os.path.relpath(path, root)}: corpus sentence {s[:70]!r}")
print(f"  {hits} hits")
EOF
echo "== R-36 password hashing"
grep -rnE "scrypt|bcrypt|argon2|pbkdf2" "$S" --include='*.py' | head -5
echo "== R-66 secrets"
grep -rnIE "(api[_-]?key|secret|token)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_\-]{16,}" "$ROOT" --exclude-dir=.git | head
find "$ROOT" -name '.env*' -not -path '*/.git/*'
echo "== R-65 commit identities"
git log --format='%h %an <%ae> %s' "$COMMIT" -- stage-1 | head -20
git log --format='%an <%ae>' "$COMMIT" -- stage-1 | sort | uniq -c
git log --format='%an <%ae>' "$COMMIT" -- review | sort | uniq -c
git log --format='%an <%ae>' "$COMMIT" -- plan | sort | uniq -c
echo "== plan/frozen"
cat plan/frozen 2>/dev/null || echo "(no plan/frozen)"
echo "== files in stage-1"
git ls-tree -r --name-only "$COMMIT" -- stage-1 | head -60
