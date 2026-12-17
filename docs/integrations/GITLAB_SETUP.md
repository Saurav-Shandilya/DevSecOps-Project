# GitLab Setup Guide

DevSecOps Project supports connecting **gitlab.com** and self-hosted GitLab instances for repository search, branch inspection, snapshot detection, webhook registration, and `.gitlab-ci.yml` generation.

## Required Token Scopes

Create a **Personal Access Token** or **Group/Project Access Token** in GitLab (`User Settings -> Access Tokens`) with:
- `api` *(full API access for repository search, webhook registration, commits, and Merge Requests)*
- `read_repository` *(tarball downloads and file inspection)*
- `write_repository` *(branch commits during remediation)*

## Connecting inside DevSecOps Project

1. Open **Workspace -> Repositories** (or Workspace Setup Gate) and choose **GitLab**.
2. Provide your **Instance Base URL** (e.g., `https://gitlab.com` or custom enterprise HTTPS origin), **Label**, and **Access Token**.
3. Save and click **Verify Connection** (`POST /connections/{id}/verify`).
4. Once connected, you can select GitLab repositories inside **Import & deploy**, run **Detector v2.0.0**, manage masked variables, and export `.gitlab-ci.yml` via Pipeline Builder.

![GitLab Repository Selection](../screenshots/phase2/gitlab-repository-selection.png)

> **Capability Status:** Webhook signature validation (`X-Gitlab-Token`), repo browsing, snapshot detection, and `.gitlab-ci.yml` export work cleanly; automated live GitLab Runner job/log reconciliation mirrors a partial status pending external runner integration tests.

