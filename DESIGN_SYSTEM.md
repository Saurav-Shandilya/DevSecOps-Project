# Design system and application layout

## Theme and typography

Light is the default for new users and the sign-in experience. Users can explicitly choose dark from the header or user settings. Persist the preference on the account, cache only the setting for first paint, and apply account preference after authentication. Use semantic theme tokens across Tailwind, Shadcn component variants, React Flow, Recharts, Monaco and xterm.js.

| Token | Light | Dark |
| --- | --- | --- |
| Application background | `#F8FAFC` | `#0F172A` |
| Surface | `#FFFFFF` | `#111C31` |
| Primary text | `#0F172A` | `#F8FAFC` |
| Secondary text | `#64748B` | `#94A3B8` |
| Border | `#E2E8F0` | `#334155` |
| Accent | `#2563EB` | `#60A5FA` |
| Success | `#16A34A` | `#4ADE80` |
| Warning | `#D97706` | `#FBBF24` |
| Error | `#DC2626` | `#F87171` |

Use Geist for interface text and JetBrains Mono for paths, SHAs, logs, code and terminal output. Use 14 px body, 12 px metadata, and 22–24 px page titles with clear hierarchies. Use a 4 px spacing grid, typical 36–40 px desktop rows, 6–8 px form/panel radius, subtle borders, and shadows for floating overlays. Prefer whitespace and alignment. Use reduced motion preferences and short opacity or movement transitions around state changes.

Use semantic foreground and outline tokens where base colors have insufficient contrast. On light surfaces, use `#475569` for small muted text on the app background, `#15803D` for success text, `#92400E` for warning text, and `#64748B` where control boundaries or chart strokes need stronger separation. Use `#0F172A` text on filled dark-theme accent controls and `#FFFFFF` on filled light-theme primary buttons. Verify combinations in context. Target WCAG 2.2 AA with visible focus, labels and accessible names, keyboard support, text alongside status colors, and screen-reader announcements for meaningful state changes. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

## Navigation

Use a collapsible 232 px navigation sidebar and a 56 px top bar. The narrow rail retains accessible names for icon links. At mobile widths use a navigation drawer and prioritize breadcrumb, workspace, and contextual action. The top bar includes breadcrumbs, workspace selector, filtered global search/command palette (Ctrl/⌘+K), notifications, service status, theme switch and profile.

| Group | Destinations |
| --- | --- |
| Workspace | Overview, Projects, Repositories |
| Development | Pipelines, Pipeline Builder, Builds, Test Reports |
| Security | Security Center, Vulnerabilities, Dependencies, Secrets, SBOM |
| Intelligence | AI Agents, AI Assistant, Remediation, Agent Memory |
| Operations | Deployments, Environments, Approvals, Artifacts |
| Administration | Team, Integrations, Audit Logs, Settings |

Show links that have shipped and are authorized. Projects expose Overview, Repository, Pipelines, Security, AI Analysis, Deployments, and Settings. Settings groups cover general, repository, build and runtime, environment variables, secrets, pipelines, policies, agent permissions, targets, domains, webhooks, team, deployment history, and danger zone. Place destructive actions behind an explicit confirmation with the exact affected project and given effect. Retain shareable filter state in URLs and keep unsaved work in server drafts.

## Wizard

Use a left stepper and focused main form with a compact review summary desktop layout. At narrow widths show the current step and expandable progress above a one-column form. Provide a primary next action, secondary back/save action, persistent explanation of blocking issues, saved/unsaved state, and accessible summary links that move focus to an invalid field. Show ready, needs configuration, checking, and conflicting states with text and icon. Resume at the latest valid context after a refresh or browser change.

| Step | Primary surface | User feedback |
| --- | --- | --- |
| 1. Import repository | Provider selection, repo list, branch/root controls, commit and access preview | Clear distinction between connecting an integration, importing source, and opening an existing project. |
| 2. Detect project | Findings list grouped by runtime, files, commands and requirements | Source provenance by path and commit, ambiguous roots, and explicit override controls. |
| 3. Configure build | Preset, commands, directories, port, runtime, timeout and Dockerfile | Field-level validation and original detection for overridden values. |
| 4. Configure variables | Compact name/classification/status/scope/availability table and manual, paste, or upload entry | Masked rows, write-only replacement, duplicates and client-exposure warnings, missing-variable filter, confirmation to skip when eligible. |
| 5. Configure pipeline | React Flow canvas with node inspector and accessible stage list | Locked mandatory checks, optional checks, stage errors and YAML preview. |
| 6. Configure policies | Inherited versus editable controls with impact on deployment, coverage, retries and remediations | Rule-level blockers and capability-based read-only controls. |
| 7. Configure deployment | Authorized target selector, health and rollout fields, preflight action | Expiration, readiness, credential scope and safe validation errors. |
| 8. Review and start | Summaries of config, variables, DAG, policy, agent permissions and approvals | Metadata-only review with links back to relevant steps. Primary action reads **Start DevSecOps Pipeline** and displays the created run on acceptance. |

Variable forms must keep stored values masked. Require a new value on replacement, render errors that contain no submitted values, and clear transient inputs after a successful submission. Render the same metadata contract in review and post-deployment settings. On a concurrent edit, preserve safe local fields and offer reload or reapply after reviewing the new version.

## Product surfaces

- **Overview.** Show repository and project counts, pipeline executions, success rate, failed builds, average duration, open/critical findings, pending approvals, successful deployments, active agents and verified remediations. Consolidate cards in compact groups, with pipeline trend, severity breakdown, recent runs, recent deployments, agent timeline, project health and action center. Filter by date, project and environment when applicable. Count success rate over successful plus failed completed runs, with cancellation and pending states visible separately. Calculate average from completed measured runs and mark empty denominators. Show applicable time/state definitions for current counts and filtered trends.
- **Pipeline builder.** Node graph plus an inspector for tool choices, dependencies, conditions, retries, timeouts, environment refs, security thresholds, and approvals. Display stage name, state, duration, findings, retries and associated agent wherever recorded. Support drag/add/connect and equivalent keyboard-accessible list actions. Use Monaco YAML preview/edit/validation with explicit export compatibility.
- **Execution.** Show branch, SHA, trigger, status and elapsed duration. Use tabs for graph, stage details, xterm.js logs, reports, findings, artifacts and AI analysis. Support cancellation, retry, rerun, log download/filter/search and expandable stages. Pause follow when scrolling upward, show reconnect status and resume on the durable cursor.
- **Security Center.** Use severity breakdown, trend, type/repository/scanner filters, sortable results, evidence drawer, review/assignment and export. Mark data freshness and missing scanner coverage. Mask secret evidence in row summaries.
- **AI and remediation.** Use event-driven React Flow states and animate edges only when tool/agent events are recorded and motion is enabled. Provide an accessible task list and detail drawer with duration, inputs, calls, memory, outputs, approvals, and evidence. The assistant streams scoped answers with source links and distinguishes observations from hypotheses. Show Monaco before/after diffs, affected paths, risks and validation requirements in remediation approval.
- **Operations.** Show explicit policy blockers, requester/reviewer, environment and immutable version. Approval and rollback screens show the exact action. Deployment history includes health verification and links only for verified endpoints.

Use stable-height skeletons during loading, task-specific empty states, consistent error messages with retry when possible, and announced success feedback. Preserve tab order and return focus after closing dialogs. Graphs, charts, terminals and editors get accessible alternatives or text summaries. Test widths at 360, 768 and 1440 px, plus keyboard, reduced-motion, zoom and contrast in both themes.

Phase 2 uses a persistent eight-step rail with action controls for steps 1–4. Provider results place namespace, provider icon, visibility, language where reported, and update time on one row. Detection shows source evidence and expandable file groups alongside application candidates. Build suggestions remain editable. The variable grid displays classification, availability, configured or missing status, and metadata-only version history. The upload and paste flows show names and collisions before applying changes. Planned steps remain labeled with their delivery phase.

## Phase 3 delivery surfaces

Execution nodes show persisted status, service, tools, availability, and observed durations. Pending stages use a neutral treatment. Blue, green, red, amber, and gray distinguish running, succeeded, failed, blocked, and unavailable work. The graph supports zoom, a minimap, and full-screen view. The terminal uses JetBrains Mono and timestamps. Graph animation follows persisted execution events and respects reduced-motion preferences.


## Phase 5 investigation surfaces

AI Agents uses the same light-first workspace shell and persisted dark preference. Investigation detail places timeline, analysis and source references in three labeled panels on wide screens and stacks them on narrow screens. The React Flow graph uses persisted dependencies and activates connections from recorded task events. The assistant streams investigation progress and displays validated sections with links to evidence. Status, observations and hypotheses use text labels alongside color so they remain distinguishable across themes.

## Remediation workspace

The light-first dashboard shows stored status and activity. Proposal detail uses an evidence column, a read-only Monaco diff, and a risk and approval column. The layout collapses for narrow viewports. The Approval Center groups pending and historical requests and preserves the exact patch and audit links. Before-and-after comparisons show recorded values and visible coverage gaps. [Phase 6 report](docs/phase6-remediation.md)
