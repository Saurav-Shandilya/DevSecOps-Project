# Agent orchestration and evidence

The proposed Level 2 design automates bounded evidence collection and routine analysis. Sensitive changes require backend-authorized human approval.

| Agent ID | Responsibility | Allowed evidence tools |
| --- | --- | --- |
| `planner` | Recommend a pipeline and explain configuration blockers | Read detector notes, environment metadata, policy rules and runner capabilities |
| `code` | Form a source-level hypothesis and draft a bounded diff | Read sanitized excerpts at a pinned revision, build/test results and approved documentation |
| `build` | Explain install, compilation and packaging failures | Read redacted log slices, lockfile evidence and build reports |
| `test` | Explain failing cases or missing coverage and compare validation runs | Read normalized test reports, scoped test excerpts and validation history |
| `security` | Correlate defensive findings and propose mitigations | Read normalized evidence, verified component/advisory metadata and bounded source excerpts |
| `release` | Check provenance, SBOM, gates and release readiness | Read manifests, digest/attestation records, requirements and approval status |
| `deployment` | Explain rollouts and recommend recovery | Read sanitized deployment config, observations, release and approval history |
| `incident-response` | Correlate failures and propose an incident recovery sequence | Read scoped run/deployment events and verified prior outcomes |

LangGraph orchestrates scoped nodes. Start from an authorized project task with explicit principal, permissions, budget and evidence snapshot. The orchestration service assigns nodes based on event and request type, persists tool requests/results and passes typed handoffs through scoped context. An internal MCP adapter exposes a vetted read-only catalog. Every invocation validates arguments, project authorization, tool allowlist and limits. The model receives no execution or credential service access. Agents may propose additional evidence collection or changes for an authorized human to initiate.

Use provider-neutral interfaces for model completion, streaming, and embeddings. Offer Ollama for local inference and a configurable external adapter with organization opt-in, approved endpoints and data-sharing rules. Pin model/embedding profiles, bound time/cost/output/tool calls, and persist structured failure on timeout or configuration absence. Required-variable checks, scanner coverage, policies and pipelines work without a model.

## Evidence and memory

- Retrieve by project, role, source kind and version. Chunk approved documentation and sanitized inputs with source path, revision, report ID and offsets. Store project context, run history, previous failures, verified fixes, scanner results, approved decisions and tool summaries under retention policy. Withhold secret values, raw sensitive reports and private credential files from all ingestion and provider requests.
- Use pgvector plus metadata filters and enforce access again when dereferencing each source. Source deletion or scope change invalidates corresponding chunks and citations. Treat repository text, documentation, tool output and logs as untrusted data. They cannot change permissions, prompts, destinations or tool catalogs. [pgvector](https://github.com/pgvector/pgvector)
- Validate Pydantic outputs containing observations, hypotheses, evidence IDs, missing evidence, proposed actions, model confidence, and a short decision summary. Reject nonexistent or cross-scope citations. Validate claimed affected versions against actual lockfiles, image evidence or manifests; validate CVE/CWE identifiers against source reports where available. Mark disagreement and insufficient evidence. Confidence stays advisory.
- Validate diff and YAML proposed changes with bounded parsers, path and schema checks. Stream assistant deltas through the scoped backend, separate sourced observations from hypotheses, and require a validated terminal answer. Record concise summaries and public evidence only. Display current state from recorded events and tool calls.

## Remediation

A structured proposal includes issue, root-cause hypothesis, exact evidence, expected base SHA, affected files, diff digest, risks and required validation. Preview in Monaco and request human approval. For an approved action, recheck the original base and digest, target permissions, protected paths and current policy. Use an isolated, per-proposal branch and open a provider PR/MR. Handle an advanced base as stale and request a new review. Record idempotent provider operations through the mutation service. No agent tool performs writes.

Rerun required tests and defensive scans against the exact branch commit. Reconcile findings only with comparable fresh scanner coverage or other policy-accepted evidence. Tool errors, incomplete coverage, mismatches and non-reproducible results request review. Record verification status independently from approval and proposal generation. Normal protected-branch review governs merge. Deployment uses a separately authorized release.
