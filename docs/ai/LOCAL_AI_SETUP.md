# Local AI Setup Guide (Ollama & LM Studio)

Although the bundled `ollama` container was removed from `compose.yaml` to keep resource footprints lean, **DevSecOps Project** fully supports connecting external self-hosted **Ollama** and **LM Studio** instances across `same_host`, `private_network`, and `remote_tunnel` modes.

## Security & Origin Allowlist Rules

`ai-gateway` validates every local endpoint against `AI_LOCAL_MODEL_ORIGINS` (defined in `.env`, defaulting to `http://host.docker.internal:11434`):

- **Ollama:** URL must point to base origin with **no URL path** (e.g., `http://host.docker.internal:11434` or `https://ollama.internal:8443`). Ports permitted: `443`, `11434`, `1234`, `8080`, `8443` (or scheme default).
- **LM Studio:** URL path must equal **`/v1`** (e.g., `http://host.docker.internal:1234/v1`).

## Step-by-Step: Connecting Host Ollama

1. Start Ollama on your host OS listening so Docker containers can reach it (`OLLAMA_HOST=0.0.0.0:11434`).
2. Pull a fast structured JSON model (e.g., `ollama pull qwen2.5:1.5b` or `qwen2.5-coder:7b`) and optionally an embedding model (`ollama pull all-minilm`).
3. Ensure `.env` includes:
   ```dotenv
   AI_LOCAL_MODEL_ORIGINS=http://host.docker.internal:11434
   ```
   Then restart `ai-gateway`: `docker compose up -d ai-gateway`.
4. In the UI (**Workspace -> AI Agents -> AI Settings -> Add Provider**):
   - **Provider:** `ollama`
   - **Connection Mode:** `same_host` (or `private_network`)
   - **Endpoint:** `http://host.docker.internal:11434`
   - **Model:** `qwen2.5:1.5b`
   - Save and click **Probe Model** — confirm `model_execution_verified: true`.

Because Ollama/LM Studio belong to `LOCAL_PROVIDERS`, projects keep local evidence entirely on-premise without requiring external hosted evidence sharing (`external_evidence`).

