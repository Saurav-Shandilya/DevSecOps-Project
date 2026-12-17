# AWS EC2 Deployment Guide

**DevSecOps Project** is actively deployed on AWS EC2 (reference live demo: `https://3.108.172.154:8443/`) using Ubuntu Linux, Docker Compose v2, an optional swap file, and automated CI/CD via [.github/workflows/deploy-ec2.yml](../../.github/workflows/deploy-ec2.yml).

## Recommended EC2 Instance Sizing

| Tier | EC2 Instance Type | Specs | Swap & EBS | Suitability |
| --- | --- | --- | --- | --- |
| **Baseline / Demo** | `t3.medium` | 2 vCPU, 4 GB RAM | **2 GB swap required** + 30 GB GP3 | Runs all 10 runtime containers + Compose image builds smoothly with swap enabled. |
| **Recommended Team** | `t3.large` (or `m6i.large`) | 2 vCPU, 8 GB RAM | 2 GB swap + 50 GB GP3 | Smooth concurrent Web/Python builds, faster Vite/Docker layer compilation, headroom for `pgvector` indexing & fixture workers. |

## AWS Security Group & Network Rules

| Port / Protocol | Source CIDR | Purpose |
| --- | --- | --- |
| `22/tcp` (SSH) | Operator IP + GitHub Actions runner/deploy key policy | Initial provisioning and `.github/workflows/deploy-ec2.yml` deploys |
| `8443/tcp` (HTTPS) | `0.0.0.0/0` (or restricted CIDR / ALB) | Public Nginx edge UI, `/api/`, and `/webhooks/` |
| `443/tcp` / `80/tcp` *(optional)* | `0.0.0.0/0` | Required only if fronting port `8443` with Caddy/Nginx/ALB + Let's Encrypt |

> **Never expose ports `5432` (PostgreSQL) or `6379` (Redis)** publicly in your AWS Security Group.

## Initial Server Provisioning Commands (Ubuntu 24.04+ LTS)

```bash
# 1. Install Docker Engine & utilities
sudo apt-get update && sudo apt-get install -y ca-certificates curl git openssl
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker

# 2. Configure 2 GB swap (strongly recommended on 4 GB instances)
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile

# 3. Clone repository and initialize .env & certs
git clone https://github.com/Saurav-Shandilya/DevSecOps-Project.git
cd DevSecOps-Project
./infra/scripts/setup-dev.sh
```

Update `.env` with your public Elastic IP or custom HTTPS domain (no trailing slash):
```dotenv
PUBLIC_ORIGIN=https://3.108.172.154:8443
WEBHOOK_PUBLIC_ORIGIN=https://3.108.172.154:8443
```

Start and verify:
```bash
docker compose up --build --wait
docker compose ps
curl -k https://127.0.0.1:8443/api/v1/health/ready
```

## Automated CI/CD Deployment (`.github/workflows/deploy-ec2.yml`)

Configure these GitHub repository **Secrets** under `Settings -> Secrets and variables -> Actions` (or `production` environment):
- `EC2_HOST` — Elastic IP (`3.108.172.154`) or hostname
- `EC2_USER` — SSH username (`ubuntu`)
- `EC2_SSH_KEY` — Private PEM key matching EC2 authorized keys
- `EC2_APP_DIR` — Path on host (`DevSecOps-Project`)

On every push to `main`:
1. **`ci` job** runs `npm ci && npm run lint && npm test && npm run build` (`apps/web`) and `python -m compileall && ruff check` (`services/api`, `migrations`).
2. **`deploy` job** SSHes into EC2, runs `git pull --ff-only origin main`, `docker compose up -d --build --wait`, verifies `https://127.0.0.1:8443/api/v1/health/ready`, prints `docker compose ps`, and prunes dangling images cleanly.

