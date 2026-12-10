# Platform contracts

The Phase 1 FastAPI application publishes its implemented OpenAPI contract at `GET /api/v1/openapi.json`. Public endpoints use the `/api/v1` prefix and the web client defines the corresponding typed inputs and responses in [api.ts](../../apps/web/src/api.ts). [API.md](../../API.md) records the current endpoint behavior and the future REST, worker, and event contracts.

Compose routes the browser and API through a single HTTPS origin. Nginx forwards WebSocket upgrades so future execution streams can keep the same origin and identity boundary. The durable job, event and WebSocket schemas land with execution in Phase 3.

[secret-lease.schema.json](secret-lease.schema.json) defines the proposed typed request for future workers. The coordinator must bind it to a live fenced attempt and the same organization, project, environment, configuration snapshot, workload identity, requested versions, purpose, and audience. The broker must validate current policy and reject revoked values, missing requirements, incompatible availability, expired requests, and reused grants before decryption. Metadata-only versions that share a revoked stored value are ineligible. Phase 2 publishes the contract and records references and revocation state. Lease issuance, redemption, BuildKit injection, and runtime delivery are scheduled with execution and deployment.
