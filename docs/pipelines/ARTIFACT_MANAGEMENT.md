# Artifact Management & Provenance

**DevSecOps Project** stores and serves execution outputs—build packages, scanner reports, and CycloneDX/SPDX SBOMs—through strict size, filename, digest, and expiration guarantees (`execution_artifacts` in `pipelines/models.py`).

## Security Controls on Ingestion & Download

1. **GitHub Artifact Download Hardening (`github_reconcile.py` & `worker_api.py`):**
   - Filenames must match strict pattern `^[A-Za-z0-9][A-Za-z0-9_.-]{0,140}$` (`SAFE_ARTIFACT`).
   - ZIP archives downloaded from GitHub Actions undergo explicit zip-slip traversal checks (`..`, leading `/`, backslashes rejected) and decompression size ceilings before parsing JSON reports.
2. **Cryptographic Digest & Provenance (`manifest.json`):**
   - Every GitHub Actions scanner upload stores `manifest.json` recording `scanner`, `version`, `image_digest`, and built OCI `subject_digest`.
   - `execution_artifacts` persists SHA-256 checksums, MIME/kind metadata (`sbom`, `report`, `build`, `logs`), byte length (`<= 2 MiB` broker inline cap for local fixture uploads), and `stage_id` linkage.
3. **Expiration & Access Control (`GET /projects/{project_id}/executions/{run_id}/artifacts/{artifact_id}`):**
   - Every artifact carries an `expires_at` lifetime enforced on read/download and MCP `release_artifacts` queries (`expires_at > now()`).
   - Downloads enforce workspace + `ScopedProject` authorization with `X-Content-Type-Options: nosniff` and safe `Content-Disposition` headers.

