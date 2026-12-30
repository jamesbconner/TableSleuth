#!/usr/bin/env bash
# Usage: make_fixtures.sh <jar dir> <empty output dir> <script> [args]   (absolute, C:/... on Windows)
set -euo pipefail
export MSYS_NO_PATHCONV=1
here="$(cd "$(dirname "$0")" && (pwd -W 2>/dev/null || pwd))"
docker run --rm --user root -v "$1:/jars:ro" -v "$2:/fixtures" -v "$here:/m0:ro" \
  apache/spark:4.1.4-python3 /opt/spark/bin/spark-submit --driver-memory 8g \
  --jars /jars/iceberg-spark-runtime-4.1_2.13-1.12.0.jar,/jars/delta-spark_4.1_2.13-4.5.0.jar,/jars/delta-storage-4.5.0.jar \
  "/m0/$3" "${@:4}"
