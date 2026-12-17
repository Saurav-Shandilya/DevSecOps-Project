# Trust Boundaries & Network Segmentation

**DevSecOps Project** divides its Docker Compose deployment into five distinct network zones and explicitly restricts Linux kernel capabilities (`cap_drop: [ALL]`) on backend containers in [compose.yaml](../../compose.yaml).

## Docker Compose Network Zones

| Network | `internal` Flag | Connected Containers | Security Rationale |
| --- | --- | --- | --- |
| `edge` | External-facing | `web` (port `8443` host-mapped) | Only Nginx listens to host/public network traffic; backend containers have zero host port bindings. |
| `services` | Internal (`true`) | `web`, `api`, `vault`, `source`, `remediation-writer`, `executor`, `ai-gateway`, `ai-worker` | Isolates east-west microservice RPCs; every hop requires service-specific bearer auth (`internal.py`). |
| `data` | Internal (`true`) | `postgres`, `redis`, `migrate`, `api`, `executor`, `ai-worker` (`delivery-broker`) | **`vault`, `source`, `ai-gateway`, and `remediation-writer` have ZERO database or Redis access**, preventing SSRF or secret-broker compromise from reading/modifying tenant SQL state. |
| `source-egress` | External egress enabled | `source` | Only `source` can make outbound requests to `api.github.com` / GitLab hosts. |
| `model-egress` | External egress enabled | `ai-gateway` | Only `ai-gateway` can reach configured LLM endpoints after SSRF & IP allowlist checks (`providers.py`). |

## SSRF & Hostile Target Defense (`agents/providers.py`)

When configuring a BYO AI provider, `endpoint()` and `approved_address()` reject:
- Unapproved ports (only `{None, 443, 11434, 1234, 8080, 8443}` permitted)
- Credentials in URLs, query parameters, fragments, backslashes, whitespace, or `..` traversal
- Link-local, multicast, unspecified, reserved IPs, and cloud metadata IPs (`100.100.100.200`, `168.63.129.16`, `fd00:ec2::254`, `fd20:ce::254`, AWS EC2 IMDSv2 link-local space)
- Local/loopback private IPs unless explicitly configured via `LOCAL_PROVIDERS` / `AI_LOCAL_MODEL_ORIGINS`

## Untrusted Git & Archive Boundaries

- `detection.py`: Pure in-memory tar inspection capped at `24 MiB` compressed / `96 MiB` expanded / `8000` files.
- `remediation-writer`: Operates inside isolated bare Git storage (`REMEDIATION_REPOSITORIES`) with temporary Git indexes—never checking out untrusted trees directly into executable application directories.

