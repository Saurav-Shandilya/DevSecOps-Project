# Repository working agreement

## Phase gates

- Work from [PLAN.md](PLAN.md). Phases 1–4 have implementation approval. Stop at the Phase 4 review gate and obtain explicit approval before starting Phase 5.
- Preserve existing behavior and migrations. Update the architecture or contract when an approved change affects a trust boundary, public behavior, or the data model.
- A phase report must list implemented features, changed files, architecture decisions, commands, test results, known limitations and external blockers, pending requirements, and the status of each acceptance check. Label checks as passed, failed, blocked, or pending and include evidence for passed checks.

## Implementation boundaries

- Keep public APIs, orchestration, policy decisions, secret brokerage, and untrusted execution in their assigned trust domains. Apply backend authorization to every route, object lookup, stream, and asynchronous action.
- Carry organization and project scope in database relationships, task identities, event access, and artifact authorization. Use real PostgreSQL for migration, row security, and transaction tests.
- Use typed, versioned contracts across processes. Keep external side effects idempotent or reconcile them before retrying. Bind approvals to immutable action inputs and recheck current authorization and applicable policy immediately before execution.
- Preserve secret write-only semantics across HTTP, telemetry, CI, artifacts, and AI. Keep credential values out of fixtures, prompts, event payloads, traces, and docs. Route secret-bearing execution through scoped leases and trusted execution profiles.
- Build AI workflows around bounded, read-only evidence tools and structured proposals. Route source changes, production releases, suppressions, and infrastructure changes through human approval. Require fresh evidence to verify a fix.
- Keep published dashboards and status indicators backed by stored facts. Publish a visible reason when work is skipped, blocked, unavailable, or still unverified.
- Use a private demo environment and synthetic test inputs. Capture actual logs, findings, approvals, and deployment health in demo verification.
- Update the associated docs and migrations with each change. Run the acceptance checks in the relevant phase. Record commands and observed outcomes.

## Planning references

- [Architecture](ARCHITECTURE.md)
- [Database](DATABASE.md)
- [API contracts](API.md)
- [Design system](DESIGN_SYSTEM.md)
- [Security model](SECURITY.md)
- [Pipeline model](PIPELINE.md)
- [AI agents](AI_AGENTS.md)
- [Delivery plan](PLAN.md)
