# Known Limitations

This document records verified technical constraints, incomplete integrations, and operational boundaries observed in the repository.

## 1. Execution & CI Provider Limitations

- **GitHub Actions Primary Live Focus:** Full remote workflow synchronization, dispatch, webhook correlation, job-log backfill, ZIP artifact normalization, and remediation Pull Request reconciliation target **GitHub** (`github_api.py`, `github_reconcile.py`). While `.gitlab-ci.yml` generation and GitLab REST transport adapters exist, remote GitLab runner reconciliation is partial.
- **No Cloud Cluster Auto-Deployer Yet:** `delivery_targets`, `delivery_deployments`, and GitHub OIDC authorization checks are enforced in the ledger and broker contracts, but automated remote Terraform, ECS, or Kubernetes rollout drivers are not yet implemented.
- **Fixture Worker Profile Constraints:** Local offline execution (`services/worker/runner.py`) runs against admitted synthetic fixtures or pinned local builds, not arbitrary unverified host Docker daemons without isolation setup.

## 2. AI & Remediation Limitations

- **Remediation Scope Boundaries:**
  - `pinned_repository_file` inspects bounded files (`<= 24 KB` archive member for fixtures; `480` char excerpt; whitelisted source extensions + `Dockerfile`, rejecting hidden files or paths containing `credential|secret|passwd|private`).
  - Automatic secret-finding remediation can propose code/config removals, while **live secret rotation** against upstream SaaS/cloud providers is intentionally out of scope without explicit provider rotation webhooks.
- **Local Ollama Container Removed from Compose:** The built-in `ollama` container was removed from `compose.yaml`. Users wishing to run local models must run Ollama or LM Studio on the host (or private network) and add its origin to `AI_LOCAL_MODEL_ORIGINS` (e.g., `http://host.docker.internal:11434`).
- **Context & Token Ceilings:** Gateway enforcement limits `instruction <= 4000` chars, `data <= 16000` chars, `output_schema <= 12000` chars, and `output_tokens` between `192` and `2048` (`contracts.py`, `gateway.py`). Large multi-hundred-line files must be targeted via failing log locations.

## 3. Infrastructure & Environment Constraints

- **Development Self-Signed TLS:** `setup-dev.sh` / `setup-dev.ps1` create self-signed RSA certificates for `localhost`. Production custom domains require ACME / Let's Encrypt or cloud load-balancer TLS termination (see `docs/deployment/HTTPS_CONFIGURATION.md`).
- **Artifact & Memory Retention:** Execution artifacts and AI memory documents carry explicit `expires_at` lifetimes enforced in PostgreSQL queries (`execution_artifacts`, `ai_documents`).
- **No Repository License File:** There is currently no `LICENSE` file in the root directory.
- **Sandbox Execution Environment Note:** While authoring documentation, Python/Node/Docker CLI execution and outbound internet probes (`https://3.108.172.154:8443/`) could not run inside this agent's isolated Windows sandbox; CI build checks were observed directly from the user's `.github/workflows/deploy-ec2.yml` logs.

