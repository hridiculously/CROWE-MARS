#!/usr/bin/env bash
# Phase 1 acceptance test — Docker variant. The plan's verbatim acceptance test.
#
# Prerequisites: docker + docker compose. From repo root:
#   cp config.example.yaml config.yaml
#   export MARS_SESSION_SECRET=$(openssl rand -hex 32)
#   ./tests/acceptance/phase1_docker.sh

set -euo pipefail

if [[ -z "${MARS_SESSION_SECRET:-}" ]]; then
    echo "MARS_SESSION_SECRET must be exported (>=32 chars)." >&2
    exit 2
fi

COMPOSE="docker compose -f docker/docker-compose.yml"

echo "==> Building image"
$COMPOSE build

echo "==> Starting container"
$COMPOSE up -d
trap '$COMPOSE down' EXIT

echo "==> Waiting for /health"
for i in 1 2 3 4 5 6 7 8 9 10; do
    if $COMPOSE exec -T mars python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" >/dev/null 2>&1; then
        break
    fi
    sleep 2
done

echo "==> Migrating schema"
$COMPOSE exec -T mars alembic upgrade head

echo "==> Creating analyst user"
$COMPOSE exec -T mars mars users add analyst1 --password "compose-password-1234"

# NOTE: live OFAC URL not verified yet; we use the bundled fixture.
echo "==> Refreshing sanctions from fixture"
$COMPOSE exec -T -e MARS_OFAC_FIXTURE=/app/tests/fixtures/ofac_sdn_snapshot.xml mars \
    mars refresh-sanctions --from-fixture

echo "==> Screening known SDN entity"
$COMPOSE exec -T mars mars screen \
    --name "Ivan Testov" --dob 1956-04-15 --country RU \
    --as analyst1 --format json

echo "==> Screening clean subject"
$COMPOSE exec -T mars mars screen \
    --name "Zaphod Beeblebrox" --country US \
    --as analyst1 --format json

echo "==> Verifying audit chain"
$COMPOSE exec -T mars mars audit verify

echo
echo "Phase 1 docker acceptance: PASS"
