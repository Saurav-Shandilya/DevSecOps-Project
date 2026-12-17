# Repository Import & Discovery

Repositories connected through GitHub or GitLab appear dynamically inside **Import & deploy** (`/workspaces/:id/import`) so operators never have to memorize repository IDs or copy remote URLs.

## Browsing Repositories & Branches

- **Repository Search (`GET /repository-search`):** Queries live remote repositories accessible to your sealed installation/PAT credential, displaying namespace/visibility/default branch/language.
- **Branch Picker (`GET /repository-branches`):** Fetches available branches and resolves the latest commit SHA (`base_commit`) for deterministic snapshot inspection.
- **Optional Root Subdirectory:** For monorepos (e.g., `services/api` or `apps/web`), enter a relative root path checked against path-traversal rules (`valid_root` in `detection.py`).

## Bounded In-Memory Snapshot Security

When you attach a repository branch (`PUT /onboarding/repository`), the `source` container streams the tarball directly in memory into `detection.py`:

- **Max Archive Size:** `24 MiB` compressed
- **Max Expanded Stream:** `96 MiB` uncompressed (`LimitedReader`)
- **Max Archive Entries:** `8000` members
- **Excluded Patterns:** `.git`, `node_modules`, `.venv`, `__pycache__`, `dist`, `vendor`, `coverage`, `target`, plus any real `.env` files (`.env`, `.env.local`, `.env.production` are never read—only `.env.example`, `.env.template`, `.env.sample`).

Zero untrusted code is executed or written to shared API disks during discovery.

