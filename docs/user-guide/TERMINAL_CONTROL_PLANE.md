# Terminal Control Plane (CLI/TUI & Web Terminal)

Operators can manage workspaces, onboarding, GitHub Actions pipelines, live logs, security findings, AI root cause analysis, and remediation approvals from a unified **Terminal Control Plane**—available both on the host CLI and embedded inside the web UI.

## 1. Host Terminal CLI / TUI (`devsecops-cli`)

Implemented under `services/api/devsecops/cli/` (`__main__.py`, `client.py`, `render.py`, `tui.py`) with cross-platform launcher wrappers:

- **Linux / macOS:** `./devsecops-cli`
- **Windows PowerShell:** `.\devsecops-cli.ps1`

When invoked without arguments, `devsecops-cli` connects to `https://localhost:8443` (or `DEVSECOPS_URL` / `DEVSECOPS_ORIGIN`) inside the running `api` container, stores encrypted cookie sessions locally (`~/.local/share/devsecops-cli` or `%LOCALAPPDATA%\devsecops-cli`), and launches an ANSI color interactive menu (`TerminalControlPlane`):

- Sign in / switch workspaces / select active project
- Inspect repository detection, configuration versions, and pipeline YAML
- Sync & launch GitHub Actions pipelines (`Direct Push` or `Pull Request`)
- Stream live stage statuses and logs
- View normalized Security Center counts (`Critical`, `High`, `Medium`, `Low`)
- Trigger multi-agent AI failure analysis and inspect cited evidence
- Generate, approve, apply, and verify remediation proposals

Non-interactive subcommands also support flags such as `--origin https://3.108.172.154:8443`, `--insecure`, and subcommands inspected via `./devsecops-cli --help`.

## 2. Browser Web Terminal (`/workspaces/:id/terminal`)

Implemented in [apps/web/src/terminal/web-terminal.tsx](../../apps/web/src/terminal/web-terminal.tsx), accessible from:
- The left navigation sidebar (**Workspace -> Terminal**)
- Topbar quick launch icon
- Any Pipeline Execution header (**Open in Terminal**, pre-selecting that project and run ID).

### Supported Built-In Commands

| Command | Action |
| --- | --- |
| `help` | List all available commands and syntax |
| `status` | Show active workspace, project, latest run status, stage summary, and AI/security counts |
| `workspaces` / `projects` | List accessible workspaces or projects |
| `use <project-slug-or-id>` | Switch active project context |
| `onboard` | Show repository connection & detector configuration status |
| `build` / `sync` | Inspect pipeline version or sync workflow to GitHub Actions |
| `run` | Launch pipeline execution or watch active run ID |
| `logs [stage]` | Print recent execution log lines (optionally filtered by stage) |
| `security` | Print Security Center finding totals and scanner coverage status |
| `ai analyze` | Trigger multi-agent investigation and print cited observations/hypotheses |
| `remediate` / `approve` / `apply` | Generate diff proposal, record governance approval, and push isolated branch/PR |
| `clear` | Clear browser terminal buffer |

