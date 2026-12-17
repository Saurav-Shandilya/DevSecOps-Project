# Example: Go Project (`GoTask-API`)

Complete walkthrough demonstrating how **DevSecOps Project** analyzes, generates, runs, diagnoses, and remediates a Go HTTP service—grounded in `https://github.com/Saurav-Shandilya/GoTask-API` and the repository's `examples/phase3/go/` fixture.

## 1. Repository Import & Automated Detection

When attaching `Saurav-Shandilya/GoTask-API` (`main` branch):
- **Detector v2.0.0** inspects `go.mod`, `*.go`, and `Dockerfile` (without executing untrusted code).
- **Detected Stack:** Language `Go` (`golang:1.22-bookworm` matching `go.mod`), Build command `go build ./...`, Test command `go test ./...`.
- **Variables:** Any keys declared in `.env.example` or inspected `os.Getenv("...")` calls appear in the onboarding variables grid for masked configuration.

## 2. Synthesized 8-Phase Go Pipeline

Pipeline Builder automatically selects Go-specific checks alongside baseline OSS security:
- **Phase 1:** `Resolve pinned source` (`checkout`)
- **Phase 2:** `Build` (`golang:1.22-bookworm`: `go build ./...`)
- **Phase 3:** `Test` (`go test ./...`)
- **Phase 4 (Parallel):** `Gitleaks` (secrets) · `Semgrep` (Go SAST) · `Gosec 2.22.11` (`gosec -fmt=json ./...`) · `Trivy fs` · `Grype fs`
- **Phase 5 (Parallel if `Dockerfile` exists):** `Hadolint v2.14.0` · `Trivy image` · `Grype image`
- **Phase 6:** `OWASP ZAP (passive)` against built container
- **Phase 7:** `Syft SBOM` (CycloneDX + SPDX) · `Collect local outputs`

![Go 1.22 Pipeline Builder](../screenshots/github-byo/pipeline-go-122-builder.png)

## 3. Failure Diagnosis & Governed PR Remediation

- If `Hadolint` flags `DL3000` (`WORKDIR app` instead of `WORKDIR /app`) or `Gosec` / `Semgrep` flags a Go issue or `go build` fails:
  1. Stage failure report surfaces failing GitHub step(s) + job log backfill.
  2. Launching **Stage-Fix Agent** (`build`, `code`, or `security`) cites exact log line and pinned Go/Dockerfile lines.
  3. Clicking **Launch Remediation** drafts an exact line diff, prompts approval in Approval Center, commits to `remediation-<id>` with `[skip ci]`, and opens a GitHub Pull Request verified by a fresh Actions rerun.

