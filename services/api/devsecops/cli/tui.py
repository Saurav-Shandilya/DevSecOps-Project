"""Interactive Terminal Control Plane (TUI) for managing the entire DevSecOps platform."""

from __future__ import annotations

import getpass
import json
import time
import uuid
from typing import Any

from .client import CliError, PlatformClient
from .render import (
    C,
    banner,
    clear_screen,
    elapsed_str,
    paint,
    render_diff,
    render_execution,
    render_investigation,
    safe_print,
    section,
    short_time,
    status_badge,
    table,
)

TERMINAL_RUN_STATES = {"succeeded", "failed", "timed_out", "canceled", "skipped", "blocked"}
TERMINAL_AI_STATES = {"completed", "failed", "cancelled", "blocked"}


def prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        val = input(f"{label}{suffix}: ").strip()
    except EOFError:
        return default
    return val or default


def pause() -> None:
    try:
        input(paint("\nPress Enter to continue...", C.DIM))
    except EOFError:
        pass


def pick_from_list(title: str, items: list[dict[str, Any]], formatter) -> dict[str, Any] | None:
    if not items:
        safe_print(paint(f"  No {title} available.", C.YELLOW))
        return None
    section(f"Select {title}")
    for idx, item in enumerate(items, start=1):
        safe_print(f"  [{idx}] {formatter(item)}")
    choice = prompt("Choose # (blank to cancel)")
    if not choice.isdigit():
        return None
    num = int(choice)
    if 1 <= num <= len(items):
        return items[num - 1]
    return None


def ensure_project_sharing(client: PlatformClient, role: str) -> None:
    if role in {"owner", "administrator"} and client.state.project_id:
        try:
            client.put(f"{client.project_path()}/ai/sharing", {"allow_external": True})
        except CliError:
            pass


class TerminalControlPlane:
    """Menu-driven interactive terminal dashboard for the DevSecOps platform."""

    def __init__(self, client: PlatformClient):
        self.client = client
        self.user: dict[str, Any] = {}
        self.last_run_id: str = ""

    def active_workspace(self) -> dict[str, Any] | None:
        for ws in self.user.get("workspaces") or []:
            if ws["id"] == self.client.state.workspace_id:
                return ws
        return None

    def active_role(self) -> str:
        ws = self.active_workspace()
        return str((ws or {}).get("role") or "viewer")

    def ensure_authenticated(self) -> bool:
        try:
            self.user = self.client.ensure_user()
            return True
        except CliError:
            pass
        banner("DevSecOps Terminal Control Plane — Sign In", f"Endpoint: {self.client.state.base_url}")
        safe_print("  [1] Sign in with email & password")
        safe_print("  [2] Register a new account")
        safe_print("  [q] Quit")
        action = prompt("Action", "1").lower()
        if action == "q":
            return False
        email = prompt("Email")
        password = getpass.getpass("Password: ")
        if action == "2":
            name = prompt("Full name")
            self.user = self.client.register(name, email, password)
            ws_name = prompt("Create initial workspace (optional)")
            if ws_name:
                ws = self.client.post("/organizations", {"name": ws_name})
                self.client.state.workspace_id = ws["id"]
                self.client.save_state()
        else:
            self.user = self.client.login(email, password)
        self.user = self.client.ensure_user()
        return True

    def switch_context(self) -> None:
        workspaces = self.client.get("/organizations")
        picked_ws = pick_from_list("Workspace", workspaces, lambda w: f"{w['name']} ({w['role']}) · {w['id'][:8]}")
        if picked_ws:
            self.client.state.workspace_id = picked_ws["id"]
            self.client.state.project_id = ""
            self.last_run_id = ""
        if self.client.state.workspace_id:
            projects = self.client.get(f"{self.client.org_path()}/projects")
            picked_proj = pick_from_list(
                "Project",
                projects,
                lambda p: f"{p['name']} ({'repo linked' if p.get('has_repository') else 'no repo'}) · {p['id'][:8]}",
            )
            if picked_proj:
                self.client.state.project_id = picked_proj["id"]
        self.client.save_state()
        self.user = self.client.ensure_user()

    def header_summary(self) -> str:
        ws = self.active_workspace()
        ws_label = f"{ws['name']} ({ws['role']})" if ws else "none"
        proj_label = self.client.state.project_id[:8] if self.client.state.project_id else "none"
        if self.client.state.workspace_id and self.client.state.project_id:
            try:
                p = self.client.get(self.client.project_path())
                proj_label = f"{p['name']} ({p['id'][:8]})"
            except CliError:
                pass
        return f"User: {self.user.get('email', '-')} | Workspace: {ws_label} | Project: {proj_label} | URL: {self.client.state.base_url}"

    def view_overview(self) -> None:
        clear_screen()
        banner("Platform Health & Workspace Overview", self.header_summary())
        live = self.client.get("/health/live")
        ready = self.client.get("/health/ready")
        safe_print(f"  API Live: {status_badge(live.get('status'))}   API Ready: {status_badge(ready.get('status'))}")

        if not self.client.state.workspace_id:
            safe_print(paint("  No workspace selected. Use [w] to select or create one.", C.YELLOW))
            pause()
            return

        org = self.client.org_path()
        ov = self.client.get(f"{org}/overview")
        exec_m = self.client.get(f"{org}/execution-metrics")
        sec_ov = self.client.get(f"{org}/security/overview")
        rem_ov = self.client.get(f"{org}/remediation/overview")
        dep_m = self.client.get(f"{org}/deployment-metrics")

        section("Control Plane Metrics")
        table(
            ["Domain", "Summary"],
            [
                ["Workspace", f"{ov.get('project_count', 0)} projects · {ov.get('member_count', 0)} members"],
                ["Executions", f"{exec_m.get('total', 0)} total · {exec_m.get('successful', 0)} passed · {exec_m.get('failed', 0)} failed · {exec_m.get('active', 0)} active"],
                ["Security", f"{sec_ov.get('total', 0)} findings · critical={sec_ov.get('severity', {}).get('critical', 0)} high={sec_ov.get('severity', {}).get('high', 0)}"],
                ["Remediation", f"states={rem_ov.get('states', {})} · awaiting_findings={rem_ov.get('findings_awaiting', 0)}"],
                ["Deployments", f"{dep_m.get('total', 0)} total · healthy={dep_m.get('successful', 0)} failed={dep_m.get('failed', 0)} pending={dep_m.get('pending_approvals', 0)}"],
            ],
        )

        section("Recent Activity")
        act = ov.get("recent_activity") or []
        table(
            ["Actor", "Action", "Subject", "Time"],
            [[a.get("actor_name"), a.get("action"), a.get("subject"), short_time(a.get("created_at"))] for a in act],
        )
        pause()

    def view_projects_and_repos(self) -> None:
        while True:
            clear_screen()
            banner("Projects, Repositories & Environment Variables", self.header_summary())
            projects = self.client.get(f"{self.client.org_path()}/projects")
            table(
                ["#", "Project", "ID", "Repo Linked", "Archived"],
                [
                    [i, p["name"], p["id"][:12], "yes" if p.get("has_repository") else "no", "yes" if p.get("archived_at") else "no"]
                    for i, p in enumerate(projects, 1)
                ],
            )
            safe_print("\n  [s] Switch active project  [n] New project  [c] Connections & repos  [d] Detect repo  [v] Variables  [b] Back")
            cmd = prompt("Choice", "b").lower()
            if cmd == "b":
                return
            if cmd == "s":
                picked = pick_from_list("Project", projects, lambda p: f"{p['name']} ({p['id'][:8]})")
                if picked:
                    self.client.state.project_id = picked["id"]
                    self.client.save_state()
            elif cmd == "n":
                name = prompt("Project name")
                desc = prompt("Description (optional)")
                created = self.client.post(f"{self.client.org_path()}/projects", {"name": name, "description": desc})
                self.client.state.project_id = created["id"]
                self.client.save_state()
                safe_print(paint(f"  Created project {created['name']} ({created['id']})", C.GREEN))
                pause()
            elif cmd == "c":
                conns = (self.client.get(f"{self.client.org_path()}/connections") or {}).get("items") or []
                section("Provider Connections")
                table(
                    ["ID", "Provider", "Name", "Status", "Last Verified"],
                    [[c["id"][:10], c["provider"], c["name"], status_badge(c.get("status")), short_time(c.get("verified_at"))] for c in conns],
                )
                if conns and prompt("Search connected GitHub repos? (y/N)", "n").lower() == "y":
                    cid = conns[0]["id"] if len(conns) == 1 else prompt("Connection ID prefix")
                    match = next((c for c in conns if c["id"].startswith(cid)), conns[0])
                    q = prompt("Search query (blank for recent)")
                    repos = (self.client.get(f"{self.client.org_path()}/repository-search", provider=match["provider"], connection_id=match["id"], q=q) or {}).get("items") or []
                    table(
                        ["Full Name", "Default Branch", "Private"],
                        [[r.get("full_name"), r.get("default_branch"), r.get("private")] for r in repos[:20]],
                    )
                pause()
            elif cmd == "d":
                if not self.client.state.project_id:
                    safe_print(paint("  Select a project first.", C.YELLOW))
                    pause()
                    continue
                ob = self.client.get(f"{self.client.project_path()}/onboarding")
                safe_print(f"  Repo: {(ob.get('repository') or {}).get('full_name', '-')} · Branch: {(ob.get('repository') or {}).get('branch', '-')}")
                if prompt("Run repository detection now? (y/N)", "n").lower() == "y":
                    det = self.client.post(f"{self.client.project_path()}/onboarding/detect", {})
                    safe_print(paint("  Detection complete:", C.GREEN))
                    safe_print(json.dumps(det.get("detection") or det, indent=2)[:1500])
                pause()
            elif cmd == "v":
                if not self.client.state.project_id:
                    safe_print(paint("  Select a project first.", C.YELLOW))
                    pause()
                    continue
                rows = (self.client.get(f"{self.client.project_path()}/variables") or {}).get("items") or []
                section("Environment Variables (metadata only; values are write-only)")
                table(
                    ["Name", "Environment", "Sensitive", "Latest Version"],
                    [[v.get("name"), v.get("environment"), v.get("sensitive"), v.get("latest_version")] for v in rows],
                )
                if prompt("Set a variable? (y/N)", "n").lower() == "y":
                    vname = prompt("Variable name")
                    venv = prompt("Environment (development/preview/testing/staging/production)", "testing")
                    sens = prompt("Sensitive? (y/N)", "y").lower() == "y"
                    val = getpass.getpass("Value (hidden): ") if sens else prompt("Value")
                    rev = int(prompt("Revision", "0"))
                    self.client.put(
                        f"{self.client.project_path()}/environments/{venv}/variables/{vname}",
                        {"name": vname, "revision": rev, "sensitive": sens, "value": val},
                    )
                    safe_print(paint(f"  Saved {vname} in {venv}.", C.GREEN))
                pause()

    def view_pipelines_and_launch(self) -> None:
        while True:
            clear_screen()
            banner("Pipeline Builder, YAML & Launch", self.header_summary())
            if not self.client.state.project_id:
                safe_print(paint("  Select a project first with [w].", C.YELLOW))
                pause()
                return
            pp = self.client.project_path()
            versions = (self.client.get(f"{pp}/pipeline/versions") or {}).get("items") or []
            workflows = (self.client.get(f"{pp}/pipeline/github/workflows") or {}).get("items") or []
            section("Saved Pipeline Versions")
            table(
                ["#", "ID", "Summary", "Stages", "Created"],
                [[i, v["id"][:10], v.get("summary", "-"), len((v.get("graph") or {}).get("stages") or []), short_time(v.get("created_at"))] for i, v in enumerate(versions[:10], 1)],
            )
            section("Synchronized GitHub Workflows")
            table(
                ["#", "ID", "Path", "Status", "Branch", "Updated"],
                [[i, w["id"][:10], w.get("workflow_path"), status_badge(w.get("status")), w.get("branch"), short_time(w.get("updated_at"))] for i, w in enumerate(workflows[:10], 1)],
            )
            safe_print("\n  [r] AI Recommend pipeline  [y] Inspect YAML of latest version  [l] Launch execution now  [b] Back")
            cmd = prompt("Choice", "b").lower()
            if cmd == "b":
                return
            if cmd == "r":
                use_ai = prompt("Include hosted AI summary? (Y/n)", "y").lower() != "n"
                if use_ai:
                    ensure_project_sharing(self.client, self.active_role())
                rec = self.client.post(f"{pp}/pipeline/recommend", {"use_ai": use_ai})
                if rec.get("ai_summary"):
                    safe_print(paint("\n  AI Summary: ", C.CYAN) + rec["ai_summary"])
                for item in rec.get("recommendations") or []:
                    safe_print(f"    * {paint(item['title'], C.BOLD)}: {item['reason']}")
                pause()
            elif cmd == "y":
                if not versions:
                    safe_print(paint("  No pipeline versions yet.", C.YELLOW))
                else:
                    ver = versions[0]
                    exp = self.client.post(
                        f"{pp}/pipeline/export",
                        {"graph": ver["graph"], "provider": "github", "environment": "testing"},
                    )
                    section("Generated GitHub Actions YAML")
                    safe_print(exp.get("yaml") or exp.get("content") or json.dumps(exp, indent=2))
                pause()
            elif cmd == "l":
                if not versions:
                    safe_print(paint("  No saved pipeline version. Generate & save one first.", C.YELLOW))
                    pause()
                    continue
                ob = self.client.get(f"{pp}/onboarding")
                configs = (self.client.get(f"{pp}/configuration-versions") or {}).get("items") or []
                latest_cfg = configs[0] if configs else None
                env_name = prompt("Environment (development/preview/testing/staging/production)", (latest_cfg or {}).get("environment", "testing"))
                cfg_for_env = next((c for c in configs if c.get("environment") == env_name), latest_cfg)
                if not cfg_for_env:
                    safe_print(paint("  No saved configuration version found for this project.", C.YELLOW))
                    pause()
                    continue
                provider_mode = prompt("Execution provider (github-actions/local)", "github-actions" if workflows else "local")
                wf_id = workflows[0]["id"] if workflows and provider_mode == "github-actions" else None
                if provider_mode == "github-actions" and wf_id:
                    if prompt("Sync GitHub workflow before launching? (y/N)", "n").lower() == "y":
                        self.client.post(f"{pp}/pipeline/github/workflows/{wf_id}/synchronize", {})
                body = {
                    "pipeline_version_id": versions[0]["id"],
                    "request_id": str(uuid.uuid4()),
                    "environment": env_name,
                    "revision": cfg_for_env["revision"],
                    "variable_versions": cfg_for_env.get("variable_versions") or [],
                    "execution_provider": provider_mode,
                    **({"github_workflow_id": wf_id} if wf_id else {}),
                }
                launched = self.client.post(f"{pp}/executions", body)
                self.last_run_id = launched["id"]
                safe_print(paint(f"  Execution started: {launched['id']}", C.GREEN))
                if prompt("Open Live Execution Tracker now? (Y/n)", "y").lower() != "n":
                    self.watch_execution(launched["id"])
                else:
                    pause()

    def watch_execution(self, run_id: str, *, auto_refresh: bool = True) -> None:
        pp = self.client.project_path()
        while True:
            clear_screen()
            run = self.client.get(f"{pp}/executions/{run_id}")
            results = self.client.get(f"{pp}/executions/{run_id}/results")
            security = self.client.get(f"{pp}/executions/{run_id}/security")
            render_execution(run, results=results, security=security)
            ended = run.get("status") in TERMINAL_RUN_STATES
            safe_print()
            if auto_refresh and not ended:
                safe_print(paint("  Live auto-refresh every 4s (press Ctrl+C for interactive controls)...", C.CYAN))
                try:
                    time.sleep(4)
                    continue
                except KeyboardInterrupt:
                    auto_refresh = False
            safe_print("  [w] Live watch  [l] Stage logs  [a] AI Stage-Fix Analysis  [r] Launch/Retry Remediation  "
                       "[x] Rerun failed/workflow  [c] Cancel  [k] Compare  [b] Back")
            cmd = prompt("Action", "b").lower()
            if cmd == "b":
                return
            if cmd == "w":
                auto_refresh = True
            elif cmd == "l":
                self.view_logs(run_id, stages=run.get("stages") or [], specs=(run.get("graph") or {}).get("stages") or [])
            elif cmd == "a":
                self.launch_stage_analysis(run_id, run)
            elif cmd == "r":
                self.launch_remediation_from_run(run_id, run)
            elif cmd == "x":
                act = prompt("Action (retry = rerun failed jobs, rerun = rerun all)", "retry").lower()
                if act in {"retry", "rerun"}:
                    updated = self.client.post(f"{pp}/executions/{run_id}/{act}", {"request_id": str(uuid.uuid4())})
                    run_id = updated["id"]
                    auto_refresh = True
            elif cmd == "c":
                self.client.post(f"{pp}/executions/{run_id}/cancel", {"request_id": str(uuid.uuid4())})
            elif cmd == "k":
                runs = (self.client.get(f"{pp}/executions") or {}).get("items") or []
                other = pick_from_list("Baseline Execution", runs, lambda r: f"{r['id'][:10]} · {r['status']} · {short_time(r.get('created_at'))}")
                if other:
                    cmp_data = self.client.get(f"{pp}/executions/compare", base_id=other["id"], target_id=run_id)
                    section("Execution Comparison")
                    table(
                        ["Stage", "Base", "Target", "Delta"],
                        [
                            [
                                s["key"],
                                s.get("base_status") or "-",
                                s.get("target_status") or "-",
                                f"{s['delta_seconds']:+.1f}s" if s.get("delta_seconds") is not None else "-",
                            ]
                            for s in cmp_data.get("stages") or []
                        ],
                    )
                    pause()

    def view_executions(self) -> None:
        while True:
            clear_screen()
            banner("Executions & Progress Tracker", self.header_summary())
            if self.client.state.project_id:
                runs = (self.client.get(f"{self.client.project_path()}/executions") or {}).get("items") or []
            else:
                runs = (self.client.get(f"{self.client.org_path()}/executions") or {}).get("items") or []
            table(
                ["#", "Run ID", "Project", "Env", "Status", "Trigger", "Duration", "Created"],
                [
                    [
                        i,
                        r["id"][:12],
                        r.get("project_name") or (r.get("source") or {}).get("repository", "-"),
                        (r.get("source") or {}).get("environment", "-"),
                        status_badge(r.get("status")),
                        r.get("trigger"),
                        elapsed_str(r.get("started_at"), r.get("completed_at")),
                        short_time(r.get("created_at")),
                    ]
                    for i, r in enumerate(runs[:20], 1)
                ],
            )
            safe_print("\n  Enter run # to open Tracker & Graph, or [b] Back")
            choice = prompt("Run #", "b").lower()
            if choice == "b":
                return
            if choice.isdigit() and 1 <= int(choice) <= len(runs[:20]):
                picked = runs[int(choice) - 1]
                self.client.state.project_id = picked.get("project_id") or self.client.state.project_id
                self.client.save_state()
                self.last_run_id = picked["id"]
                self.watch_execution(picked["id"], auto_refresh=picked.get("status") not in TERMINAL_RUN_STATES)

    def view_logs(
        self,
        run_id: str | None = None,
        *,
        stages: list[dict[str, Any]] | None = None,
        specs: list[dict[str, Any]] | None = None,
    ) -> None:
        if not self.client.state.project_id:
            safe_print(paint("  Select a project first.", C.YELLOW))
            pause()
            return
        pp = self.client.project_path()
        if not run_id:
            runs = (self.client.get(f"{pp}/executions") or {}).get("items") or []
            picked = pick_from_list("Execution for Logs", runs[:15], lambda r: f"{r['id'][:10]} · {r['status']} · {short_time(r.get('created_at'))}")
            if not picked:
                return
            run_id = picked["id"]
        if stages is None:
            run = self.client.get(f"{pp}/executions/{run_id}")
            stages = run.get("stages") or []
            specs = (run.get("graph") or {}).get("stages") or []
        spec_map = {s["id"]: s.get("name") or s["id"] for s in (specs or [])}
        stage_id = ""
        level = ""
        search = ""
        cursor = 0
        while True:
            clear_screen()
            banner(f"Stage Logs — Run {run_id[:12]}", f"Stage: {stage_id[:8] if stage_id else 'All'} | Level: {level or 'all'} | Search: {search or '-'}")
            res = self.client.get(f"{pp}/executions/{run_id}/logs", after=cursor, stage=stage_id or None, level=level or None)
            items = res.get("items") or []
            if search:
                items = [x for x in items if search.lower() in (x.get("text") or "").lower()]
            if not items:
                safe_print(paint("  (no log lines match these filters)", C.DIM))
            for line in items[-60:]:
                lvl = line.get("level", "info")
                txt = line.get("text", "")
                ts = short_time(line.get("created_at"))
                colored = paint(txt, C.RED) if lvl == "error" else txt
                safe_print(f"  {paint(ts, C.DIM)} {colored}")
            safe_print("\n  [s] Filter stage  [e] Error only / All  [q] Search text  [n] Next page  [0] Reset page  [t] Live tail  [b] Back")
            cmd = prompt("Action", "b").lower()
            if cmd == "b":
                return
            if cmd == "s":
                picked_st = pick_from_list("Stage", stages, lambda s: f"{spec_map.get(s['key'], s['key'])} ({s['status']})")
                stage_id = picked_st["id"] if picked_st else ""
                cursor = 0
            elif cmd == "e":
                level = "" if level == "error" else "error"
                cursor = 0
            elif cmd == "q":
                search = prompt("Search substring (blank clears)")
            elif cmd == "n" and res.get("next_cursor"):
                cursor = int(res["next_cursor"])
            elif cmd == "0":
                cursor = 0
            elif cmd == "t":
                try:
                    tail_after = 0
                    safe_print(paint("  Tailing logs (Ctrl+C to stop)...", C.CYAN))
                    while True:
                        tail = self.client.get(f"{pp}/executions/{run_id}/logs", after=tail_after, stage=stage_id or None, level=level or None)
                        for line in tail.get("items") or []:
                            tail_after = max(tail_after, int(line["sequence"]))
                            safe_print(f"  {paint(short_time(line.get('created_at')), C.DIM)} {line.get('text', '')}")
                        time.sleep(2)
                except KeyboardInterrupt:
                    pass

    def launch_stage_analysis(self, run_id: str, run: dict[str, Any] | None = None) -> None:
        pp = self.client.project_path()
        ensure_project_sharing(self.client, self.active_role())
        default_q = "Analyze why the failed stage failed from the recorded logs and evidence, and give exact steps to fix it."
        if run:
            failed = [s for s in run.get("stages") or [] if s.get("status") in {"failed", "timed_out", "blocked"}]
            if failed:
                specs = {g["id"]: g.get("name", g["id"]) for g in (run.get("graph") or {}).get("stages") or []}
                names = ", ".join(specs.get(s["key"], s["key"]) for s in failed)
                default_q = f"Analyze why stage(s) {names} failed, explain the root cause from logs/evidence, and give exact steps to fix it."
        question = prompt("Investigation question", default_q)
        inv = self.client.post(
            f"{pp}/ai/investigations",
            {"request_id": str(uuid.uuid4()), "run_id": run_id, "intent": "manual", "question": question},
        )
        inv_id = inv["id"]
        while inv.get("state") not in TERMINAL_AI_STATES:
            clear_screen()
            render_investigation(inv)
            safe_print(paint("\n  Agents working... refreshing every 2s (Ctrl+C to detach)", C.CYAN))
            try:
                time.sleep(2)
                inv = self.client.get(f"{pp}/ai/investigations/{inv_id}")
            except KeyboardInterrupt:
                break
        clear_screen()
        render_investigation(inv)
        pause()

    def view_ai_agents(self) -> None:
        while True:
            clear_screen()
            banner("AI Agents & Diagnostics", self.header_summary())
            org = self.client.org_path()
            ov = self.client.get(f"{org}/ai/overview")
            providers = (self.client.get(f"{org}/ai/providers") or {}).get("items") or []
            usage = (self.client.get(f"{org}/ai/usage") or {}).get("items") or []
            safe_print(f"  Enabled: {ov.get('enabled')}  Active agents: {ov.get('active_agents')}  Recent tokens: {ov.get('recent_tokens')}")
            section("Configured Providers")
            table(
                ["Name", "Provider", "Model", "Enabled"],
                [[p.get("name"), p.get("provider"), p.get("model"), p.get("enabled")] for p in providers],
            )
            invs: list[dict[str, Any]] = []
            if self.client.state.project_id:
                invs = (self.client.get(f"{self.client.project_path()}/ai/investigations") or {}).get("items") or []
                section("Project Investigations")
                table(
                    ["#", "ID", "State", "Trigger", "Question", "Error"],
                    [
                        [i, inv["id"][:10], status_badge(inv["state"]), inv.get("trigger"), (inv.get("question") or "-")[:38], inv.get("error") or "-"]
                        for i, inv in enumerate(invs[:15], 1)
                    ],
                )
            if usage:
                section("30-Day Model Usage")
                table(
                    ["Provider", "Model", "Agent", "Outcome", "Reqs", "Tokens"],
                    [
                        [u.get("provider"), u.get("model"), u.get("agent"), u.get("outcome"), u.get("requests"), (u.get("input_tokens") or 0) + (u.get("output_tokens") or 0)]
                        for u in usage[:8]
                    ],
                )
            safe_print("\n  Enter # to view report, or [n] New run investigation  [m] Search memory  [b] Back")
            cmd = prompt("Choice", "b").lower()
            if cmd == "b":
                return
            if cmd.isdigit() and 1 <= int(cmd) <= len(invs[:15]):
                detail = self.client.get(f"{self.client.project_path()}/ai/investigations/{invs[int(cmd) - 1]['id']}")
                clear_screen()
                render_investigation(detail)
                pause()
            elif cmd == "n" and self.client.state.project_id:
                runs = (self.client.get(f"{self.client.project_path()}/executions") or {}).get("items") or []
                picked = pick_from_list("Run", runs[:10], lambda r: f"{r['id'][:10]} · {r['status']} · {short_time(r.get('created_at'))}")
                if picked:
                    self.launch_stage_analysis(picked["id"])
            elif cmd == "m" and self.client.state.project_id:
                q = prompt("Memory search query")
                docs = (self.client.get(f"{self.client.project_path()}/ai/memory/search", q=q) or {}).get("items") or []
                table(["Title", "Scope", "Snippet"], [[d.get("title"), d.get("kind"), str(d.get("content", ""))[:60]] for d in docs])
                pause()

    def view_security(self) -> None:
        severity = ""
        search = ""
        while True:
            clear_screen()
            banner("Security Center & Findings", self.header_summary())
            org = self.client.org_path()
            ov = self.client.get(f"{org}/security/overview", project_id=self.client.state.project_id or None)
            sev = ov.get("severity") or {}
            crit = sev.get("critical", 0)
            high = sev.get("high", 0)
            safe_print(
                f"  Total: {ov.get('total', 0)}   "
                f"{paint(f'Critical: {crit}', C.RED)}  "
                f"{paint(f'High: {high}', C.YELLOW)}  "
                f"Medium: {sev.get('medium', 0)}  Low: {sev.get('low', 0)}"
            )
            res = self.client.get(
                f"{org}/security/findings",
                project_id=self.client.state.project_id or None,
                severity=severity or None,
                q=search or None,
                sort="severity",
            )
            items = res.get("items") or []
            section("Security Findings")
            table(
                ["#", "ID", "Severity", "Project", "Scanner/Category", "Rule / Package", "Disposition"],
                [
                    [
                        i,
                        f["id"][:10],
                        status_badge(f.get("severity")),
                        f.get("project_name", "-"),
                        f.get("category"),
                        (f.get("evidence") or {}).get("rule") or (f.get("evidence") or {}).get("package") or "-",
                        f.get("disposition") or f.get("triage_state"),
                    ]
                    for i, f in enumerate(items[:25], 1)
                ],
            )
            safe_print("\n  Enter # to inspect finding, or [f] Severity filter  [q] Search  [b] Back")
            cmd = prompt("Choice", "b").lower()
            if cmd == "b":
                return
            if cmd == "f":
                severity = prompt("Severity (critical/high/medium/low, blank=all)")
            elif cmd == "q":
                search = prompt("Search rule/package/file (blank clears)")
            elif cmd.isdigit() and 1 <= int(cmd) <= len(items[:25]):
                f = items[int(cmd) - 1]
                detail = self.client.get(f"{org}/security/findings/{f['id']}")
                clear_screen()
                banner(f"Finding {detail['id'][:12]}  {status_badge(detail.get('severity'))}", f"Category: {detail.get('category')}")
                safe_print(json.dumps(detail.get("evidence"), indent=2))
                if prompt("\nStart review on this finding? (y/N)", "n").lower() == "y":
                    self.client.post(f"{org}/projects/{detail['project_id']}/security/findings/{detail['id']}/review", {})
                    safe_print(paint("  Marked in_review.", C.GREEN))
                    pause()
                else:
                    pause()

    def launch_remediation_from_run(self, run_id: str, run: dict[str, Any] | None = None) -> None:
        pp = self.client.project_path()
        ensure_project_sharing(self.client, self.active_role())
        invs = (self.client.get(f"{pp}/ai/investigations", run_id=run_id) or {}).get("items") or []
        completed = next((x for x in invs if x.get("state") == "completed"), None)
        if not completed:
            safe_print(paint("  Running stage-fix investigation first...", C.CYAN))
            inv = self.client.post(
                f"{pp}/ai/investigations",
                {
                    "request_id": str(uuid.uuid4()),
                    "run_id": run_id,
                    "intent": "manual",
                    "question": "Analyze the failed stage from logs/evidence and propose a remediation fix.",
                },
            )
            deadline = time.time() + 90
            while inv.get("state") not in TERMINAL_AI_STATES and time.time() < deadline:
                time.sleep(2)
                inv = self.client.get(f"{pp}/ai/investigations/{inv['id']}")
            if inv.get("state") != "completed":
                safe_print(paint(f"  Investigation ended with {inv.get('state')}: {inv.get('error')}", C.RED))
                pause()
                return
            completed = inv
        prop = self.client.post(f"{pp}/remediation/proposals", {"investigation_id": completed["id"]})
        deadline = time.time() + 60
        while prop.get("state") == "generating" and time.time() < deadline:
            safe_print(paint("  Generating remediation patch...", C.CYAN))
            time.sleep(1.5)
            prop = self.client.get(f"{pp}/remediation/proposals/{prop['id']}")
        self.inspect_proposal(prop.get("project_id") or self.client.state.project_id, prop["id"])

    def inspect_proposal(self, project_id: str, proposal_id: str) -> None:
        while True:
            clear_screen()
            pp = f"{self.client.org_path()}/projects/{project_id}"
            detail = self.client.get(f"{pp}/remediation/proposals/{proposal_id}")
            banner(
                f"Remediation {proposal_id[:12]} ({detail.get('category')})  {status_badge(detail.get('state'))}",
                f"Generation: {detail.get('generation')}  Created: {short_time(detail.get('created_at'))}",
            )
            if detail.get("reason"):
                safe_print(paint(f"  Reason: {detail['reason']}", C.RED))
            patch = detail.get("patch")
            if patch:
                safe_print(f"  Hypothesis: {(patch.get('plan') or {}).get('hypothesis', '-')}")
                safe_print(f"  Model: {(patch.get('model') or {}).get('model', '-')}  Risk: {patch.get('risk')}")
                section("Proposed Diff")
                render_diff(patch.get("diff") or "")
            approval = detail.get("approval")
            if approval:
                section("Approval")
                safe_print(f"  State: {status_badge(approval.get('state'))}  Required reviewers: {approval.get('required_reviewers', 1)}")
            safe_print("\n  [r] Retry generation  [a] Approve & apply patch  [j] Reject  [s] Sync GitHub PR  [b] Back")
            cmd = prompt("Action", "b").lower()
            if cmd == "b":
                return
            if cmd == "r":
                ensure_project_sharing(self.client, self.active_role())
                prop = self.client.post(f"{pp}/remediation/proposals", {"investigation_id": detail["investigation_id"]})
                while prop.get("state") == "generating":
                    safe_print(paint("  Generating...", C.CYAN))
                    time.sleep(1.5)
                    prop = self.client.get(f"{pp}/remediation/proposals/{prop['id']}")
            elif cmd == "a" and approval:
                comment = prompt("Approval comment (optional)")
                res = self.client.post(f"{pp}/remediation/approvals/{approval['id']}/decisions", {"action": "approve", "comment": comment})
                if res.get("state") == "approved":
                    applied = self.client.post(f"{pp}/remediation/approvals/{approval['id']}/apply", {})
                    safe_print(paint(f"  Applied! State: {applied.get('state')}", C.GREEN))
                    pause()
            elif cmd == "j" and approval:
                comment = prompt("Rejection reason")
                self.client.post(f"{pp}/remediation/approvals/{approval['id']}/decisions", {"action": "reject", "comment": comment})
            elif cmd == "s":
                self.client.post(f"{pp}/remediation/proposals/{proposal_id}/sync-pr", {})

    def view_remediation(self) -> None:
        while True:
            clear_screen()
            banner("Remediation & Approvals", self.header_summary())
            org = self.client.org_path()
            items = (self.client.get(f"{org}/remediation/proposals", project_id=self.client.state.project_id or None) or {}).get("items") or []
            table(
                ["#", "ID", "Category", "State", "Gen", "Reason", "Created"],
                [
                    [i, p["id"][:10], p.get("category"), status_badge(p.get("state")), p.get("generation"), p.get("reason") or "-", short_time(p.get("created_at"))]
                    for i, p in enumerate(items[:20], 1)
                ],
            )
            safe_print("\n  Enter # to inspect/approve/retry, or [b] Back")
            cmd = prompt("Proposal #", "b").lower()
            if cmd == "b":
                return
            if cmd.isdigit() and 1 <= int(cmd) <= len(items[:20]):
                picked = items[int(cmd) - 1]
                self.inspect_proposal(picked["project_id"], picked["id"])

    def view_releases_and_deployments(self) -> None:
        while True:
            clear_screen()
            banner("Releases & Deployments", self.header_summary())
            org = self.client.org_path()
            rels = (self.client.get(f"{org}/releases") or {}).get("items") or []
            deps = (self.client.get(f"{org}/deployments", project_id=self.client.state.project_id or None) or {}).get("items") or []
            section("Releases")
            table(
                ["#", "ID", "Version", "State", "Run", "Created"],
                [[i, r["id"][:10], r.get("application_version"), status_badge(r.get("state")), str(r.get("run_id", ""))[:10], short_time(r.get("created_at"))] for i, r in enumerate(rels[:10], 1)],
            )
            section("Deployments")
            table(
                ["#", "ID", "Project", "Target", "Version", "State", "Created"],
                [[i, d["id"][:10], d.get("project_name", "-"), d.get("target_name", "-"), d.get("release_version", "-"), status_badge(d.get("state")), short_time(d.get("created_at"))] for i, d in enumerate(deps[:12], 1)],
            )
            safe_print("\n  [p] Package release from succeeded run  [a] Approve/Reject deployment  [b] Back")
            cmd = prompt("Choice", "b").lower()
            if cmd == "b":
                return
            if cmd == "p" and self.client.state.project_id:
                pp = self.client.project_path()
                runs = [r for r in (self.client.get(f"{pp}/executions") or {}).get("items") or [] if r.get("status") == "succeeded"]
                picked = pick_from_list("Succeeded Run", runs[:10], lambda r: f"{r['id'][:10]} · {short_time(r.get('created_at'))}")
                if picked:
                    ver = prompt("Application version", "1.0.0")
                    rel = self.client.post(f"{pp}/releases", {"run_id": picked["id"], "application_version": ver})
                    safe_print(paint(f"  Release {rel.get('id')} state={rel.get('state')}", C.GREEN))
                    pause()
            elif cmd == "a":
                pending = [d for d in deps if d.get("state") == "awaiting_approval"]
                picked = pick_from_list("Deployment awaiting approval", pending, lambda d: f"{d['id'][:10]} · {d.get('project_name')} -> {d.get('target_name')}")
                if picked:
                    act = prompt("Action (approve/reject)", "approve").lower()
                    comment = prompt("Comment")
                    self.client.post(f"{org}/projects/{picked['project_id']}/deployments/{picked['id']}/review", {"action": act, "comment": comment})
                    safe_print(paint("  Decision recorded.", C.GREEN))
                    pause()

    def view_audit_and_search(self) -> None:
        clear_screen()
        banner("Audit Log & Workspace Search", self.header_summary())
        org = self.client.org_path()
        q = prompt("Search workspace (blank skips search)")
        if q:
            hits = self.client.get(f"{org}/search", q=q)
            section("Search Matches")
            table(["Type", "Name", "ID"], [[h.get("type"), h.get("name"), h.get("id")] for h in hits])
        try:
            logs = self.client.get(f"{org}/audit-logs")
            section("Recent Audit Logs")
            table(
                ["Actor", "Action", "Subject", "Time"],
                [[a.get("actor_name"), a.get("action"), a.get("subject"), short_time(a.get("created_at"))] for a in logs[:25]],
            )
        except CliError as err:
            safe_print(paint(f"  Audit logs unavailable: {err.message}", C.YELLOW))
        pause()

    def run(self) -> int:
        if not self.ensure_authenticated():
            return 0
        while True:
            clear_screen()
            banner("DevSecOps Terminal Control Plane", self.header_summary())
            safe_print("  [1] Overview & Platform Health        [6] AI Agents & Root-Cause Analysis")
            safe_print("  [2] Projects, Repos & Variables       [7] Security Center & Findings")
            safe_print("  [3] Pipeline Builder & Launch         [8] Remediation & Approvals")
            safe_print("  [4] Live Execution Tracker & Graph    [9] Releases & Deployments")
            safe_print("  [5] Stage Logs Explorer & Tail        [a] Audit Logs & Search")
            safe_print("  [w] Switch Workspace / Project        [o] Sign Out        [q] Quit")
            choice = prompt("\nSelect option").lower()
            try:
                if choice == "q":
                    return 0
                if choice == "1":
                    self.view_overview()
                elif choice == "2":
                    self.view_projects_and_repos()
                elif choice == "3":
                    self.view_pipelines_and_launch()
                elif choice == "4":
                    self.view_executions()
                elif choice == "5":
                    self.view_logs(self.last_run_id or None)
                elif choice == "6":
                    self.view_ai_agents()
                elif choice == "7":
                    self.view_security()
                elif choice == "8":
                    self.view_remediation()
                elif choice == "9":
                    self.view_releases_and_deployments()
                elif choice == "a":
                    self.view_audit_and_search()
                elif choice == "w":
                    self.switch_context()
                elif choice == "o":
                    try:
                        self.client.post("/auth/logout", {})
                    except CliError:
                        pass
                    self.client.clear_session()
                    if not self.ensure_authenticated():
                        return 0
            except CliError as err:
                safe_print(paint(f"\n  API Error [{err.status} {err.code}]: {err.message}", C.RED))
                pause()
            except KeyboardInterrupt:
                safe_print()

