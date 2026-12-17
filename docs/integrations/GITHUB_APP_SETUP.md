# GitHub App & Token Setup Guide

Connecting **GitHub** unlocks repository browsing, branch inspection, automated `.github/workflows/devsecops.yml` synchronization, workflow dispatch, log backfill, artifact ingestion, and remediation Pull Requests.

## Option 1: GitHub App Installation (Recommended for Teams)

1. Create a **GitHub App** in GitHub (`Settings -> Developer settings -> GitHub Apps -> New GitHub App`).
2. Configure **Repository Permissions**:
   - **Contents:** Read and write *(read archives/files; push workflow & remediation branches)*
   - **Actions:** Read and write *(trigger `workflow_dispatch`, fetch job logs, cancel/rerun jobs)*
   - **Workflows:** Read and write *(push or update `.github/workflows/devsecops.yml`)*
   - **Pull requests:** Read and write *(create workflow review PRs & remediation PRs)*
   - **Secrets & Variables:** Read and write *(seal encrypted project variables onto repository environments)*
   - **Metadata:** Read-only *(mandatory baseline)*
   - **Commit statuses / Checks:** Read *(reconcile workflow job outcomes)*
3. Subscribe to **Webhook Events** (if `WEBHOOK_PUBLIC_ORIGIN` is reachable):
   - `workflow_run`, `workflow_job`, `check_run`, `pull_request`, `push`, `installation`
   - Webhook URL: `https://<your-domain-or-ip>:8443/webhooks/github`
4. Generate a **Private Key (`.pem`)**, install the App on target repositories, and record the **App ID** and **Installation ID**.
5. In DevSecOps Project (**Workspace -> Repositories -> Connect GitHub**), paste the App ID, Installation ID, PEM key, and Webhook Secret. All secrets are sealed immediately inside `vault`.

## Option 2: Personal Access Token (Quick Individual Setup)

- **Classic PAT Scopes:** Select `repo`, `workflow`, and `admin:repo_hook`.
- **Fine-Grained PAT:** Grant Read & Write for **Contents**, **Workflows**, **Actions**, **Pull Requests**, **Secrets**, **Variables**, and **Webhooks**.

Click **Verify** to confirm live GitHub API connectivity before importing repositories.

