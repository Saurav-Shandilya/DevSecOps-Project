#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
umask 077

if [[ ! -e .env ]]; then
  postgres_password=$(openssl rand -hex 32)
  app_password=$(openssl rand -hex 32)
  sed -e "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$postgres_password/" \
      -e "s/^DB_APP_PASSWORD=$/DB_APP_PASSWORD=$app_password/" .env.example > .env
fi

for key in INTERNAL_TOKEN SOURCE_VAULT_TOKEN VAULT_MASTER_KEY EXECUTION_DB_PASSWORD EXECUTION_SOURCE_TOKEN EXECUTION_VAULT_TOKEN FIXTURE_WORKER_TOKEN AI_DB_PASSWORD AI_GATEWAY_TOKEN AI_VAULT_TOKEN REMEDIATION_TOKEN; do
  if ! grep -Eq "^$key=.+$" .env; then
    generated=$(openssl rand -hex 32)
    if grep -q "^$key=" .env; then
      sed -i "s/^$key=.*/$key=$generated/" .env
    else
      printf '%s=%s\n' "$key" "$generated" >> .env
    fi
  fi
done

mkdir -p infra/nginx/certs
if [[ ! -f infra/nginx/certs/localhost.key || ! -f infra/nginx/certs/localhost.crt ]]; then
  openssl req -x509 -newkey rsa:3072 -nodes -days 90 -sha256 \
    -subj '/CN=localhost' -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
    -keyout infra/nginx/certs/localhost.key -out infra/nginx/certs/localhost.crt 2>/dev/null
fi

printf '%s\n' 'Local configuration and development TLS certificate are ready.'
