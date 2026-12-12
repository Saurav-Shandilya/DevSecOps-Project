# Deployment design

Phase 7 implements and validates target adapters. Deployment commands will be published with verified infrastructure.

| Target | Adapter and prerequisites |
| --- | --- |
| Local Docker | Dedicated authorized host or VM, scoped rollout controller, reachable registry or verified local artifact, loopback or private network by default |
| Docker Compose | Enrolled host, approved service definition and volumes, narrowly scoped controller identity, immutable image and safe runtime injection |
| AWS EC2 and ECR | Isolated test account or sandbox, scoped AWS IAM role for ECR and EC2/SSM, pre-enrolled instance, approved networking and registry |
| Kubernetes | Authorized namespace, workload identity and namespace-scoped RBAC, registered rollout strategy, registry and health endpoints |
| Custom server | Enrolled, operator-managed controller implementing fixed rollout, inspect, health and rollback operations with authenticated identity |

Use read-only preflight to check target identity, registry access, TLS and health configuration, expected capabilities, and credential scope. Bind results to the target configuration revision and expire them. Record desired deployment state before calling an external system and reconcile an uncertain outcome by provider operation identity. A deployment pins artifact digest, source SHA, target and configuration version. Before rolling out, enforce current policy, protected-branch rules, current secret leases and approval. Use a separate protected controller identity.

Enforce valid domain/health configuration, resource bounds and the supported release strategy for each adapter. Health checks are bounded and scoped to the enrolled target. Record rollout ID, observed digest, readiness outcome, elapsed time and verified URL. A rollback selects the known-good immutable release and a still-eligible configuration, validates current credentials and approval, and performs verification again. Changing runtime variables creates a new configuration; a compatible verified artifact can be redeployed by digest without a source change.

Production readiness also requires a TLS/Nginx edge, monitored service identities, dependency pinning, private service networking, isolated execution pools, backups and practical restore evidence for database, object store and keys. The delivery plan records which credentials, target checks and runbooks are due in each phase.

The Phase 1 development environment serves the dashboard on loopback HTTPS. [README.md](README.md) contains the verified local startup and shutdown commands. The deployment targets above apply to customer applications in later phases.

## GitHub Actions deployment boundary

Managed Actions workflows collect CI evidence and an artifact inventory. The backend keeps production dispatch and production vault synchronization blocked until an approved GitHub workload identity can be bound to the reviewed commit, workflow version, artifact digest, environment and enrolled target. Qualification must include a manual GitHub dispatch that lacks that backend grant and a permitted rollout with health and rollback evidence. Check the [migration report](docs/github-actions-byo-report.md) for current acceptance.
