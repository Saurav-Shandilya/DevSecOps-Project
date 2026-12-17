# Data Privacy & External AI Sharing Controls

Sending repository metadata, CI error logs, or snippets to hosted LLM APIs requires strict institutional safeguards. **DevSecOps Project** separates local private evidence from hosted external inference through multiple independent controls.

## 1. Two-Level External AI Sharing Opt-In

Hosted providers (`openrouter`, `openai`, `gemini`, `anthropic`, `deepseek`, `groq`, `azure-openai`, external `compatible`) cannot run against a project unless **both** flags are enabled cleanly:
1. **Workspace Provider Profile (`external_evidence: true`):** Configured by workspace `owner`/`admin` inside **AI Settings** (`Profile.external_requires_opt_in` validator enforces this at Pydantic level).
2. **Project Sharing Policy (`ai_project_sharing.allow_external = true`):** Controlled per project (`PUT /projects/{project_id}/ai/sharing`). High-sensitivity projects can lock out hosted APIs completely while still utilizing on-premise `ollama` or `lm-studio`.

## 2. Automatic Credential & PII Redaction Before Inference

Prior to calling `/v1/generate`, `ai-gateway` re-runs `redact(body.data)` and rejects requests (`HTTP 422 sensitive_model_input`) if any unredacted key, bearer token, private key PEM block, or secret assignment pattern remains in the context string.

## 3. Bounded Excerpt Rules

- `pinned_repository_file` caps code previews at **`480` characters** (GitHub) and blocks hidden directories/files (`.env`, `.git`), plus any path segment matching `credential|secret|passwd|private`.
- Scanner storage (`parsers.py`) never stores raw matched secret payloads or arbitrary source blocks.
- Memory vectors and chunks (`ai_documents`) obey explicit `retain_days` (`1..90` days) and project-scoped purge operations (`DELETE /memory/{document_id}`).

