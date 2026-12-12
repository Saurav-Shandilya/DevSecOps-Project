"""Authenticated delivery commands."""

import argparse
import getpass
import json
import os
import sys
from pathlib import Path
from uuid import UUID, uuid4

from .client import Client, ClientError

DONE = {"succeeded", "failed", "blocked", "timed_out", "canceled", "healthy", "rolled_back", "cancelled"}


def display(value, json_mode):
    if json_mode:
        print(json.dumps(value, ensure_ascii=True), flush=True)
    elif value is not None:
        if isinstance(value, dict) and isinstance(value.get("items"), list):
            value = value["items"]
        if isinstance(value, list):
            for row in value:
                display(row, False)
            if not value:
                print("No records.")
        elif isinstance(value, dict):
            if "text" in value and "level" in value:
                print(f"{value.get('created_at', '')}  {value['level'].upper():5}  {value['text']}", flush=True)
            else:
                for key, entry in value.items():
                    if entry is not None:
                        summary = json.dumps(entry, ensure_ascii=True) if isinstance(entry, (dict, list)) else str(entry)
                        print(f"{key.replace('_', ' '):24} {summary}")
                print()
        else:
            print(value)


def logs(client, path, follow, json_mode):
    if not follow:
        page = client.request(path + "/logs") if "/executions/" in path else client.request(path + "/events")
        display(page, json_mode)
        return
    after = 0
    while True:
        with client.open(path + "/stream", accept="text/event-stream", after=after) as stream:
            kind, event_id = "", None
            for payload in stream:
                line = payload.decode("utf-8").rstrip("\r\n")
                if line.startswith("id: "):
                    event_id = int(line[4:])
                elif line.startswith("event: "):
                    kind = line[7:]
                elif line.startswith("data: "):
                    entry = json.loads(line[6:])
                    if kind == "access-ended":
                        raise ClientError("The platform ended access to this stream.", 4)
                    if kind == "finished":
                        return
                    if event_id is not None:
                        after = event_id
                    if entry.get("kind") == "stage.log":
                        display({"created_at": entry["created_at"], **entry["data"]}, json_mode)
                    elif "/deployments/" in path:
                        display(entry, json_mode)
                    if entry.get("kind") == "run.status" and entry["data"]["status"] in DONE:
                        return
                elif not line:
                    kind, event_id = "", None


def pick(client, value, key):
    if value:
        try:
            return str(UUID(value))
        except ValueError as exc:
            raise ClientError(f"Supply a valid {key} identifier.", 2) from exc
    if key == "workspace":
        candidates = client.request("/me")["workspaces"]
        if len(candidates) == 1:
            return candidates[0]["id"]
    raise ClientError(f"Select a {key} with --{key} or DEVSECOPS_{key.upper()}.", 2)


def add_command(commands, name, help_text, *, route=None, handler=None, method="GET", arguments=()):
    parser = commands.add_parser(name, help=help_text)
    parser.set_defaults(route=route, handler=handler, method=method)
    for argument, options in arguments:
        parser.add_argument(argument, **options)
    return parser


def config_body(args):
    return json.loads(args.payload.read_text()) if getattr(args, "payload", None) else {}


def run(args, client):
    if args.handler == "login":
        return client.login(args.email, getpass.getpass("Password: "))
    if args.handler == "logout":
        client.logout()
        return {"status": "signed_out"}
    if args.handler == "whoami":
        profile = client.request("/me")
        profile.pop("csrf_token", None)
        return profile

    org = "/organizations/" + pick(client, args.workspace, "workspace")
    project = org + "/projects/" + pick(client, args.project, "project") if "{project}" in args.route else ""
    path = args.route.format(org=org, project=project, id=getattr(args, "id", ""))
    if args.handler == "logs":
        logs(client, path, args.follow, args.json)
        return None

    body = None
    if args.method == "POST":
        body = config_body(args)
        if args.handler in {"run", "cancel", "investigate", "deploy", "rollback"}:
            body.setdefault("request_id", str(uuid4()))
        if args.handler == "create":
            body = {"name": args.name, "description": args.description}
        if args.handler == "investigate":
            body.update(intent="readiness" if args.readiness else "assistant" if args.question else "manual",
                        question=args.question or "", run_id=str(args.run) if args.run else None)
        if args.handler == "deploy":
            body.update(release_id=str(args.release), target_id=str(args.target),
                        configuration_id=str(args.configuration))
        if args.handler == "rollback":
            body.update(restore_deployment_id=str(args.restore), database_compatibility_reviewed=args.database_reviewed)
    return client.request(path, body, method=args.method)


def parser():
    root = argparse.ArgumentParser(prog="devsecops", description=__doc__)
    root.add_argument("--endpoint", default=os.getenv("DEVSECOPS_ENDPOINT", "https://localhost:8443"))
    root.add_argument("--ca", default=os.getenv("DEVSECOPS_CA_FILE"), help="Additional trusted server certificate")
    root.add_argument("--workspace", default=os.getenv("DEVSECOPS_WORKSPACE"), help="Workspace UUID")
    root.add_argument("--project", default=os.getenv("DEVSECOPS_PROJECT"), help="Project UUID")
    root.add_argument("--json", action="store_true", help="Emit JSON output")
    top = root.add_subparsers(dest="group", required=True)
    add_command(top, "login", "Sign in over HTTPS", handler="login", arguments=(("email", {}),))
    add_command(top, "logout", "Revoke the current session", handler="logout")
    add_command(top, "whoami", "Show the current user and workspaces", handler="whoami")
    add_command(top, "deploy", "Request an authorized deployment", route="{project}/deployments",
                handler="deploy", method="POST", arguments=(("--release", {"type": UUID, "required": True}),
                    ("--target", {"type": UUID, "required": True}), ("--configuration", {"type": UUID, "required": True})))
    identity = (("id", {"type": UUID}),)
    add_command(top, "rollback", "Request a reviewed rollback", route="{project}/deployments/{id}/rollback",
                handler="rollback", method="POST", arguments=(*identity, ("--restore", {"type": UUID, "required": True}),
                    ("--database-reviewed", {"action": "store_true", "required": True})))
    groups = {name: top.add_parser(name, help=help_text).add_subparsers(required=True) for name, help_text in (
        ("projects", "Workspace projects"), ("pipeline", "Generate and operate pipeline executions"),
        ("security", "Recorded findings and scanner reports"), ("ai", "Evidence-backed investigations"),
        ("remediation", "Remediation proposals"), ("approvals", "Review records"), ("releases", "Immutable releases"),
        ("deployment", "Delivery operation status and events"),
    )}
    follow = (*identity, ("--follow", {"action": "store_true"}))
    payload = (("--payload", {"type": Path, "required": True, "help": "JSON request file"}),)
    add_command(groups["projects"], "list", "List accessible projects", route="{org}/projects")
    add_command(groups["projects"], "create", "Create a project", route="{org}/projects", handler="create",
                method="POST", arguments=(("name", {}), ("--description", {"default": ""})))
    for group, route in {
        "projects": "{project}", "remediation": "{project}/remediation/proposals/{id}",
        "approvals": "{project}/remediation/approvals/{id}", "releases": "{project}/releases/{id}",
    }.items():
        add_command(groups[group], "inspect", "Show the selected record", route=route,
                    arguments=identity if "{id}" in route else ())
    for group, route in {
        "remediation": "{org}/remediation/proposals", "approvals": "{org}/remediation/approvals",
        "releases": "{org}/releases", "deployment": "{org}/deployments",
    }.items():
        add_command(groups[group], "list", "List accessible records", route=route)
    add_command(groups["releases"], "package", "Package a recorded pipeline execution", route="{project}/releases",
                method="POST", arguments=payload)
    add_command(groups["pipeline"], "generate", "Generate a draft pipeline graph", route="{project}/pipeline/preview",
                method="POST")
    add_command(groups["pipeline"], "run", "Start a pinned pipeline version", route="{project}/executions",
                handler="run", method="POST", arguments=payload)
    add_command(groups["pipeline"], "cancel", "Cancel a pipeline execution", route="{project}/executions/{id}/cancel",
                handler="cancel", method="POST", arguments=identity)
    for group, route in [("pipeline", "{project}/executions/{id}"), ("deployment", "{project}/deployments/{id}")]:
        add_command(groups[group], "status", "Show current status", route=route, arguments=identity)
        add_command(groups[group], "logs", "Read or follow recorded events", route=route, handler="logs", arguments=follow)
    add_command(groups["deployment"], "cancel", "Cancel an unstarted deployment", route="{project}/deployments/{id}/cancel",
                method="POST", arguments=identity)
    add_command(groups["security"], "findings", "List recorded findings", route="{org}/security/findings")
    add_command(groups["security"], "report", "Read an authorized scanner report",
                route="{org}/security/reports/{id}", arguments=identity)
    add_command(groups["ai"], "investigate", "Request a project investigation", route="{project}/ai/investigations",
                handler="investigate", method="POST", arguments=(("--run", {"type": UUID}), ("--question", {}),
                                                                ("--readiness", {"action": "store_true"})))
    add_command(groups["ai"], "status", "Read a scoped investigation", route="{project}/ai/investigations/{id}",
                arguments=identity)
    return root


def main():
    args = parser().parse_args()
    try:
        result = run(args, Client(args.endpoint, args.ca))
        if result is not None:
            display(result, args.json)
        return 0
    except ClientError as error:
        print(str(error), file=sys.stderr)
        return error.code
    except (OSError, ValueError) as error:
        print(f"Unable to complete the command ({type(error).__name__}).", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
