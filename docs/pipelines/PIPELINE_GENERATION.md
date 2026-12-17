# Automated Pipeline Generation Engine

Pipeline synthesis (`generate()` in [services/api/devsecops/pipelines/graph.py](../../services/api/devsecops/pipelines/graph.py) paired with [scanning/catalog.py](../../services/api/devsecops/scanning/catalog.py)) adapts generated stages strictly to what **Detector v2.0.0** actually observed in the repository—avoiding bloated boilerplate jobs for absent languages.

## Deterministic Stage Selection Rules

| Detected Signal (`DetectionReport`) | Stages Generated Automatically | Phase |
| --- | --- | --- |
| Every repository | `Resolve pinned source` (`checkout`) | Phase 1 (Mandatory root) |
| Lockfile / manifest present (`package.json`, `go.mod`, `pyproject.toml`, `pom.xml`) | `Dependency installation` / build tool restore | Phase 1 |
| Build command inferred (`go build`, `npm run build`, Maven/Gradle) | `Build` stage using detected runtime image (e.g., `golang:1.22-bookworm`, `node:22`, `python:3.12`) | Phase 2 |
| Test command / framework detected (`go test`, `pytest`, `vitest`) | `Test` stage collecting structured pass/fail counts | Phase 3 |
| Every source tree | `Gitleaks` secret scanner (`--redact=100`, `--ignore-gitleaks-allow`) | Phase 4 |
| Application framework or language code (`Go`, `Python`, `JS/TS`, `Java`) | `Semgrep` SAST (`semgrep/semgrep:1.145.0`) | Phase 4 |
| `python` / `FastAPI` / `Django` / `Flask` detected | `Bandit` Python SAST (`bandit==1.9.2`) | Phase 4 |
| `go` / `go.mod` detected | `Gosec` Go SAST (`securego/gosec:2.22.11`) | Phase 4 |
| Dependency manifests present | `Trivy filesystem` (`0.67.2`), `Grype filesystem` (`0.121.3`), and `Syft SBOM` (`v1.54.1`) | Phases 4 & 7 |
| One or more `Dockerfile`s detected (`<= 8`) | `Hadolint` per Dockerfile + `Trivy image` + `Grype image` | Phase 5 |
| Web framework (`FastAPI`, `Flask`, `Django`, `Express`, `React`, `Vite`, `Next.js`) + container | `OWASP ZAP (passive)` against local ephemeral preview container | Phase 6 |
| Packaging enabled | `Collect local outputs` (artifact & report inventory) | Phase 7 |
| Delivery target configured | `Deployment` (gated on approval & OIDC verification) | Phase 8 |

