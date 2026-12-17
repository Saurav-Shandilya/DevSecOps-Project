# The 8 Logical Pipeline Phases & Stages

DevSecOps Project structures pipelines cleanly into eight logical phases so security gates and operational controls remain predictable across all languages.

| Phase # | Phase Name | Purpose | Parallelism & Dependencies |
| --- | --- | --- | --- |
| **1** | **Initialization** | Checkout pinned commit SHA, configure language runtime, restore toolchains | Sequential root node |
| **2** | **Build** | Compile binaries/assets, verify Docker buildability if configured | Depends on Phase 1 |
| **3** | **Automated Testing** | Run unit & integration test suites (`pytest`, `go test`, `vitest`, `mvn test`) | Runs after Build |
| **4** | **Source Security** | SAST (`Semgrep`, `Bandit`, `Gosec`), Secrets (`Gitleaks`), SCA (`Trivy fs`, `Grype fs`, optional `Snyk`) | **Parallel fan-out** after Phase 1/2 |
| **5** | **Container Security** | Lint `Dockerfile` (`Hadolint`), build OCI archive & scan (`Trivy image`, `Grype image`) | **Parallel fan-out** (when `Dockerfile` present) |
| **6** | **Dynamic Security** | Launch container locally, wait for health path, run `OWASP ZAP (passive)` | Runs after Phase 5 / image build |
| **7** | **Packaging & Release** | Synthesize CycloneDX + SPDX SBOMs (`Syft`) & collect run artifact inventory (`Collect local outputs`) | Aggregates Phase 2–6 outputs (`if: ${{ !cancelled() }}` upload handling) |
| **8** | **Deployment** | Verify GitHub OIDC token + target approval & run post-deploy HTTP probe checks | Gated on Phases 1–7 + Human Delivery Approval |

