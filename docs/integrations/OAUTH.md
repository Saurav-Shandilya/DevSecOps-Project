# OAuth & OIDC Trust Overview

Clarifying authentication mechanisms implemented across user sessions, repository providers, and CI/CD delivery boundaries.

## 1. User Authentication vs. Provider Credentials

- **User Workspace Sign-In (`routes/auth.py`):** Uses **Argon2id** local accounts (`/auth/register`, `/auth/login`) issuing SHA-256 hashed HTTP-only cookie sessions with CSRF tokens. External SSO/OAuth social login for end-user accounts is not currently implemented (`Planned` / future extension).
- **Repository Provider Authentication:** Uses **GitHub App installation tokens** (minted server-side in `source` using RS256 App JWT signed with the Vault-stored private `.pem` key), **GitHub PATs**, or **GitLab Access Tokens**.

## 2. GitHub Actions OIDC Deployment Authorization (`pipelines/oidc.py`)

For protected Phase 8 deployment workflows executed on GitHub Actions (`id-token: write`):
1. An authorized workspace manager creates a short-lived deployment authorization in DevSecOps (`delivery_authorizations`).
2. During the deployment job, GitHub Actions mints a signed **OIDC JWT** from `https://token.actions.githubusercontent.com`.
3. `oidc.py` verifies the JWT signature against GitHub's JWKS keys, enforces expected `aud` (`GITHUB_OIDC_AUDIENCE` or `PUBLIC_ORIGIN`), validates `repository`, `sha`, `ref`, and `environment`, and rejects duplicate/replayed JTI claims cleanly (`test_github_byo.py`).

