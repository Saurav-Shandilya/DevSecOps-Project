# Workflow Synchronization Architecture

`services/api/devsecops/pipelines/github_api.py` and `repositories/github_actions.py` synchronize generated workflows safely into target GitHub repositories while guarding against overwrites and infinite CI loops.

## Immutable Workflow Revisions (`github_workflow_revisions`)

Every prepared workflow export captures:
- `pipeline_version_id`
- `branch`, `base_commit`, and `base_blob` (existing `.github/workflows/devsecops.yml` SHA if present)
- `yaml` text & cryptographic `digest` (`sha256`)
- Selected `runner` (`github-hosted` vs. `self-hosted`) and `unavailable` warnings

If upstream `.github/workflows/devsecops.yml` changed on GitHub between **Prepare** and **Synchronize**, the platform detects the `base_blob` mismatch and requires explicit confirmation (`replace_existing: true`) rather than silently overwriting teammate edits.

## Synchronization Strategies

| Mode | API Request Flag | GitHub Behavior | Duplicate Run Protection |
| --- | --- | --- | --- |
| **Direct Push & Run** | `direct_push: true` | Commits `.github/workflows/devsecops.yml` straight to target branch, immediately dispatches `workflow_dispatch`, and creates tracked `Run` | Commit message includes **`[skip ci]`** + workflow `paths-ignore: ['.github/workflows/**']` ensures only the explicit `workflow_dispatch` executes |
| **Pull Request Review** | `direct_push: false` | Creates branch `devsecops-workflow-<short-id>`, commits YAML (`[skip ci]`), opens Pull Request with diff | Prevents running unreviewed workflow edits on `main` |

## Encrypted Secrets Sync (`POST /pipeline/github/variables/{environment}`)

Project variables marked `is_secret=True` are fetched from `vault`, encrypted client-side in `source` using GitHub's repository Libsodium public key (`PyNaCl` `SealedBox`), and pushed directly via GitHub Actions Secrets APIs (`github_variable_synchronizations`).

