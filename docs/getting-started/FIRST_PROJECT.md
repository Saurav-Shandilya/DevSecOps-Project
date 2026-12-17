# Onboarding Your First Project

Follow this guide to go from a fresh installation to your first native GitHub Actions pipeline run, security report, and AI triage—illustrated using a Go project such as `GoTask-API`.

## 1. Account & Workspace Setup

1. Open `https://localhost:8443` (or your EC2 URL).
2. Click **Create an account**, enter your name, email, and a `12+` character password.
3. On the **Create workspace** screen, enter a workspace name (e.g., `Engineering Core`) and URL slug (`engineering-core`).

## 2. Complete the Two-Step Workspace Gate

New workspaces require a source control connection and an enabled AI provider before project onboarding unlocks:

1. **Connect GitHub:**
   - Open **Setup -> Connect GitHub** (or **Settings / Repositories**).
   - Provide either a **Personal Access Token** (classic `repo`, `workflow`, `admin:repo_hook` or fine-grained with Contents R/W, Workflows R/W, Pull Requests R/W, Actions R/W) or a **GitHub App Installation** (App ID, Installation ID, PEM private key).
   - Click **Verify Connection** to test API reachability.
2. **Connect AI Provider:**
   - Open **AI Agents -> AI Settings**.
   - Select your provider (e.g., **OpenRouter**, **OpenAI**, **Gemini**, **Anthropic**, **Groq**, or **DeepSeek**).
   - Paste your API key, check **Allow hosted evidence sharing** if using an external provider, choose a model (e.g., `openai/gpt-4o-mini` or `google/gemini-2.0-flash-001` on OpenRouter), and click **Save & Probe**.

## 3. Import & Detect Your Repository

1. Navigate to **Import & deploy** (`/import`) or click **New Project**.
2. **Step 1 — Select Repository:** Pick your connected GitHub provider, select `owner/repo` (e.g., `Saurav-Shandilya/GoTask-API`), choose the branch (`main`), and click **Continue**.
3. **Step 2 — Configure Project:** The platform automatically runs `POST /onboarding/detect` and reports:
   - Detected language & build system (e.g., `Go 1.22+`, `go.mod`, `Dockerfile`, `compose.yaml`)
   - Inferred `build` command (`go build ./...`) and `test` command (`go test ./...`)
   - Any environment variable names referenced in `.env.example` or `os.Getenv(...)` calls.
   Add any required runtime environment variables or click **Save Configuration & Continue**.

## 4. Customize, Review & Launch Pipeline

1. **Step 3 — Generate Pipeline:**
   - Inspect the auto-generated React Flow DAG spanning **Initialization -> Build -> Test -> Source Security (`Gitleaks`, `Semgrep`, `Gosec`, `Trivy`, `Grype`) -> Container Security (`Hadolint`, `Trivy Image`, `Grype Image`) -> Dynamic Security (`OWASP ZAP`) -> Packaging (`Syft SBOM`) -> Deployment**.
   - Switch to the **Generated YAML** tab to review or edit `.github/workflows/devsecops.yml` (verified in real time via `actionlint`).
   - Click **Launch on GitHub Actions** or continue to **Step 4 — Review & Launch**.
2. **Step 4 — Review & Launch:**
   - Choose **Direct Push & Run** (pushes workflow directly with `[skip ci]` and fires `workflow_dispatch`) or **Pull Request** (opens a review PR branch).
3. Monitor live stage nodes, logs (`Logs` tab), findings (`Security` tab), AI Stage-Fix diagnosis, or switch to the **Terminal** view anytime!

