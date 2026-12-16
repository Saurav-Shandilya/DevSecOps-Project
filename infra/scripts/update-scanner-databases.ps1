Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

docker run --rm --mount type=volume,source=devsecops-security-db,target=/scanner-db `
  aquasec/trivy:0.67.2@sha256:e2b22eac59c02003d8749f5b8d9bd073b62e30fefaef5b7c8371204e0a4b0c08 `
  image --cache-dir /scanner-db/trivy --db-repository ghcr.io/aquasecurity/trivy-db:2 `
  --timeout 12m --download-db-only --no-progress
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

docker run --rm --mount type=volume,source=devsecops-security-db,target=/scanner-db `
  -e GRYPE_DB_CACHE_DIR=/scanner-db/grype `
  anchore/grype:v0.121.3@sha256:13113eeceab017260370cf540e1d25442c59665fd07d1b09b66d63bb0c282887 db update
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

docker run --rm --network none --user 0 --entrypoint /bin/chmod `
  --mount type=volume,source=devsecops-security-db,target=/scanner-db `
  devsecops-scanners:phase4 -R a+rX /scanner-db
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

