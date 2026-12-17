# AI Providers & Routing (BYO AI)

**DevSecOps Project** uses a **Bring Your Own AI (BYO AI)** gateway (`services/api/devsecops/agents/providers.py`, `catalog.py`, `gateway.py`), enabling organizations to mix hosted frontier models and private local models on a workspace or per-agent basis.

## Supported Protocol Adapters (10 Providers)

| Provider Key | Default Endpoint (`providers.py`) | Auth Header | Category |
| --- | --- | --- | --- |
| `openrouter` | `https://openrouter.ai/api/v1` | `Authorization: Bearer <key>` | Hosted Aggregator |
| `openai` | `https://api.openai.com/v1` | `Authorization: Bearer <key>` | Hosted |
| `gemini` | `https://generativelanguage.googleapis.com/v1beta` | `x-goog-api-key: <key>` | Hosted |
| `anthropic` | `https://api.anthropic.com/v1` | `x-api-key` + `anthropic-version: 2023-06-01` | Hosted |
| `deepseek` | `https://api.deepseek.com/v1` | `Authorization: Bearer <key>` | Hosted |
| `groq` | `https://api.groq.com/openai/v1` | `Authorization: Bearer <key>` | Hosted |
| `azure-openai` | Custom HTTPS ending in `/openai/v1` | `api-key: <key>` | Enterprise Hosted |
| `ollama` | `AI_OLLAMA_ORIGIN` (no path allowed) | Optional / None | Self-Hosted Local |
| `lm-studio` | Custom URL ending in `/v1` | Optional / Bearer | Self-Hosted Local |
| `compatible` | Custom HTTPS (`AI_APPROVED_ORIGINS`) or HTTP/HTTPS (`AI_LOCAL_MODEL_ORIGINS`) | Optional / Bearer | Custom OpenAI-Compatible |

## Governance, Budget & Routing Controls

- **Per-Workspace Catalog & Revisions (`ai_model_providers`):** Admins manage multiple named provider profiles with optimistic revision checks (`409 model_provider_changed`). API keys are sealed via `vault` and redeemed solely by `ai-gateway`.
- **Workspace Opt-In (`external_evidence`) & Project Override (`ai_project_sharing`):** Hosted providers require explicit `external_evidence: true` consent on the profile **and** per-project `allow_external` opt-in (`PUT /projects/{id}/ai/sharing`) for sensitive project data.
- **Per-Agent & Remediation Overrides (`PUT /ai/routing`):** Route `planner`, `security`, or `remediation` to stronger reasoning models while assigning fast/low-cost models to `build` or `test`, or configure an automatic `fallback` provider.
- **Discovery & Live Verification (`/discover`, `/probe`):** Enumerate live upstream model IDs and test real structured JSON generation (`PROBE_SCHEMA`) before saving routing changes.
- **Token & Micro-Dollar Budgets:** Configure `investigation_tokens`, `daily_tokens`, `daily_cost_micros`, `input_price_micros_per_million`, and `output_price_micros_per_million`.

