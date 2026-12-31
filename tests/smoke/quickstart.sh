#!/usr/bin/env bash
# Follows the quickstart in the README, with images that were built or downloaded before.
set -euo pipefail

if [ -e .env ]; then
  echo "There is a .env already. This is for a fresh copy of the repository." >&2
  exit 1
fi
cp .env.example .env
password="quickstart $(openssl rand -hex 12)"
cat >> .env <<END
TABLESLEUTH_PASSWORD='$password'
LOCAL_TABLES_DIR=./tests/fixtures/tables
PATH_MAPPING=/fixtures=/tables
END
docker compose up --no-build --detach --wait --wait-timeout 180

api=http://localhost:${FRONTEND_PORT:-3101}/api
refused=$(curl --silent --output /dev/null --write-out '%{http_code}' "$api/tables")
echo "Without signing in: $refused"
test "$refused" = 401
cookies=$(mktemp)
trap 'rm -f "$cookies"' EXIT
curl --fail --silent --show-error --cookie-jar "$cookies" --json "{\"password\": \"$password\"}" "$api/session"

call() { curl --fail --silent --show-error --cookie "$cookies" "$@"; }
for table in delta/clustered iceberg/v2_branches delta/partitioned; do
  id=$(call --json "{\"kind\": \"path\", \"path\": \"/tables/$table\"}" \
    "$api/tables" | jq .id)
  for _ in $(seq 30); do
    state=$(call "$api/tasks?table_id=$id" | jq --raw-output '.[0].status')
    if [ "$state" = completed ]; then break; fi
    sleep 1
  done
  echo "$table: $state"
  test "$state" = completed
  # Reading rows needs DuckDB and its extensions, which differ for each processor.
  snapshot=$(call "$api/tables/$id/snapshots?limit=1" |
    jq --raw-output '.snapshots[0].snapshot_id')
  task=$(call --request POST "$api/tables/$id/snapshots/$snapshot/sample" | jq .id)
  for _ in $(seq 30); do
    state=$(call "$api/tasks/$task" | jq --raw-output .status)
    if [ "$state" = completed ]; then break; fi
    sleep 1
  done
  rows=$(call "$api/samples/$task" | jq '.rows | length')
  echo "$table: $rows rows"
  test "$rows" -gt 0
done
call "$api/tables/1/findings" | jq --exit-status '.findings | length > 0'
