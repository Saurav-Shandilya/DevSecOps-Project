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

Managed Actions workflows generate 8 executable phases including packaging (`inventory.json`) and conditional `deploy` jobs (`permissions: id-token: write`, GitHub `environment`). Before a GitHub deployment job receives short-lived runtime authorization (`POST /api/v1/deployments/github/authorize`), it must exchange a GitHub Actions OIDC RS256 JWT validated against GitHub JWKS, expected audience, `iss`, `exp`, `nbf`, and single-use `jti` anti-replay, bound to the approved organization, project, repository, external repository ID, commit SHA, workflow blob ref, provider run ID, run attempt, release ID, artifact/image digest, target, environment, configuration ID, and approved action after independent manager approval and mandatory scanner coverage checks. Direct manual workflow dispatch without an approved deployment lease is denied (`403`). Repository administrators possessing independent out-of-band cloud or runner credentials remain an explicit external trust boundary. Health results are reported back via Bearer lease at `POST /api/v1/deployments/github/report`. Live production deployment against an external Kubernetes/cloud target remains externally blocked until real GitHub App credentials and an isolated target environment are provisioned. Check the [migration report](docs/github-actions-byo-report.md) for current acceptance.
