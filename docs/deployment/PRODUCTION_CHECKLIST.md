# Production Readiness Checklist

Complete these verification steps before exposing **DevSecOps Project** to real team repositories or sensitive production environments.

## Security & Secrets
- [ ] Generated fresh high-entropy `.env` secrets via `./infra/scripts/setup-dev.sh` (never reuse default dev `.env` across environments).
- [ ] Backed up `VAULT_MASTER_KEY` securely in a KMS/secrets manager (losing `VAULT_MASTER_KEY` renders all encrypted provider keys and env secrets unrecoverable).
- [ ] Replaced self-signed certificate with CA-signed TLS (`PUBLIC_ORIGIN` & `WEBHOOK_PUBLIC_ORIGIN` set to valid HTTPS domain without trailing slash).
- [ ] Verified Security Group / Firewall exposes only HTTPS (`443`/`8443`) and restricted SSH (`22`); confirmed PostgreSQL (`5432`) and Redis (`6379`) remain inaccessible externally.
- [ ] Reviewed `AI_APPROVED_ORIGINS` and `AI_LOCAL_MODEL_ORIGINS` in `.env`.

## Database & Resilience
- [ ] Confirmed `postgres_data` and `remediation_repositories` volumes reside on backed-up durable storage with automated snapshots.
- [ ] Tested `pg_dump` backup & clean restore procedure cleanly (see [BACKUP_AND_RESTORE.md](BACKUP_AND_RESTORE.md)).
- [ ] Configured swap (`>= 2 GB`) on memory-constrained EC2 instances (`4 GB` RAM).

## GitHub Actions & Operations
- [ ] Configured dedicated GitHub App (preferred over personal PATs) with exact scoped permissions and webhook secret.
- [ ] Verified health endpoint returns `200 {"status":"available"}`: `curl -f https://<origin>/api/v1/health/ready`.
- [ ] Tested log rotation and Docker disk cleanup (`docker image prune -f`).

