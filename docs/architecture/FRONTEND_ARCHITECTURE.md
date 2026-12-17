# Frontend Architecture

The frontend application ([apps/web/](../../apps/web/)) is a strict TypeScript **React 19** single-page application bundled by **Vite 7.3.8** and served statically behind **Nginx 1.28-alpine**.

## Module Directory Structure

```text
apps/web/src/
├── App.tsx                 # Root auth gate, workspace switcher, and lazy-loaded route tree
├── shell.tsx               # 232px collapsible sidebar, topbar, Ctrl/Cmd+K command palette, health probe
├── setup-gate.tsx          # Mandatory Workspace Onboarding Gate (GitHub/GitLab + AI provider checks)
├── api.ts                  # Typed HTTP/CSRF client, SSE helpers, role guards, URL builders
├── pages.tsx               # Workspace Overview metrics, Projects catalog, Audit Log page
├── settings.tsx            # Profile, Team invitations, Workspace Settings
├── components/
│   ├── shared.tsx          # Brand, Empty, Failure, Skeleton, Status badges, futureModules registry
│   └── ui/                 # Radix Dialog primitives, accessible Button variants
├── repositories/
│   ├── provider-picker.tsx # Connected accounts (GitHub/GitLab PAT & App forms + live repo preview)
│   ├── wizard.tsx          # 4-step Onboarding Wizard
│   ├── project.tsx         # Configured Project overview
│   └── variables.tsx       # Masked secrets, .env import modal, version history
├── pipelines/
│   ├── types.ts            # Stage, Run, Execution, Artifact, LogItem, Agent contracts
│   ├── builder.tsx         # React Flow DAG builder, Stage Library, Monaco YAML preview & Launch
│   ├── editor.tsx          # Lazy Monaco Editor wrapper (YAML & unified diff modes)
│   └── execution.tsx       # Stage progress, failure report card, agent triggers, xterm-style logs
├── scanning/
│   └── security.tsx        # Security Center, severity breakdown charts, finding review drawer
├── agents/
│   ├── workspace.tsx       # AI Agents dashboard, Investigation trace graph & tool drawer
│   ├── assistant.tsx       # Contextual SSE streaming assistant
│   ├── memory.tsx          # Scoped RAG document viewer & retention manager
│   └── settings.tsx        # BYO AI Provider catalog, probe button, per-agent overrides & budget caps
├── remediation/
│   ├── workspace.tsx       # Remediation dashboard, Monaco diff proposal page, Approval Center, Comparison
│   └── panels.tsx          # Shared investigation-to-remediation cross-links
├── delivery/
│   └── workspace.tsx       # Releases, Deployments, Target OIDC bindings, Environments
└── terminal/
    └── web-terminal.tsx    # Interactive browser terminal shell (/workspaces/:id/terminal)
```

## Key Engineering Choices

1. **CSP-Strict Assets:** Nginx forbids inline scripts and external font hosts (`font-src 'self'`, `style-src 'self'`). Both `@fontsource-variable/geist` and `@fontsource-variable/jetbrains-mono` plus Monaco assets ship locally inside the container image.
2. **State & Real-Time Updates:** TanStack Query (`5.90.12`) handles caching and polling intervals while execution/investigation views layer EventSource/streaming SSE cursors cleanly without calling synchronous `setState` inside React effects (`react-hooks/set-state-in-effect` clean).
3. **Theme System:** Defaults to high-contrast light mode (`#F8FAFC` background / `#0F172A` ink) and persists per-user dark mode preferences (`#0F172A` background / `#111C31` surface) via `PATCH /me/preferences` and a first-paint `localStorage` cache (`DESIGN_SYSTEM.md`).

