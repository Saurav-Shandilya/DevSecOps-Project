# Project Onboarding & Stack Detection

Once a repository and branch are selected, **Detector v2.0.0** inspects manifests, lockfiles, Dockerfiles, and source entry points to populate **Step 2: Configure Project**.

![Project Detection](../screenshots/phase2/project-detection.png)

## Supported Languages & Frameworks Detected

Verified in [services/api/devsecops/repositories/detection.py](../../services/api/devsecops/repositories/detection.py):

| Language | Manifests & Indicators Inspected | Detected Package Managers / Frameworks |
| --- | --- | --- |
| **Go** | `go.mod`, `go.sum`, `*.go` | Go modules; Go version inferred from `go.mod` (`golang:1.22-bookworm`, etc.) |
| **JavaScript / TypeScript** | `package.json`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `tsconfig.json`, `vite.config.*`, `next.config.*` | `npm`, `pnpm`, `Yarn`; React, Vite, Next.js, Express |
| **Python** | `pyproject.toml`, `requirements.txt`, `Pipfile`, `setup.py`, `uv.lock`, `poetry.lock`, `manage.py`, `pytest.ini` | `pip`, `uv`, `Poetry`; FastAPI, Flask, Django |
| **Java** | `pom.xml`, `build.gradle`, `build.gradle.kts`, `gradle.properties` | Maven, Gradle |
| **Containers & Services** | `Dockerfile*`, `*.Dockerfile`, `compose.yml`, `compose.yaml`, `docker-compose.yml` | Service graph, exposed ports, preview health paths |

## Overriding Build & Runtime Configuration

In Step 2 (`PUT /onboarding/build`), every automatically suggested field remains editable:
- **Runtime / Image:** e.g., Go `1.22`, Node `22`, Python `3.12`
- **Build Command:** e.g., `go build ./...`, `npm run build`
- **Test Command:** e.g., `go test ./...`, `pytest`, `npm test`
- **Root Directory & Dockerfile Path:** Relative sub-path for build and container scanners (`Hadolint`, `Trivy image`, `Grype image`, `OWASP ZAP`).
- **Configuration Versions:** Publishing (`POST /onboarding/publish`) creates an immutable `configuration_versions` snapshot linked to future pipeline runs.

