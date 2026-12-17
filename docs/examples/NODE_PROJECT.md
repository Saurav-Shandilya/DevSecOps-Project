# Example: Node.js / TypeScript Project

Walkthrough based on [examples/phase3/node/](../../examples/phase3/node/) and `apps/web` patterns showing how **DevSecOps Project** detects and secures JavaScript/TypeScript repositories.

## 1. Detection & Manifest Analysis

- Inspects `package.json`, `package-lock.json` / `pnpm-lock.yaml` / `yarn.lock`, `tsconfig.json`, and framework configs (`vite.config.*`, `next.config.*`).
- Extracts `scripts.build`, `scripts.test`, lockfile manager (`npm`, `pnpm`, `Yarn`), and environment keys from `process.env.*` or `import.meta.env.*`.

## 2. Generated Stages & Scanners

- **Build & Test:** Uses matching `node:22` container running clean `npm ci`, type-checking/build, and unit tests (`vitest`, `jest`).
- **Security Scanners Selected:** `Gitleaks` + `Semgrep` (JS/TS rules) + `Trivy fs` & `Grype fs` (npm lockfile CVEs) + `Syft SBOM` + container checks (`Hadolint`, `Trivy image`, `Grype image`, `OWASP ZAP`) when a `Dockerfile` is present.

## 3. Dependency Vulnerability Remediation Example

As verified in [docs/evidence/phase6/dependency.json](../evidence/phase6/dependency.json) and `phase6-remediation.md`:
- When `Trivy` reported vulnerabilities against outdated `lodash 4.17.20`, the remediation workflow validated an upgrade to `4.18.1` inside the existing semver range, verified lockfile integrity, obtained approval, regenerated SBOMs via `Syft`, and verified via `Trivy` & `Grype` that critical/high finding counts dropped cleanly.

