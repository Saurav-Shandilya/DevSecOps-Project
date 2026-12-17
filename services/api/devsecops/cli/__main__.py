"""Command-line and interactive TUI entrypoint (`python -m devsecops.cli`)."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
import time
import uuid
from typing import Any

from .client import CliError, PlatformClient
from .render import (
    C,
    clear_screen,
    elapsed_str,
    enable_windows_vt,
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
from .tui import TERMINAL_AI_STATES, TERMINAL_RUN_STATES, TerminalControlPlane, ensure_project_sharing


def emit_json(data: Any) -> None:
    safe_print(json.dumps(data, indent=2))


def resolve_id(items: list[dict[str, Any]], prefix_or_id: str, key: str = "id") -> str:
    exact = [x for x in items if str(x.get(key)) == prefix_or_id]
    if exact:
        return str(exact[0][key])
    pref = [x for x in items if str(x.get(key, "")).startswith(prefix_or_id)]
    if len(pref) == 1:
        return str(pref[0][key])
    if len(pref) > 1:
        raise CliError(400, "ambiguous_id", f"Multiple items match prefix '{prefix_or_id}'.")
    return prefix_or_id


def role_for_workspace(client: PlatformClient) -> str:
    user = client.ensure_user()
    for ws in user.get("workspaces") or []:
        if ws["id"] == client.state.workspace_id:
            return str(ws.get("role") or "viewer")
    return "viewer"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="devsecops-cli",
        description="DevSecOps Control Plane terminal interface (interactive TUI + full CLI).",
    )
    parser.add_argument("--url", help="Platform URL (default: https://localhost:8443)")
    parser.add_argument("--origin", help="Origin header (default: matches --url)")
    parser.add_argument("--workspace", help="Override active workspace UUID or prefix")
    parser.add_argument("--project", help="Override active project UUID or prefix")
    parser.add_argument("--insecure", action="store_true", default=None, help="Skip TLS certificate verification")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")

    sub = parser.add_subparsers(dest="command")
    sub.add_parser("tui", help="Launch the interactive terminal control plane (default)")
    sub.add_parser("health", help="Check API liveness and readiness")

    auth = sub.add_parser("auth", help="Sign in, inspect session, or sign out")
    auth_sub = auth.add_subparsers(dest="action", required=True)
    login = auth_sub.add_parser("login", help="Sign in with email & password")
    login.add_argument("--email", required=True)
    login.add_argument("--password", help="Prompted securely if omitted")
    auth_sub.add_parser("whoami", help="Show active user and context")
    auth_sub.add_parser("logout", help="Sign out and clear local session")

    ws = sub.add_parser("ws", help="Workspaces and overview metrics")
    ws_sub = ws.add_subparsers(dest="action", required=True)
    ws_sub.add_parser("list", help="List workspaces")
    ws_use = ws_sub.add_parser("use", help="Select active workspace")
    ws_use.add_argument("id")
    ws_sub.add_parser("overview", help="Show workspace overview & metrics")

    proj = sub.add_parser("projects", help="Projects & repository detection")
    proj_sub = proj.add_subparsers(dest="action", required=True)
    proj_sub.add_parser("list", help="List workspace projects")
    proj_use = proj_sub.add_parser("use", help="Select active project")
    proj_use.add_argument("id")
    proj_new = proj_sub.add_parser("create", help="Create a project")
    proj_new.add_argument("name")
    proj_new.add_argument("--description", default="")
    proj_sub.add_parser("detect", help="Run repository detection on active project")

    runs = sub.add_parser("runs", help="Pipeline executions, live tracking & graph")
    runs_sub = runs.add_subparsers(dest="action", required=True)
    runs_sub.add_parser("list", help="List executions")
    runs_show = runs_sub.add_parser("show", help="Show execution stage graph & progress")
    runs_show.add_argument("run_id")
    runs_watch = runs_sub.add_parser("watch", help="Live-watch execution progress & stage graph")
    runs_watch.add_argument("run_id")
    runs_watch.add_argument("--interval", type=int, default=4)
    runs_act = runs_sub.add_parser("act", help="Trigger retry / rerun / cancel / approve on an execution")
    runs_act.add_argument("run_id")
    runs_act.add_argument("kind", choices=["retry", "rerun", "cancel", "approve"])
    runs_cmp = runs_sub.add_parser("compare", help="Compare two executions")
    runs_cmp.add_argument("base_id")
    runs_cmp.add_argument("target_id")

    logs = sub.add_parser("logs", help="View or tail execution stage logs")
    logs.add_argument("run_id")
    logs.add_argument("--stage", help="Stage ID or key")
    logs.add_argument("--level", choices=["info", "error"], help="Filter log level")
    logs.add_argument("--search", default="", help="Substring search")
    logs.add_argument("--follow", action="store_true", help="Follow new log lines")

    ai = sub.add_parser("ai", help="AI investigations, root-cause reports & usage")
    ai_sub = ai.add_subparsers(dest="action", required=True)
    ai_sub.add_parser("list", help="List investigations in active project")
    ai_an = ai_sub.add_parser("analyze", help="Launch AI root-cause analysis on a run and wait for results")
    ai_an.add_argument("--run", required=True, help="Run ID or prefix")
    ai_an.add_argument("--question", default="Analyze failed stages from logs/evidence and explain exact steps to fix.")
    ai_an.add_argument("--no-wait", action="store_true")
    ai_show = ai_sub.add_parser("show", help="Show investigation report")
    ai_show.add_argument("investigation_id")
    ai_sub.add_parser("usage", help="Show 30-day workspace AI usage")

    findings = sub.add_parser("findings", help="Security Center findings")
    f_sub = findings.add_subparsers(dest="action", required=True)
    f_list = f_sub.add_parser("list", help="List findings")
    f_list.add_argument("--severity", choices=["critical", "high", "medium", "low"])
    f_list.add_argument("--q", default="")
    f_show = f_sub.add_parser("show", help="Show finding details")
    f_show.add_argument("finding_id")

    rem = sub.add_parser("remediation", help="Remediation proposals, diffs & approvals")
    rem_sub = rem.add_subparsers(dest="action", required=True)
    rem_sub.add_parser("list", help="List remediation proposals")
    rem_run = rem_sub.add_parser("launch", help="Launch or retry remediation for a failed run")
    rem_run.add_argument("--run", required=True, help="Run ID or prefix")
    rem_diff = rem_sub.add_parser("show", help="Show proposal status, hypothesis, and diff")
    rem_diff.add_argument("proposal_id")
    rem_app = rem_sub.add_parser("approve", help="Approve and apply a remediation patch")
    rem_app.add_argument("proposal_id")
    rem_app.add_argument("--comment", default="Approved via CLI")

    rel = sub.add_parser("releases", help="Releases")
    rel_sub = rel.add_subparsers(dest="action", required=True)
    rel_sub.add_parser("list", help="List releases")
    rel_pkg = rel_sub.add_parser("package", help="Package a release from a succeeded run")
    rel_pkg.add_argument("--run", required=True)
    rel_pkg.add_argument("--version", required=True)

    dep = sub.add_parser("deployments", help="Deployments & rollbacks")
    dep_sub = dep.add_subparsers(dest="action", required=True)
    dep_sub.add_parser("list", help="List deployments")
    dep_sub.add_parser("metrics", help="Show deployment metrics")

    audit = sub.add_parser("audit", help="Show workspace audit log")
    audit.add_argument("--q", default="", help="Optional workspace search query")
    return parser


def run_cli(args: argparse.Namespace) -> int:
    client = PlatformClient(base_url=args.url, origin=args.origin, insecure=args.insecure)

    if args.command in {None, "tui"}:
        return TerminalControlPlane(client).run()

    if args.command == "health":
        live = client.get("/health/live")
        ready = client.get("/health/ready")
        if args.json:
            emit_json({"live": live, "ready": ready})
        else:
            safe_print(f"Live: {status_badge(live.get('status'))}  Ready: {status_badge(ready.get('status'))}")
        return 0

    if args.command == "auth":
        if args.action == "login":
            pw = args.password or getpass.getpass("Password: ")
            user = client.login(args.email, pw)
            user = client.ensure_user()
            if args.json:
                emit_json({"email": user.get("email"), "workspaces": user.get("workspaces")})
            else:
                safe_print(paint(f"Signed in as {user.get('email')}", C.GREEN))
            return 0
        if args.action == "whoami":
            user = client.ensure_user()
            if args.json:
                emit_json({"user": user.get("email"), "workspace_id": client.state.workspace_id, "project_id": client.state.project_id})
            else:
                safe_print(f"User: {user.get('email')}  Workspace: {client.state.workspace_id or '-'}  Project: {client.state.project_id or '-'}")
            return 0
        if args.action == "logout":
            try:
                client.post("/auth/logout", {})
            except CliError:
                pass
            client.clear_session()
            safe_print("Signed out.")
            return 0

    client.ensure_user()
    if args.workspace:
        all_ws = client.get("/organizations")
        client.state.workspace_id = resolve_id(all_ws, args.workspace)
        client.state.project_id = ""
        client.save_state()
    if args.project:
        all_p = client.get(f"{client.org_path()}/projects")
        client.state.project_id = resolve_id(all_p, args.project)
        client.save_state()

    if args.command == "ws":
        if args.action == "list":
            rows = client.get("/organizations")
            if args.json:
                emit_json(rows)
            else:
                table(["ID", "Name", "Role"], [[w["id"], w["name"], w["role"]] for w in rows])
        elif args.action == "use":
            rows = client.get("/organizations")
            client.state.workspace_id = resolve_id(rows, args.id)
            client.state.project_id = ""
            client.save_state()
            safe_print(paint(f"Active workspace: {client.state.workspace_id}", C.GREEN))
        elif args.action == "overview":
            org = client.org_path()
            data = {
                "overview": client.get(f"{org}/overview"),
                "executions": client.get(f"{org}/execution-metrics"),
                "security": client.get(f"{org}/security/overview"),
                "remediation": client.get(f"{org}/remediation/overview"),
                "deployments": client.get(f"{org}/deployment-metrics"),
            }
            if args.json:
                emit_json(data)
            else:
                section("Workspace Overview")
                safe_print(f"Projects: {data['overview'].get('project_count')}  Members: {data['overview'].get('member_count')}")
                safe_print(f"Executions: total={data['executions'].get('total')} passed={data['executions'].get('successful')} failed={data['executions'].get('failed')}")
                safe_print(f"Security findings: {data['security'].get('total')} ({data['security'].get('severity')})")
                safe_print(f"Remediation states: {data['remediation'].get('states')}")
        return 0

    if args.command == "projects":
        org = client.org_path()
        if args.action == "list":
            rows = client.get(f"{org}/projects")
            if args.json:
                emit_json(rows)
            else:
                table(["ID", "Name", "Repo Linked"], [[p["id"], p["name"], p.get("has_repository")] for p in rows])
        elif args.action == "use":
            rows = client.get(f"{org}/projects")
            client.state.project_id = resolve_id(rows, args.id)
            client.save_state()
            safe_print(paint(f"Active project: {client.state.project_id}", C.GREEN))
        elif args.action == "create":
            created = client.post(f"{org}/projects", {"name": args.name, "description": args.description})
            client.state.project_id = created["id"]
            client.save_state()
            emit_json(created) if args.json else safe_print(paint(f"Created {created['name']} ({created['id']})", C.GREEN))
        elif args.action == "detect":
            det = client.post(f"{client.project_path()}/onboarding/detect", {})
            emit_json(det)
        return 0

    if args.command == "runs":
        if args.action == "list":
            base = client.project_path() if client.state.project_id else client.org_path()
            items = (client.get(f"{base}/executions") or {}).get("items") or []
            if args.json:
                emit_json(items)
            else:
                table(
                    ["Run ID", "Project", "Env", "Status", "Duration", "Created"],
                    [[r["id"][:12], r.get("project_name") or (r.get("source") or {}).get("repository"), (r.get("source") or {}).get("environment"), status_badge(r.get("status")), elapsed_str(r.get("started_at"), r.get("completed_at")), short_time(r.get("created_at"))] for r in items],
                )
            return 0
        pp = client.project_path()
        all_runs = (client.get(f"{pp}/executions") or {}).get("items") or []
        if args.action == "compare":
            b_id = resolve_id(all_runs, args.base_id)
            t_id = resolve_id(all_runs, args.target_id)
            cmp_data = client.get(f"{pp}/executions/compare", base_id=b_id, target_id=t_id)
            if args.json:
                emit_json(cmp_data)
            else:
                table(["Stage", "Base", "Target", "Delta"], [[s["key"], s.get("base_status"), s.get("target_status"), s.get("delta_seconds")] for s in cmp_data.get("stages") or []])
            return 0
        rid = resolve_id(all_runs, args.run_id)
        if args.action == "act":
            res = client.post(f"{pp}/executions/{rid}/{args.kind}", {"request_id": str(uuid.uuid4())})
            emit_json(res) if args.json else safe_print(paint(f"Action {args.kind} -> {res.get('id')} ({res.get('status')})", C.GREEN))
            return 0
        while True:
            run = client.get(f"{pp}/executions/{rid}")
            results = client.get(f"{pp}/executions/{rid}/results")
            security = client.get(f"{pp}/executions/{rid}/security")
            if args.json:
                emit_json({"run": run, "results": results, "security": security})
                return 0
            if args.action == "watch":
                clear_screen()
            render_execution(run, results=results, security=security)
            if args.action != "watch" or run.get("status") in TERMINAL_RUN_STATES:
                break
            time.sleep(max(1, args.interval))
        return 0

    if args.command == "logs":
        pp = client.project_path()
        all_runs = (client.get(f"{pp}/executions") or {}).get("items") or []
        rid = resolve_id(all_runs, args.run_id)
        stage_id = args.stage
        if stage_id:
            run = client.get(f"{pp}/executions/{rid}")
            matched = next((s for s in run.get("stages") or [] if s["id"].startswith(stage_id) or s["key"] == stage_id), None)
            if matched:
                stage_id = matched["id"]
        after = 0
        while True:
            res = client.get(f"{pp}/executions/{rid}/logs", after=after, stage=stage_id, level=args.level)
            items = res.get("items") or []
            if args.json and not args.follow:
                emit_json(items)
                return 0
            for line in items:
                after = max(after, int(line["sequence"]))
                txt = line.get("text", "")
                if args.search and args.search.lower() not in txt.lower():
                    continue
                safe_print(f"{paint(short_time(line.get('created_at')), C.DIM)} {paint(txt, C.RED) if line.get('level') == 'error' else txt}")
            if not args.follow:
                break
            time.sleep(2)
        return 0

    if args.command == "ai":
        if args.action == "usage":
            items = (client.get(f"{client.org_path()}/ai/usage") or {}).get("items") or []
            emit_json(items) if args.json else table(["Provider", "Model", "Agent", "Outcome", "Reqs", "In", "Out"], [[u.get("provider"), u.get("model"), u.get("agent"), u.get("outcome"), u.get("requests"), u.get("input_tokens"), u.get("output_tokens")] for u in items])
            return 0
        pp = client.project_path()
        if args.action == "list":
            items = (client.get(f"{pp}/ai/investigations") or {}).get("items") or []
            emit_json(items) if args.json else table(["ID", "State", "Trigger", "Question", "Error"], [[x["id"][:12], status_badge(x["state"]), x.get("trigger"), (x.get("question") or "")[:40], x.get("error") or "-"] for x in items])
            return 0
        if args.action == "show":
            all_inv = (client.get(f"{pp}/ai/investigations") or {}).get("items") or []
            iid = resolve_id(all_inv, args.investigation_id)
            inv = client.get(f"{pp}/ai/investigations/{iid}")
            emit_json(inv) if args.json else render_investigation(inv)
            return 0
        if args.action == "analyze":
            ensure_project_sharing(client, role_for_workspace(client))
            all_runs = (client.get(f"{pp}/executions") or {}).get("items") or []
            rid = resolve_id(all_runs, args.run)
            inv = client.post(f"{pp}/ai/investigations", {"request_id": str(uuid.uuid4()), "run_id": rid, "intent": "manual", "question": args.question})
            if not args.no_wait:
                while inv.get("state") not in TERMINAL_AI_STATES:
                    time.sleep(2)
                    inv = client.get(f"{pp}/ai/investigations/{inv['id']}")
            emit_json(inv) if args.json else render_investigation(inv)
            return 0

    if args.command == "findings":
        org = client.org_path()
        if args.action == "list":
            items = (client.get(f"{org}/security/findings", project_id=client.state.project_id or None, severity=args.severity, q=args.q or None, sort="severity") or {}).get("items") or []
            emit_json(items) if args.json else table(["ID", "Severity", "Category", "Rule/Pkg", "Disposition"], [[f["id"][:12], status_badge(f.get("severity")), f.get("category"), (f.get("evidence") or {}).get("rule") or (f.get("evidence") or {}).get("package") or "-", f.get("disposition") or f.get("triage_state")] for f in items])
        elif args.action == "show":
            items = (client.get(f"{org}/security/findings", project_id=client.state.project_id or None) or {}).get("items") or []
            fid = resolve_id(items, args.finding_id)
            detail = client.get(f"{org}/security/findings/{fid}")
            emit_json(detail)
        return 0

    if args.command == "remediation":
        org = client.org_path()
        if args.action == "list":
            items = (client.get(f"{org}/remediation/proposals", project_id=client.state.project_id or None) or {}).get("items") or []
            emit_json(items) if args.json else table(["ID", "Category", "State", "Gen", "Reason"], [[p["id"][:12], p.get("category"), status_badge(p.get("state")), p.get("generation"), p.get("reason") or "-"] for p in items])
            return 0
        pp = client.project_path()
        if args.action == "launch":
            ensure_project_sharing(client, role_for_workspace(client))
            all_runs = (client.get(f"{pp}/executions") or {}).get("items") or []
            rid = resolve_id(all_runs, args.run)
            invs = (client.get(f"{pp}/ai/investigations", run_id=rid) or {}).get("items") or []
            comp = next((x for x in invs if x.get("state") == "completed"), None)
            if not comp:
                inv = client.post(f"{pp}/ai/investigations", {"request_id": str(uuid.uuid4()), "run_id": rid, "intent": "manual", "question": "Analyze failed stage and propose fix."})
                while inv.get("state") not in TERMINAL_AI_STATES:
                    time.sleep(2)
                    inv = client.get(f"{pp}/ai/investigations/{inv['id']}")
                comp = inv
            prop = client.post(f"{pp}/remediation/proposals", {"investigation_id": comp["id"]})
            while prop.get("state") == "generating":
                time.sleep(1.5)
                prop = client.get(f"{pp}/remediation/proposals/{prop['id']}")
            detail = client.get(f"{pp}/remediation/proposals/{prop['id']}")
            if args.json:
                emit_json(detail)
            else:
                safe_print(f"Proposal {detail['id']} -> {status_badge(detail['state'])} ({detail.get('reason') or 'ok'})")
                if detail.get("patch"):
                    render_diff(detail["patch"].get("diff") or "")
            return 0
        all_props = (client.get(f"{org}/remediation/proposals", project_id=client.state.project_id) or {}).get("items") or []
        pid = resolve_id(all_props, args.proposal_id)
        detail = client.get(f"{pp}/remediation/proposals/{pid}")
        if args.action == "show":
            if args.json:
                emit_json(detail)
            else:
                safe_print(f"Proposal {detail['id']} {status_badge(detail['state'])} reason={detail.get('reason') or '-'}")
                if detail.get("patch"):
                    safe_print(f"Hypothesis: {(detail['patch'].get('plan') or {}).get('hypothesis')}")
                    render_diff(detail["patch"].get("diff") or "")
        elif args.action == "approve":
            approval = detail.get("approval")
            if not approval:
                raise CliError(409, "approval_missing", "Proposal has no pending approval.")
            res = client.post(f"{pp}/remediation/approvals/{approval['id']}/decisions", {"action": "approve", "comment": args.comment})
            if res.get("state") == "approved":
                res = client.post(f"{pp}/remediation/approvals/{approval['id']}/apply", {})
            emit_json(res)
        return 0

    if args.command == "releases":
        if args.action == "list":
            items = (client.get(f"{client.org_path()}/releases") or {}).get("items") or []
            emit_json(items) if args.json else table(["ID", "Version", "State", "Run"], [[r["id"][:12], r.get("application_version"), status_badge(r.get("state")), str(r.get("run_id", ""))[:12]] for r in items])
        elif args.action == "package":
            pp = client.project_path()
            all_runs = (client.get(f"{pp}/executions") or {}).get("items") or []
            rid = resolve_id(all_runs, args.run)
            rel = client.post(f"{pp}/releases", {"run_id": rid, "application_version": args.version})
            emit_json(rel)
        return 0

    if args.command == "deployments":
        org = client.org_path()
        if args.action == "list":
            items = (client.get(f"{org}/deployments", project_id=client.state.project_id or None) or {}).get("items") or []
            emit_json(items) if args.json else table(["ID", "Project", "Target", "Version", "State"], [[d["id"][:12], d.get("project_name"), d.get("target_name"), d.get("release_version"), status_badge(d.get("state"))] for d in items])
        elif args.action == "metrics":
            emit_json(client.get(f"{org}/deployment-metrics"))
        return 0

    if args.command == "audit":
        org = client.org_path()
        if args.q:
            emit_json(client.get(f"{org}/search", q=args.q))
        else:
            logs_list = client.get(f"{org}/audit-logs")
            emit_json(logs_list) if args.json else table(["Actor", "Action", "Subject", "Time"], [[a.get("actor_name"), a.get("action"), a.get("subject"), short_time(a.get("created_at"))] for a in logs_list[:30]])
        return 0

    return 0


def main(argv: list[str] | None = None) -> int:
    enable_windows_vt()
    args = build_parser().parse_args(argv)
    try:
        return run_cli(args)
    except CliError as err:
        safe_print(paint(f"Error [{err.status} {err.code}]: {err.message}", C.RED), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        safe_print("\nInterrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

