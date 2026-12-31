#!/usr/bin/env bash
# Follows the quickstart in the README, with images that were built or downloaded before.
set -euo pipefail

if [ -e .env ]; then
  echo "There is a .env already. This is for a fresh copy of the repository." >&2
  exit 1
fi
cp .env.example .env
printf 'LOCAL_TABLES_DIR=./tests/fixtures/tables\nPATH_MAPPING=/fixtures=/tables\n' >> .env
docker compose up --no-build --detach --wait --wait-timeout 180

api=http://localhost:${FRONTEND_PORT:-3101}/api
for table in delta/clustered iceberg/v2_branches delta/partitioned; do
  id=$(curl --fail --silent --show-error --json "{\"kind\": \"path\", \"path\": \"/tables/$table\"}" \
    "$api/tables" | jq .id)
  for _ in $(seq 30); do
    state=$(curl --fail --silent --show-error "$api/tasks?table_id=$id" | jq --raw-output '.[0].status')
    if [ "$state" = completed ]; then break; fi
    sleep 1
  done
  echo "$table: $state"
  test "$state" = completed
  # Reading rows needs DuckDB and its extensions, which differ for each processor.
  snapshot=$(curl --fail --silent --show-error "$api/tables/$id/snapshots?limit=1" |
    jq --raw-output '.snapshots[0].snapshot_id')
  task=$(curl --fail --silent --show-error --request POST "$api/tables/$id/snapshots/$snapshot/sample" | jq .id)
  for _ in $(seq 30); do
    state=$(curl --fail --silent --show-error "$api/tasks/$task" | jq --raw-output .status)
    if [ "$state" = completed ]; then break; fi
    sleep 1
  done
  rows=$(curl --fail --silent --show-error "$api/samples/$task" | jq '.rows | length')
  echo "$table: $rows rows"
  test "$rows" -gt 0
done
curl --fail --silent --show-error "$api/tables/1/findings" | jq --exit-status '.findings | length > 0'
