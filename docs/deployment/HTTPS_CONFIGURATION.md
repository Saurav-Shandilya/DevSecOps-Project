# HTTPS & TLS Configuration Guide

`DevSecOps Project` enforces HTTPS origins (`config.py:validate_origin`) so secure `HttpOnly; SameSite=Lax; Secure` session cookies, CSRF guards, and OIDC checks operate reliably.

## 1. Local & EC2 Self-Signed Development Certificate

`infra/scripts/setup-dev.sh` and `setup-dev.ps1` create:
- `infra/nginx/certs/localhost.key` (RSA-3072 private key)
- `infra/nginx/certs/localhost.crt` (90-day X.509 cert)

Nginx (`infra/nginx/default.conf`) terminates TLS on internal/host port `8443` and sends Strict-Transport-Security & strict CSP headers (`font-src 'self'`, `style-src 'self'`, `frame-ancestors 'none'`).

## 2. Custom Domain + Let's Encrypt / Reverse Proxy (Recommended for Public Access)

To eliminate browser certificate warnings on EC2 or cloud hosts:
1. Point an `A` DNS record (e.g., `devsecops.yourdomain.com`) to your Elastic IP (`3.108.172.154`).
2. Issue valid TLS certificates via Certbot / Caddy or terminate TLS on an AWS Application Load Balancer (ACM cert).
3. Update Nginx certs (`infra/nginx/certs/localhost.crt` & `.key` volume-mounted or replaced) **or** proxy `:443 -> https://127.0.0.1:8443` with SSE buffering disabled.
4. Update `.env`:
   ```dotenv
   PUBLIC_ORIGIN=https://devsecops.yourdomain.com
   WEBHOOK_PUBLIC_ORIGIN=https://devsecops.yourdomain.com
   GITHUB_OIDC_AUDIENCE=https://devsecops.yourdomain.com
   ```
5. Restart `api` and `web`: `docker compose up -d api web`.

