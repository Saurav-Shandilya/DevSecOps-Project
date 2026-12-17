# Pipeline Execution & Launch Modes

From **Step 3 (Generate Pipeline)** or **Step 4 (Review & Launch)**, operators can launch pipelines directly onto **GitHub Actions** (default) or run local fixture demonstrations.

![Review and Launch](../screenshots/phase3/review-and-start.png)

## Launch Modes for GitHub Actions

When launching a GitHub Actions workflow (`POST /pipeline/github/workflows` followed by `POST /pipeline/github/workflows/{revision_id}/synchronize`), choose between two clean strategies:

1. **Direct Push & Run (`direct_push: true`):**
   - Commits `.github/workflows/devsecops.yml` directly to the selected branch using `[skip ci]` in the commit message (preventing duplicate push-triggered builds).
   - Immediately dispatches `workflow_dispatch` on GitHub Actions, creates a `pipeline_runs` + `github_executions` ledger entry bound to the `workflow_revision_id`, and transitions straight into live Execution Tracking.
2. **Pull Request Review (`direct_push: false`):**
   - Compares exact byte SHA against any existing workflow file (`base_blob`), creates an isolated branch, commits `.github/workflows/devsecops.yml`, and opens a GitHub Pull Request for team code review before running on CI.

## Controlling Running Executions

Once running (`POST /executions/{run_id}/{action}`):
- **Cancel:** Signals cancellation upstream to GitHub Actions (or expires local worker leases) and updates stage statuses.
- **Rerun / Retry Failed Jobs:** Re-dispatches the workflow or failed jobs cleanly while preserving provenance across `stage_attempts`.
- **Compare Runs (`GET /executions/compare`):** Inspect side-by-side diffs in stage durations, test counts, and finding totals across commits.

