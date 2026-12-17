# Backup & Restore Guide

Recovering **DevSecOps Project** cleanly requires preserving **both** the PostgreSQL volume (`postgres_data` + `pgvector` embeddings), the bare Git volume (`remediation_repositories`), and the `.env` **`VAULT_MASTER_KEY`**.

## 1. Consistent PostgreSQL Backup

Create a compressed logical backup from the running `postgres` container without stopping the service:
```bash
docker compose exec -T postgres sh -c 'pg_dump -U devsecops -Fc devsecops' > devsecops_$(date +%F_%H%M).dump
```
Archive `.env` (specifically `VAULT_MASTER_KEY` and DB passwords) alongside encrypted infrastructure backups in secure offline/KMS storage—**without `.env`'s `VAULT_MASTER_KEY`, restored `provider_connections` and `environment_variables` rows cannot be unsealed**.

## 2. Backing Up Local Git Remediation Volume

```bash
docker run --rm -v devsecops_remediation_repositories:/data -v "$(pwd):/backup" alpine tar czf /backup/remediation_repos_$(date +%F).tgz -C /data .
```

## 3. Clean Restore Procedure

```bash
# 1. Stop application services writing to Postgres
docker compose stop api ai-worker executor

# 2. Drop and recreate database cleanly (or boot fresh volume)
docker compose exec -T postgres psql -U devsecops -d postgres -c "DROP DATABASE IF EXISTS devsecops;"
docker compose exec -T postgres psql -U devsecops -d postgres -c "CREATE DATABASE devsecops;"

# 3. Restore pgvector dump & verify migration head
cat devsecops_2026-12-17.dump | docker compose exec -T postgres pg_restore -U devsecops -d devsecops --no-owner
docker compose run --rm migrate
docker compose up -d
```

