# Hosted AI Setup Guide (OpenRouter, OpenAI, Gemini, Anthropic, DeepSeek, Groq)

For teams without local GPU hardware, **DevSecOps Project** supports frontier hosted APIs behind strict SSRF origin verification, Vault-encrypted API keys, and mandatory redaction (`redact()`).

## Prerequisites Before Sending Data Externally

1. **Workspace Consent:** When adding a hosted provider profile in **AI Settings**, check **Allow hosted evidence sharing** (`external_evidence: true`).
2. **Project Opt-In (`ai_project_sharing`):** Navigate to the target project or AI routing settings and verify external AI analysis is allowed for that project (`PUT /projects/{id}/ai/sharing`).
3. **Budget Caps:** Set realistic `daily_tokens` (e.g. `100000`) and `investigation_tokens` (`24000`) to avoid runaway loops.

## Quick Setup: OpenRouter (Recommended Single Key for Multi-Model Access)

1. Generate an API key at OpenRouter and verify model pricing.
2. In **Workspace -> AI Agents -> AI Settings**:
   - **Label:** e.g., `OpenRouter Production`
   - **Provider:** `openrouter`
   - **Endpoint:** Leave blank (gateway enforces `https://openrouter.ai/api/v1` automatically)
   - **API Key:** Paste key (stored write-only in `vault`)
   - **Model:** e.g., `openai/gpt-4o-mini`, `google/gemini-2.0-flash-001`, or `anthropic/claude-3.5-sonnet`
   - Check **Enabled** and **Allow hosted evidence sharing** -> **Save & Probe**.

## Endpoint Rules for Azure OpenAI & Custom Compatible Providers

- **OpenAI / Gemini / Anthropic / DeepSeek / Groq:** Built-in URLs are pinned in `DEFAULT_ENDPOINT` (`providers.py`); custom endpoints are rejected to prevent API key exfiltration.
- **Azure OpenAI:** Add your resource origin (`https://<resource>.openai.azure.com`) to `AI_APPROVED_ORIGINS` in `.env`, supply `/openai/v1` path, and save API key.
- **Compatible:** Add HTTPS origin to `AI_APPROVED_ORIGINS` (or local origin to `AI_LOCAL_MODEL_ORIGINS`).

