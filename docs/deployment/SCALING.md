# Scaling Considerations

How each tier of **DevSecOps Project** behaves under higher concurrency and what bottlenecks appear first.

## Stateless Tiers (Horizontal Scaling Friendly)

- **`api` & `web`:** Session cookies lookup SHA-256 tokens in PostgreSQL and SSE wakeups stream via Redis `WAKE_CHANNEL`. Multiple `api` workers/replicas behind Nginx scale horizontally cleanly once sticky routing isn't required.
- **`ai-worker`:** Uses transactional row-claiming on `ai_tasks` + atomic PostgreSQL locks, allowing multiple `ai-worker` instances to consume long-running LLM investigation loops concurrently.
- **`source` & `ai-gateway`:** Pure stateless RPC proxies carrying zero persistent local disk state. Note `ai-gateway` intentionally serializes local Ollama inference through `local_inference = asyncio.Lock()` if a single local GPU slot is targeted, while allowing full concurrent async HTTP calls to hosted providers (`OpenRouter`, `OpenAI`, `Gemini`, `Anthropic`, `Groq`, `DeepSeek`).

## Stateful Tiers & Bottlenecks

- **PostgreSQL 18 (`postgres`):** Primary bottleneck at scale due to high-frequency `execution_logs`, `execution_events`, forced RLS predicate evaluations, and `pgvector` cosine distance scans on `ai_documents`. Mitigate via connection pooling (`PgBouncer` session/transaction-aware with `SET LOCAL`), automated expiration sweeps on `execution_artifacts` and `ai_documents`, and HNSW/IVFFlat vector indexes when corpora exceed tens of thousands of chunks.
- **`remediation-writer`:** Writes to local bare Git bare repos inside `remediation_repositories`. Scale to multiple replicas only with shared POSIX filesystem locking or single-writer partition affinity.
- **GitHub API Rate Limits:** Heavy polling via `github_reconcile.py` scales far better when `WEBHOOK_PUBLIC_ORIGIN` is enabled so GitHub pushes `workflow_run` / `workflow_job` events passively rather than relying exclusively on polling.

