# Provider Permissions Matrix

Exact minimum permissions required for each integrated source-control feature without requesting overly broad account rights.

## GitHub Permissions Breakdown

| Platform Operation | GitHub App Permission | Classic PAT Scope | Fine-Grained PAT Permission |
| --- | --- | --- | --- |
| Discover org/user repositories & branches | `Metadata: Read` + `Contents: Read` | `repo` | `Contents: Read` |
| Stream tarball for Detector v2.0.0 | `Contents: Read` | `repo` | `Contents: Read` |
| Commit `.github/workflows/devsecops.yml` | `Contents: R/W` + `Workflows: R/W` | `repo` + `workflow` | `Contents: R/W` + `Workflows: R/W` |
| Trigger `workflow_dispatch`, cancel, rerun, fetch logs & artifacts | `Actions: R/W` + `Checks: Read` | `repo` + `workflow` | `Actions: R/W` |
| Sync encrypted env secrets/variables | `Secrets: R/W` + `Variables: R/W` | `repo` | `Secrets: R/W` + `Variables: R/W` |
| Create isolated `remediation-*` branches & PRs | `Contents: R/W` + `Pull requests: R/W` | `repo` | `Contents: R/W` + `Pull requests: R/W` |
| Register/manage repository webhooks | `Webhooks` (App config) | `admin:repo_hook` | `Webhooks: R/W` |

## GitLab Permissions Breakdown

- **`read_repository`:** Required for repo detection tarballs and reading base files.
- **`write_repository`:** Required for committing remediation branches.
- **`api`:** Required for searching repositories, syncing project webhooks, reading commit SHAs, and creating Merge Requests.

