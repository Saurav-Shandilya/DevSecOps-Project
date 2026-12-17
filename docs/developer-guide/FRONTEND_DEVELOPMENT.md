# Frontend Development Guide

Engineering patterns and constraints enforced across `apps/web/src/`.

## Key Rules Enforced by TypeScript & ESLint

1. **Strict TypeScript (`tsc --noEmit`):** All API payloads match backend Pydantic schemas cleanly (`src/api.ts`, `src/pipelines/types.ts`). Notice optional properties such as `Artifact.stage_id` or `Stage.depends_on` must match their declared TypeScript interfaces before `npm run build` passes.
2. **React 19 Hooks Purity (`eslint-plugin-react-hooks 7.0.1`):**
   - Never call synchronous `setState(...)` directly inside a `useEffect` body (`react-hooks/set-state-in-effect` error). Use derived state keys (e.g., query keys or React `key` resets) or event callbacks instead.
   - Maintain complete dependency arrays in `useCallback` / `useMemo`.
   - Call all hooks unconditionally above any early `return` statements (preventing React error #310 in production bundles).
3. **Design Tokens & Accessibility (`DESIGN_SYSTEM.md`):**
   - Preserve semantic light/dark CSS variables so `@xyflow/react`, `recharts`, and `monaco-editor` switch themes cleanly without contrast regressions.
   - Never introduce external Google Fonts `<link>` or CDN `<script>` URLs—Nginx CSP blocks them with `font-src 'self'` and `style-src 'self'`. Always import bundled assets locally.
4. **Lazy Route Code-Splitting (`App.tsx`):** Heavy screens (Pipeline Builder, Execution Tracker, Security Center, AI Agents, Remediation Monaco Diff, Terminal) load via `React.lazy` inside `<Suspense fallback={<Skeleton />}>`. Keep static vs. dynamic imports clean to maximize chunk splitting.

