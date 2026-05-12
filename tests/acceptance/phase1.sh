#!/usr/bin/env bash
# Phase 1 acceptance test — verbatim from the plan, scripted for repeatability.
#
# Usage:
#   ./tests/acceptance/phase1.sh
#
# Assumes a Python venv with `mars` installed (`pip install -e .[dev]`) and
# PyICU's system libs available. No Docker required — Docker variant lives at
# tests/acceptance/phase1_docker.sh.

set -euo pipefail

GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; NC='\033[0m'
ok()    { echo -e "${GREEN}\xE2\x9C\x93${NC} $1"; }
fail()  { echo -e "${RED}\xE2\x9C\x97${NC} $1"; exit 1; }
note()  { echo -e "${YELLOW}\xE2\x80\xA6${NC} $1"; }

# Use a project-local scratch dir so the SQLite path works on both POSIX
# and Windows-Git-Bash (where /tmp paths can't be resolved by native Python).
TMPDIR="$(pwd)/.acceptance-tmp"
rm -rf "$TMPDIR"
mkdir -p "$TMPDIR"
trap 'rm -rf "$TMPDIR"' EXIT

# Python-native (forward-slash) absolute path — SQLite accepts this on both OS.
NATIVE_TMP="$(python -c "import os,sys; print(os.path.abspath(sys.argv[1]).replace(os.sep,'/'))" "$TMPDIR")"
export MARS_DATABASE_URL="sqlite:///$NATIVE_TMP/mars.db"
# Pydantic Settings uses the nested-delimiter form; alembic's env.py uses the
# short form. We set both so they pick up the same DB and stay in lock-step.
export MARS_STORAGE__DATABASE_URL="$MARS_DATABASE_URL"
export MARS_OFAC_FIXTURE="$(python -c "import os,sys; print(os.path.abspath(sys.argv[1]).replace(os.sep,'/'))" "tests/fixtures/ofac_sdn_snapshot.xml")"
export MARS_SESSION_SECRET="acceptance-tests-only-not-a-real-secret-aaaaaa"

note "Running Alembic migrations against $MARS_DATABASE_URL"
alembic upgrade head >/dev/null
ok "schema created"

note "Creating analyst user"
mars users add analyst1 --password "password1234" >/dev/null
ok "user analyst1 created"

note "Refreshing sanctions from fixture"
mars refresh-sanctions --from-fixture >/dev/null
ok "OFAC SDN snapshot loaded"

note "Screening a known SDN entity (expect High)"
RESULT="$(mars screen --name "Ivan Testov" --dob 1956-04-15 --country RU \
            --as analyst1 --format json)"
echo "$RESULT" | python -c "
import json,sys
results = json.loads(sys.stdin.read())
high = [r for r in results if r['bucket'] == 'high']
if not high:
    print('expected at least one High-bucket hit, got:', json.dumps(results, indent=2))
    sys.exit(1)
print('  -> top hit:', high[0]['why_matched'], 'confidence', high[0]['confidence'])
"
ok "known SDN entity → High bucket"

note "Screening a clean subject (expect no Med/High)"
RESULT="$(mars screen --name "Zaphod Beeblebrox" --country US \
            --as analyst1 --format json)"
echo "$RESULT" | python -c "
import json,sys
results = json.loads(sys.stdin.read())
bad = [r for r in results if r['bucket'] in ('high','medium')]
if bad:
    print('unexpected Med/High hit for clean subject:', json.dumps(bad, indent=2))
    sys.exit(1)
"
ok "clean subject → no Med/High hits"

note "Verifying audit chain"
OUT="$(mars audit verify)"
echo "  -> $OUT"
case "$OUT" in
    *OK*) ok "audit chain valid" ;;
    *)    fail "audit chain verify did not return OK" ;;
esac

echo
echo -e "${GREEN}Phase 1 acceptance: PASS${NC}"
