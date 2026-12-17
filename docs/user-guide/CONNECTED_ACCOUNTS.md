# Connected Accounts (Source Control & AI Providers)

DevSecOps Project separates repository credentials and AI model API keys under strict write-only vault storage so connected accounts remain invisible after saving.

## Connecting GitHub or GitLab

Navigate to **Workspace -> Repositories** (or complete Step 1 of the **Workspace Setup Gate**):

![Repository Selection](../screenshots/phase2/repository-selection.png)

1. Choose **GitHub** or **GitLab**.
2. Supply your credentials:
   - **GitHub PAT:** Classic token with `repo`, `workflow`, and `admin:repo_hook` scopes (or fine-grained token granting Read/Write on **Contents**, **Workflows**, **Actions**, **Pull Requests**, and **Webhooks**).
   - **GitHub App:** App ID, Installation ID, and private PEM key.
   - **GitLab PAT:** Personal/Project/Group access token with `api`, `read_repository`, and `write_repository` scopes.
3. Click **Connect & Verify** (`POST /connections` + `POST /connections/{id}/verify`). Only masked hints (`token_hint`) return to the UI; secrets reside strictly inside `vault`.

## Connecting AI Model Providers

Navigate to **Workspace -> AI Agents -> AI Settings** (`/workspaces/:id/agents/settings`):

![AI Providers Settings](../screenshots/github-byo/ai-providers.png)

- **Hosted Providers:** `OpenRouter`, `OpenAI`, `Google Gemini`, `Anthropic`, `DeepSeek`, `Groq`, `Azure OpenAI`, or allowlisted `OpenAI-Compatible`.
  - Requires toggling **Allow hosted evidence sharing** (`external_evidence: true`), ensuring intentional admin opt-in before bounded snippets leave the control plane.
- **Self-Hosted Providers:** `Ollama` or `LM Studio` (`same_host`, `private_network`, or `remote_tunnel` modes) subject to `AI_LOCAL_MODEL_ORIGINS` validation.
- Use **Probe Model** (`POST /providers/{id}/probe`) to confirm live structured JSON connectivity before assigning default, fallback, or per-agent models.

