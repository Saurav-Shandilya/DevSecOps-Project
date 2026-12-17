# Installation Guide

Detailed platform-specific installation instructions for running **DevSecOps Project**.

## Linux (Ubuntu / Debian)

```bash
# Install baseline utilities
sudo apt-get update && sudo apt-get install -y ca-certificates curl git openssl

# Install Docker Engine + Compose v2 plugin
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
newgrp docker

# Verify versions
docker --version
docker compose version
```

For small VMs (`4 GB` RAM or less), add swap before multi-service image builds:
```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
```

## Windows 10 / 11

1. Install **WSL 2**: open PowerShell as Administrator and run `wsl --install`, then reboot if prompted.
2. Install **Docker Desktop for Windows** and confirm **Settings -> General -> Use the WSL 2 based engine** is checked.
3. Start **Docker Desktop** and wait for the Linux engine pipe (`//./pipe/dockerDesktopLinuxEngine`) to become ready (`docker ps` returns cleanly).
4. Install **Git for Windows** (provides `git` and bundled `openssl.exe`).
5. Clone the project outside restrictive permissions folders (e.g., `C:\Users\<you>\Projects\DevSecOps-Project`), run `.\infra\scripts\setup-dev.ps1`, then `docker compose up --build --wait`.

## macOS (Apple Silicon / Intel)

1. Install **Docker Desktop for Mac** (`brew install --cask docker` or installer).
2. Ensure `git` and `openssl` are available via Xcode Command Line Tools or Homebrew.
3. Allocate at least `4 GB` RAM (`8 GB` recommended) to the Docker Desktop VM.
4. Run `./infra/scripts/setup-dev.sh` followed by `docker compose up --build --wait`.

## Optional Worker & Scanner Profiles

- **Fixture Execution Worker (`local-execution`):** Builds `services/worker/Dockerfile.scanners` and launches the isolated `worker` container against `executor`:
  - Linux/macOS: `./infra/scripts/run-fixture-worker.sh`
  - Windows PowerShell: `.\infra\scripts\run-fixture-worker.ps1`
- **Refresh Offline Trivy/Grype Scanner DB Cache:**
  - Linux/macOS: `./infra/scripts/update-scanner-databases.sh`
  - Windows PowerShell: `.\infra\scripts\update-scanner-databases.ps1`
- **Delivery Broker (`local-delivery`):**
  ```bash
  docker compose --profile local-delivery up -d delivery-broker
  ```

