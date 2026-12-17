# Frequently Asked Questions (FAQ)

### 1. Does DevSecOps Project replace GitHub Actions?
No. DevSecOps Project serves as an **intelligent control plane** that analyzes your repository, lets you visually construct a multi-scanner DAG, generates linted native `.github/workflows/devsecops.yml` files (`actionlint 1.7.12`), pushes/triggers them in GitHub Actions, and tracks logs, findings, AI triage, and verified remediations centrally.

### 2. Why did Docker Desktop fail on Windows with `open //./pipe/dockerDesktopLinuxEngine`?
That error means Docker Desktop is not running or its WSL 2 Linux engine has not finished starting. Launch **Docker Desktop**, confirm **Use the WSL 2 based engine** is enabled in Settings, wait until `docker info` succeeds, and then run `.\infra\scripts\setup-dev.ps1` and `docker compose up --build --wait`.

### 3. Why does my browser warn about an untrusted HTTPS certificate on `localhost:8443` or AWS IP?
Development scripts generate a self-signed X.509 certificate (`infra/nginx/certs/localhost.crt`) so secure HTTP-only cookies and Web Crypto / CSP behave properly over HTTPS without requiring a domain upfront. For public deployments, terminate TLS with Let's Encrypt, Caddy, or AWS ACM/ALB (see [deployment/HTTPS_CONFIGURATION.md](deployment/HTTPS_CONFIGURATION.md)).

### 4. Where did the Ollama Docker service go in `compose.yaml`?
The bundled `ollama` container was removed from `compose.yaml` to reduce RAM/disk footprint and let teams bring their preferred hosted (`OpenRouter`, `OpenAI`, `Gemini`, `Anthropic`, `DeepSeek`, `Groq`) or external local (`Ollama` / `LM Studio` running on host) models. The `ollama` API protocol adapter remains fully functional via `AI_LOCAL_MODEL_ORIGINS` (e.g., `http://host.docker.internal:11434`).

### 5. Why do workspace features ask me to connect GitHub/GitLab and an AI Provider first?
Because automated onboarding, pipeline synchronization, and AI failure remediation require a connected source provider and an enabled AI model profile (`setup-gate.tsx`), newly created workspaces prompt you cleanly with step-by-step setup guidance before unlocking operational dashboards. Team management and personal profile remain accessible immediately.

### 6. Why are AI agents prevented from editing files directly on `main`?
DevSecOps Project enforces **Level 2 human-in-the-loop governance**: AI agents have read-only MCP evidence tools (`readOnlyHint: True`), while remediation writes must pass deterministic tree validation, human SHA-256 approval, isolated branch/PR creation (`remediation-<id>`), and an independent verification run before resolution.

### 7. Can a solo developer approve their own remediation patches?
Yes. While multi-member workspaces enforce dual-control (`creator != approver`), `remediation/governance.py` detects when the workspace has **only one** manager (`owner`/`admin`) and permits sole-manager self-approval while still recording the full cryptographic audit trail and post-apply verification run.

### 8. Why didn't a workflow sync commit trigger duplicate CI builds?
Workflow sync commits pushed by DevSecOps (`repositories/github_actions.py`) and remediation PR commits (`remediation/providers.py`) include `[skip ci]` in commit messages, and generated workflows include `paths-ignore: ['.github/workflows/**']` on push events while still triggering cleanly via explicit `workflow_dispatch`.

### 9. How do I use the Terminal Control Plane?
Run `./devsecops-cli` (Linux/macOS) or `.\devsecops-cli.ps1` (Windows PowerShell) from the repository root, or open **Terminal** from the web workspace sidebar (or **Open in Terminal** directly on an execution page) at `/workspaces/:id/terminal`.

### 10. What open-source license does this repository use?
There is currently **no `LICENSE` file** in the repository root. Contact the repository maintainer before redistributing or incorporating the codebase into third-party software.

