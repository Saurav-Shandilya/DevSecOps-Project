# Repository integration setup

Public GitHub and GitLab repositories can be searched or opened by exact namespace and repository name without an integration credential. API rate limits still apply. The source service uses fixed GitHub.com and GitLab.com hosts. GitLab CI runners are outside this setup.

## GitHub App

1. Create a dedicated GitHub App in the test account. Grant **Repository permissions**: **Metadata: Read-only**, and **Read and write** for **Contents**, **Workflows**, **Pull requests**, **Actions**, **Environments**, **Secrets**, and **Variables** (plus **Webhooks: Read and write** if registering repository webhooks).
2. Install the App on the specific authorized test repositories. Record the App ID and numeric installation ID, and generate an App private key. An installation URL ends in the installation ID.
3. In a DevSecOps workspace, open Repositories and choose Connect provider. Select GitHub and enter the App ID, installation ID and private key in the local HTTPS form. The platform verifies the installation by minting an installation token and checking repository access.
4. For test webhooks use repository webhook registration from project settings. The App-level webhook setting may remain off when using per-repository hooks.

[GitHub App authentication](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/authenticating-as-a-github-app) · [GitHub repository webhook permissions](https://docs.github.com/en/rest/repos/webhooks)

## GitLab

1. Create an expiring scoped GitLab.com access token from an account authorized for the private test project. A `read_api` token supports repository discovery, branches, commits, and snapshots. An `api` token with Maintainer or Owner access to the test project is required to register project hooks. Use a dedicated identity with access limited to the intended test repositories.
2. In the same form choose GitLab and enter the token. The source service verifies it against GitLab's authenticated user API. The connected namespace search is scoped to repositories the provider reports as memberships. Use the exact project path for an authorized repo outside those results.
3. GitLab webhook registration uses the current signing-token API and timestamped signatures.

[GitLab project webhook API](https://docs.gitlab.com/api/project_webhooks/) · [GitLab signed webhooks](https://docs.gitlab.com/user/project/integrations/webhooks/)

## Public callback and disconnect

Configure `WEBHOOK_PUBLIC_ORIGIN` with the operator-controlled HTTPS origin that forwards only `/api/v1/webhooks/` into this deployment. Restart Compose to apply the setting. The local loopback URL is suitable for local verification and cannot receive provider deliveries. Choose **Register webhook** in the project after selecting an authorized repository. Deliveries are verified, deduplicated, and recorded without starting a pipeline.

Use the webhook removal action before disconnecting when provider-side removal is desired. Disconnect deletes platform access to the sealed credential and disables the affected receivers. Short-lived GitHub installation tokens are revoked on a best-effort basis after use. Revoke or rotate the GitLab token or GitHub App key in the provider settings when provider-side credential invalidation is required. Never paste private keys or tokens into issue trackers, commits, or chat.

## Remediation repository writes

The local demonstration writer has its own service identity and private bare Git volume. It creates an approval-scoped branch and serves the immutable archive to the execution broker using the broker-only identity. GitHub and GitLab write adapters require a separately qualified integration and explicit private repository authorization. Provider review remains human-controlled. [Phase 6 report](docs/phase6-remediation.md)

## Managing a GitHub Actions project

Install a GitHub App on a selected repository via GitHub. In the connection form, enter its App ID, private key and installation ID, or enter an installed `owner/repository` for installation lookup. For the managed workflow feature the App needs repository Contents and Workflows write permissions, Pull requests write permission, Actions access for use and monitoring, and read access to repository metadata. Deliver push, pull request, workflow run and workflow job events to a verified receiver. Choose a private repository and a protected target branch for qualification. The workflow PR must be merged in GitHub before platform dispatch.
