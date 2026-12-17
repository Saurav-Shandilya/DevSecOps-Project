# Retrieval-Augmented Generation (RAG) Architecture

**DevSecOps Project** implements a hybrid lexical + semantic RAG engine stored directly inside **PostgreSQL 18 + `pgvector 0.8.2`** (`services/api/devsecops/agents/memory.py` & `embeddings.py`).

## Hybrid Retrieval Query (`search_memory`)

Each RAG query runs cleanly inside the tenant's RLS-enforced transaction (`ai_documents` filtered by `organization_id`, `project_id`, and `expires_at > now()`):

1. **Lexical Score (`ts_rank_cd`):** Matches exact identifiers (e.g., `CVE-2026-4800`, `DL3000`, `golang`, filename, or compiler error) using PostgreSQL `to_tsvector('simple', content)` and `plainto_tsquery('simple', :query)`.
2. **Semantic Cosine Similarity (`pgvector` `<=>`):** When vector embeddings are available for the active `embedding_model` space (`all-minilm` or versioned `byo-<sha256>`), computes `1 - (embedding <=> CAST(:vector AS vector))` strictly matching `vector_dims(embedding) = :dims`.
3. **Combined Ranking:** Orders results by combined score (`ts_rank_cd + cosine_similarity`) then `created_at DESC`, returning the top 5 redacted chunks tagged `retrieval: "hybrid"` or `"keyword"`.

## Versioned Embedding Spaces & Safe Reindexing

Switching embedding models (for instance from default `all-minilm` `384`-dim to a BYO OpenAI/OpenRouter embedding profile) never corrupts vector comparisons:
- `space_for()` computes a deterministic namespace hash `"byo-" + sha256(f"{provider.id}:{provider.revision}:{model}:{dimensions}")`.
- Background indexer `next_batch()` detects rows where `embedding IS NULL OR embedding_model != wanted` (respecting `ProjectSharing.allow_external` for hosted models) and re-embeds documents asynchronously in batches of `12` chunks.

