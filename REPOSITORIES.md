# Repository Integrations — DevSecOps Project

Repository access, snapshot detection, and webhook synchronization run behind the isolated `source` and `vault` trust boundary so credentials never enter the web frontend, execution sandboxes, or AI prompt context. For detailed operational guides, see:

- [docs/integrations/GITHUB_APP_SETUP.md](docs/integrations/GITHUB_APP_SETUP.md)
- [docs/integrations/GITLAB_SETUP.md](docs/integrations/GITLAB_SETUP.md)
- [docs/integrations/WEBHOOKS.md](docs/integrations/WEBHOOKS.md)
- [docs/integrations/PROVIDER_PERMISSIONS.md](docs/integrations/PROVIDER_PERMISSIONS.md)

## Implemented Provider Capabilities

| Capability | GitHub (`github`) | GitLab (`gitlab`) |
| --- | --- | --- |
| **Credential Types** | GitHub App installation (PEM private key + App ID + Installation ID) or Personal Access Token (PAT) | Group/Project/Personal Access Token (`api` / `read_repository` / `write_repository`) |
| **Storage Boundary** | AES-256-GCM encrypted in `vault`, bound to `(integration, organization_id, connection_id)` | AES-256-GCM encrypted in `vault`, bound to `(integration, organization_id, connection_id)` |
| **Repository Discovery & Branches** | `GET /repository-search`, `GET /repository-branches`, `GET /repository-branch`, commit lookup | `GET /repository-search`, `GET /repository-branches`, `GET /repository-branch`, commit lookup |
| **Bounded Snapshot Detection** | Tarball streamed in memory (`24 MiB` compressed / `96 MiB` expanded / `8000` files max); no disk clone in API | Tarball streamed in memory within identical bounded snapshot limits |
| **Detected Stack** | Languages (`JS/TS`, `Python`, `Go`, `Java`, `Static`), manifests, lockfiles (`npm`, `pnpm`, `Yarn`, `uv`, `Poetry`, `Go modules`), Dockerfiles, Compose, `.env.example` variable extraction | Same deterministic detector v2.0.0 |
| **Webhook Ingress** | `POST /webhooks/github` (`X-Hub-Signature-256` HMAC-SHA256 verified inside `vault`, deduplicated in `github_app_deliveries` / `webhook_deliveries`) | `POST /webhooks/gitlab` (`X-Gitlab-Token` timing-safe verified inside `vault`) |
| **Native Workflow Sync & Dispatch** | Push `.github/workflows/devsecops.yml` via PR or direct commit (`[skip ci]`), trigger `workflow_dispatch`, reconcile jobs/logs/artifacts | YAML exported via `POST /pipeline/export` (`gitlab-ci`); native live execution reconciliation is not yet implemented |
| **Remediation Branch & PRs** | Creates isolated `remediation-<proposal_id>` branch, commits verified diff (`[skip ci]`), opens Pull Request | Transport contract implemented for commits & Merge Requests (`providers.py`); live external MR qualification pending |

## Security Guarantees

- Credentials submitted through `POST /connections` are immediately sealed by `vault` and discarded from HTTP logs and API responses (`has_key` / `token_hint` only).
- Webhook signatures are validated before payload parsing; duplicate delivery IDs are rejected/recorded idempotently.
- Snapshot detection strictly ignores `.env`, `.env.local`, and hidden credential files (inspecting only `.env.example`, `.env.template`, `.env.sample`, manifests, source extensions, Dockerfiles, and `.github/workflows/*.{yml,yaml}`).
