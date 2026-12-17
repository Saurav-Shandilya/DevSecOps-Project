# Webhooks Architecture & Delivery Verification

Webhooks provide low-latency push updates whenever GitHub or GitLab runs start, complete jobs, or receive pushes (`services/api/devsecops/repositories/webhooks.py`).

## Ingress Endpoints

| Provider | Public Ingress Endpoint | Verification Header & Method | Dedup Tables |
| --- | --- | --- | --- |
| **GitHub** | `POST /webhooks/github` | `X-Hub-Signature-256` (HMAC-SHA256 verified inside `vault` via `/v1/verify-webhook`) | `github_app_deliveries`, `webhook_deliveries` |
| **GitLab** | `POST /webhooks/gitlab` | `X-Gitlab-Token` (constant-time compared inside `vault`) | `webhook_deliveries` |

## Prerequisites for Live Webhook Registration

- Set `WEBHOOK_PUBLIC_ORIGIN` in `.env` (for example, `WEBHOOK_PUBLIC_ORIGIN=https://3.108.172.154:8443` or `https://devsecops.yourdomain.com`).
- Ensure firewall/security groups permit HTTPS traffic on your Nginx port (`8443` or `443`).
- Register project webhooks through **Project Settings -> Webhooks** (`POST /projects/{id}/webhooks` & `POST .../register`), which automatically stores a unique secret in `vault`.

## Fallback When Webhooks Are Unreachable (Localhost / NAT)

When running locally (`https://localhost:8443` with empty `WEBHOOK_PUBLIC_ORIGIN`), GitHub cannot reach your local machine directly. **DevSecOps Project handles this gracefully:** the background reconciler (`github_reconcile.py`) polls active `github_executions` every `30s`, syncs job states, downloads ZIP scanner reports, and backfills console logs cleanly.

