#!/usr/bin/env bash
# Phase 1 acceptance — LIVE OFAC URL variant.
#
# Downloads the real ~124 MB SDN_ADVANCED.XML from
# sanctionslistservice.ofac.treas.gov, refreshes the local cache, screens a
# known public designation (UID 35096), and a clean subject, then verifies the
# audit chain. Slower than phase1.sh (which uses the fixture) but proves the
# live ingest path.

set -euo pipefail

GREEN='\033[0;32m'; RED='\033[0;31m'; YELLOW='\033[1;33m'; NC='\033[0m'
ok()    { echo -e "${GREEN}\xE2\x9C\x93${NC} $1"; }
fail()  { echo -e "${RED}\xE2\x9C\x97${NC} $1"; exit 1; }
note()  { echo -e "${YELLOW}\xE2\x80\xA6${NC} $1"; }

TMPDIR="$(pwd)/.acceptance-tmp-live"
rm -rf "$TMPDIR"
mkdir -p "$TMPDIR"
trap 'rm -rf "$TMPDIR"' EXIT

NATIVE_TMP="$(python -c "import os,sys; print(os.path.abspath(sys.argv[1]).replace(os.sep,'/'))" "$TMPDIR")"
export MARS_DATABASE_URL="sqlite:///$NATIVE_TMP/mars.db"
export MARS_STORAGE__DATABASE_URL="$MARS_DATABASE_URL"
export MARS_SESSION_SECRET="acceptance-tests-only-not-a-real-secret-aaaaaa"
export PYTHONIOENCODING="utf-8"

note "Running Alembic migrations"
alembic upgrade head >/dev/null
ok "schema created"

note "Creating analyst user"
mars users add analyst1 --password "live-acceptance-1234" >/dev/null
ok "user analyst1 created"

note "Refreshing sanctions from LIVE OFAC URL (~124 MB; takes ~2 minutes)"
mars refresh-sanctions
ok "live OFAC SDN snapshot loaded"

note "Screening a publicly-listed SDN individual (Putin, UID 35096)"
# DOB 1952-10-07 is part of the OFAC designation (public knowledge). With name +
# DOB present the score reaches the High threshold; without DOB it lands in
# Medium (max possible without DOB is 0.65 by the current weights). This is the
# intended behaviour — the brief calls for "correct bucketing", which depends on
# how much information the analyst supplies.
RESULT="$(mars screen --name "Putin Vladimir Vladimirovich" --dob 1952-10-07 --country RU --as analyst1 --format json)"
echo "$RESULT" | python -c "
import json,sys
results = json.loads(sys.stdin.read())
high = [r for r in results if r['bucket'] == 'high']
if not high:
    print('expected at least one High-bucket hit. Top 3:')
    for r in results[:3]: print(' ', json.dumps(r, indent=2))
    sys.exit(1)
print('  -> top hit: %s  confidence %.2f' % (high[0]['why_matched'], high[0]['confidence']))
"
ok "live SDN entity -> High bucket"

note "Screening a clean subject"
RESULT="$(mars screen --name "Zaphod Beeblebrox" --country US --as analyst1 --format json)"
echo "$RESULT" | python -c "
import json,sys
results = json.loads(sys.stdin.read())
bad = [r for r in results if r['bucket'] in ('high','medium')]
if bad:
    print('unexpected Med/High hit for clean subject:', json.dumps(bad, indent=2))
    sys.exit(1)
"
ok "clean subject -> no Med/High hits"

note "Verifying audit chain"
OUT="$(mars audit verify)"
echo "  -> $OUT"
case "$OUT" in
    *OK*) ok "audit chain valid" ;;
    *)    fail "audit chain verify did not return OK" ;;
esac

echo
echo -e "${GREEN}Phase 1 live acceptance: PASS${NC}"
