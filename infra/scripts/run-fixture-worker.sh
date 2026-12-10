#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077
catalog_dir=$(mktemp -d)
trap 'find "$catalog_dir" -maxdepth 1 -type f -delete; rmdir "$catalog_dir"' EXIT
catalog_dir=$(realpath "$catalog_dir")
python3 examples/phase3/build_catalog.py "$catalog_dir"
DEVSECOPS_WORKER_ENROLLMENT=$(sed -n 's/^FIXTURE_WORKER_TOKEN=//p' .env)
export DEVSECOPS_WORKER_ENROLLMENT
exec 9<"$catalog_dir/catalog.json"
find "$catalog_dir" -maxdepth 1 -type f -delete
rmdir "$catalog_dir"
trap - EXIT
exec python3 services/worker/runner.py --profile trusted-fixture --catalog /proc/self/fd/9 \
  --ca infra/nginx/certs/localhost.crt "$@"
