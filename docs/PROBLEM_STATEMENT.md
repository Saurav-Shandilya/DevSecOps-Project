# Problem Statement

Modern software delivery requires combining build automation, unit/integration testing, static code analysis, secret detection, software composition analysis (SCA), SBOM synthesis, container hardening, and runtime security validation. While individual open-source tools exist for each step, integrating and operating them cleanly across repositories creates ten compounding engineering problems:

1. **Repetitive CI/CD Configuration:** Teams repeatedly hand-craft complex YAML files per repository (`checkout`, runtime versions, cache keys, tool flags, artifact uploads) and debug brittle syntax drift.
2. **Fragmented Security Tooling:** `Semgrep`, `Bandit`, `Gosec`, `Gitleaks`, `Trivy`, `Grype`, `Hadolint`, `Syft`, and `OWASP ZAP` each emit bespoke JSON or SARIF formats with inconsistent severity labels (`warn`, `error`, `negligible`) and overlapping dependency alerts.
3. **Silent Coverage Blind Spots:** When a scanner skips an unmodified check, fails mid-job, or runs with stale vulnerability databases, naive CI pipelines may still look green or hide reduced scanner coverage.
4. **Slow Failure Triage:** Investigating failed builds or broken tests forces developers to leave their review context, download raw CI logs, locate failing commit files, and search past commits manually.
5. **Lack of Cross-Run Causal Context:** Existing CI dashboards rarely connect a failing build or high-severity finding to historical regressions, previous passing SHAs, or previously verified fixes in the same project.
6. **Unsafe AI Code Fixes:** Passing unredacted logs, `.env` secrets, or full source trees directly to hosted LLMs introduces data-leakage risk, while applying LLM-generated code directly to `main` bypasses code review and organizational policy.
7. **Unverified Remediations ("Fixed in Theory"):** Standard issue bots open patches without checking whether the patched commit actually compiles, passes unchanged assertions, and retains comparable scanner coverage before declaring an issue closed.
8. **Credential Sprawl:** Storing GitHub PATs, deployment keys, or AI API keys in plain database tables or passing them directly into build containers dramatically expands blast radius.
9. **Multi-Tenant Isolation Gaps:** Sharing runner pools, vector memory stores, or webhook receivers across teams without strict organization and project scoping invites cross-tenant data leakage.
10. **Inconsistent Governance Across Developer Environments:** Teams operating across macOS, Linux, and Windows need deterministic workflows, uniform policy gates, and reproducible local + remote verification without custom setup fragility.

**DevSecOps Project** directly addresses each of these ten challenges through deterministic onboarding, unified scanner contracts, bounded MCP/RAG investigation, and cryptographically bound human remediation approvals.

