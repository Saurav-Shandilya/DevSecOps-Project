# Adding New AI Model Providers

Adding support for another LLM API protocol takes four focused edits inside `services/api/devsecops/agents/` while preserving Vault key isolation and SSRF protections.

## Implementation Steps

1. **Add Provider Key (`contracts.py`):**
   - Append the identifier to `Provider = Literal[...]` (and add to `LOCAL_PROVIDERS` only if it targets localhost/private networks like `ollama` / `lm-studio`).
2. **Define Default Endpoint & SSRF Policy (`providers.py`):**
   - Register the HTTPS base URL inside `DEFAULT_ENDPOINT`.
   - Implement header extraction in `headers()` (e.g., `Authorization: Bearer` vs. vendor header), payload serialization in `request_body()`, response parser extraction, and model discovery in `discover()`.
   - Verify `endpoint()` and `approved_address()` preserve SSRF blocks against metadata IPs (`168.63.129.16`, cloud IMDS) and arbitrary URL redirects.
3. **Expose in UI Catalog (`apps/web/src/agents/settings.tsx`):**
   - Add provider label, default model suggestions, and endpoint rules to the AI Settings form.
4. **Verify With Probe & Contract Tests (`services/api/tests/test_github_byo.py`):**
   - Test both `provider_endpoint_denied` negative cases and `/v1/probe` schema compliance cleanly before enabling in production.

