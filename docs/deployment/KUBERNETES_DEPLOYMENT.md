# Kubernetes Deployment Architecture (Planned Topology)

> **Implementation Status:** **`Planned`** — No Helm charts or Kubernetes YAML manifests currently exist in the repository (`infra/` contains Docker Compose & Nginx configs). This guide defines the direct architectural mapping when migrating from Docker Compose to Kubernetes.

## Container-to-Workload Mapping

| Compose Service | Kubernetes Workload Type | Notes & Scaling Behavior |
| --- | --- | --- |
| `web` (Nginx + SPA) | `Deployment` + `Ingress` (TLS) | Stateless replicas behind Ingress / ALB; keep `/api/` SSE proxy buffering off (`proxy_buffering off`). |
| `api` | `Deployment` (HPA-capable) | Stateless workers once `ai_tasks` and `redis` pubsub handle concurrency; enable sticky-free cookie auth (`PostgreSQL` sessions). |
| `vault` / `source` / `ai-gateway` | Dedicated `Deployments` + strict `NetworkPolicy` | Mirror Compose isolation: only `source` egresses to SCM hosts; only `ai-gateway` egresses to approved LLM origins; neither holds `postgres` credentials. |
| `remediation-writer` | `StatefulSet` (`ReadWriteOnce` PVC) | Mounts `/repository-data` persistent volume for isolated bare Git index operations (1 replica unless backed by shared Git storage). |
| `ai-worker` | `Deployment` | Scales horizontally cleanly because `ai_tasks` row claiming uses PostgreSQL locking (`SKIP LOCKED`). |
| `migrate` | Kubernetes `Job` (`helm hook: pre-upgrade`) | Executes `alembic upgrade head` once prior to `api` rollout. |
| `postgres` / `redis` | Managed RDS PostgreSQL 18 (`pgvector`) + ElastiCache Redis 7.4 (or Bitnami/CloudNativePG) | Recommended over bare containers in multi-node production clusters. |

## Mandatory Kubernetes `NetworkPolicy` Boundaries

Replicate the five Compose network boundaries strictly:
1. Deny all ingress to `postgres` / `redis` except from `api`, `executor`, `ai-worker`, and `migrate`.
2. Deny all egress from `vault` except ClusterDNS (`53`) if needed (zero internet access).
3. Restrict external internet egress exclusively to `source` (GitHub/GitLab IPs) and `ai-gateway` (LLM provider domains).

