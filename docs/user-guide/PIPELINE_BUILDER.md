# Visual Pipeline Builder

**Step 3: Generate Pipeline** (`apps/web/src/pipelines/builder.tsx`) turns detected repository capabilities into an interactive, editable Directed Acyclic Graph (DAG) backed by `pipeline_definitions` and `pipeline_versions`.

![Go 1.22 Pipeline Builder](../screenshots/github-byo/pipeline-go-122-builder.png)

## Dual-View Authoring

1. **Preview & Edit (React Flow Canvas):**
   - Visualizes all stages across the eight logical phases (`Initialization`, `Build`, `Test`, `Source Security`, `Container Security`, `Dynamic Security`, `Packaging`, `Deployment`).
   - **Stage Library (Left Rail):** Filter and add/remove optional scanners (`Semgrep`, `Bandit`, `Gosec`, `Gitleaks`, `Trivy`, `Grype`, `Hadolint`, `Syft`, `OWASP ZAP`, `Snyk`) or custom build/test/deploy nodes. Mandatory initialization (`Resolve pinned source`) remains locked.
   - **Stage Inspector (Right Rail):** Adjust stage name, timeout (`seconds`), retry count, execution condition, and variable references (`POST /pipeline/validate`).
2. **Generated YAML (Monaco Editor):**
   - Displays the exact serialized `.github/workflows/devsecops.yml` (or `.gitlab-ci.yml` via exporter) with real-time `actionlint 1.7.12` diagnostics returned from the backend.
   - Clicking **Save pipeline** commits an immutable `pipeline_versions` snapshot ready for GitHub Actions launch or local fixture execution.

