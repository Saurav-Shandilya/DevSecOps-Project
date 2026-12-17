# Authentication Architecture

User identity and session management are implemented in [services/api/devsecops/routes/auth.py](../../services/api/devsecops/routes/auth.py) and [security.py](../../services/api/devsecops/security.py).

## Credential Storage & Password Policy

- **Algorithm:** **Argon2id** via `argon2-cffi 25.1.0` with per-user cryptographic salts (`PasswordHasher`).
- **Minimum Strength:** Registration requires at least `12` characters (`max 128`), normalized email handling, and immediate verification before creating sessions.

## Cookie Sessions & CSRF Protection

- **Opaque Session Tokens:** Successful `/auth/login` or `/auth/register` generates a high-entropy random token stored on the client as an `HttpOnly; Secure; SameSite=Lax` cookie while persisting **only its SHA-256 hex digest** in `sessions.verifier`.
- **Configurable Expiration:** Bounded cleanly via `SESSION_HOURS` (`1` to `72` hours, default `12h`).
- **CSRF Double-Submit Defense:** Mutating endpoints (`POST`, `PUT`, `PATCH`, `DELETE`) verify the per-session `csrf_token` returned by `/me` alongside Origin/HTTPS checks.

## Brute-Force Rate Limiting (`Redis`)

Login and registration attempts pass through sliding-window Redis counters configured via `AUTH_ATTEMPTS` (default `12`, range `5..100`) and `AUTH_WINDOW_SECONDS` (default `900s` / 15 minutes), returning HTTP `429` cleanly when thresholds trigger.

