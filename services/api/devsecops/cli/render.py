"""ANSI colorized terminal rendering for DevSecOps CLI and TUI."""

from __future__ import annotations

import os
import shutil
import sys
from datetime import datetime
from typing import Any


def enable_windows_vt() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    except Exception:
        pass


def use_color() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty() or bool(os.environ.get("FORCE_COLOR"))


class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    GRAY = "\033[90m"


def paint(text: str, *codes: str) -> str:
    if not use_color() or not codes:
        return text
    return "".join(codes) + text + C.RESET


def term_width() -> int:
    return max(72, min(140, shutil.get_terminal_size((100, 30)).columns))


def clear_screen() -> None:
    if sys.stdout.isatty():
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()


def safe_print(*args: Any, **kwargs: Any) -> None:
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "ascii"
        cleaned = [str(a).encode(enc, errors="replace").decode(enc, errors="replace") for a in args]
        print(*cleaned, **kwargs)


def short_time(ts: str | None) -> str:
    if not ts:
        return "-"
    return ts.replace("T", " ").split(".")[0].replace("+00:00", "Z")


def elapsed_str(start: str | None, end: str | None = None) -> str:
    if not start:
        return "-"
    try:
        s = datetime.fromisoformat(start.replace("Z", "+00:00"))
        e = datetime.fromisoformat(end.replace("Z", "+00:00")) if end else datetime.now(s.tzinfo)
        secs = max(0, int((e - s).total_seconds()))
        if secs >= 60:
            return f"{secs // 60}m {secs % 60}s"
        return f"{secs}s"
    except Exception:
        return "-"


def status_badge(status: str | None) -> str:
    val = (status or "unknown").lower()
    label = val.replace("_", " ").upper()
    if val in {"succeeded", "success", "completed", "verified", "healthy", "ready", "passed", "available", "approved"}:
        return paint(f"[{label}]", C.BOLD, C.GREEN)
    if val in {"running", "in_progress", "preparing", "analyzing", "planning", "retrieving_context", "invoking_tool", "validating", "validating_output", "generating"}:
        return paint(f"[{label}]", C.BOLD, C.CYAN)
    if val in {"failed", "failure", "timed_out", "critical", "error", "rejected", "unresolved"}:
        return paint(f"[{label}]", C.BOLD, C.RED)
    if val in {"blocked", "pending_review", "awaiting_approval", "high", "delayed", "revision_requested", "incomplete"}:
        return paint(f"[{label}]", C.BOLD, C.YELLOW)
    if val in {"medium"}:
        return paint(f"[{label}]", C.YELLOW)
    return paint(f"[{label}]", C.GRAY)


def progress_bar(done: int, total: int, width: int = 26) -> str:
    if total <= 0:
        return paint("[" + "-" * width + "] 0%", C.GRAY)
    ratio = max(0.0, min(1.0, done / total))
    filled = int(round(ratio * width))
    bar = "#" * filled + "-" * (width - filled)
    pct = int(round(ratio * 100))
    color = C.GREEN if pct == 100 else C.CYAN
    return paint(f"[{bar}] {pct:3d}% ({done}/{total})", C.BOLD, color)


def banner(title: str, subtitle: str = "") -> None:
    w = term_width()
    line = "=" * min(w, 96)
    safe_print(paint(line, C.BLUE))
    safe_print(paint(f"  {title}", C.BOLD, C.CYAN))
    if subtitle:
        safe_print(paint(f"  {subtitle}", C.DIM))
    safe_print(paint(line, C.BLUE))


def section(title: str) -> None:
    safe_print()
    safe_print(paint(f"-- {title} " + "-" * max(4, 68 - len(title)), C.BOLD, C.BLUE))


def table(headers: list[str], rows: list[list[Any]]) -> None:
    if not rows:
        safe_print(paint("  (no records)", C.DIM))
        return
    str_rows = [[str(cell) if cell is not None else "-" for cell in r] for r in rows]
    # Strip ANSI for width calculation
    import re

    ansi = re.compile(r"\033\[[0-9;]*m")

    def vis_len(s: str) -> int:
        return len(ansi.sub("", s))

    widths = [len(h) for h in headers]
    for r in str_rows:
        for i, cell in enumerate(r):
            widths[i] = max(widths[i], vis_len(cell))

    def fmt_row(cells: list[str]) -> str:
        out = []
        for i, cell in enumerate(cells):
            pad = widths[i] - vis_len(cell)
            out.append(cell + " " * max(0, pad))
        return "  " + " | ".join(out)

    safe_print(paint(fmt_row(headers), C.BOLD))
    safe_print("  " + "-+-".join("-" * w for w in widths))
    for r in str_rows:
        safe_print(fmt_row(r))


def resolve_stage_status(stage: dict[str, Any], job: dict[str, Any] | None) -> str:
    if stage.get("status") in {"succeeded", "failed", "timed_out", "canceled", "skipped", "blocked"}:
        return stage["status"]
    if not job:
        return stage.get("status", "pending")
    if job.get("status") == "completed":
        c = job.get("conclusion")
        if c == "success":
            return "succeeded"
        if c == "cancelled":
            return "canceled"
        if c == "timed_out":
            return "timed_out"
        if c == "skipped":
            return "skipped"
        return "failed"
    if job.get("status") == "in_progress":
        return "running"
    if job.get("status") == "queued":
        return "queued"
    return stage.get("status", "pending")


def render_execution(
    run: dict[str, Any],
    results: dict[str, Any] | None = None,
    security: dict[str, Any] | None = None,
) -> None:
    source = run.get("source") or {}
    gh = run.get("github") or {}
    stages = run.get("stages") or []
    graph_stages = (run.get("graph") or {}).get("stages") or []
    specs = {s["id"]: s for s in graph_stages}
    jobs = gh.get("jobs") or {}

    findings_by_scanner: dict[str, int] = {}
    for item in (security or {}).get("items") or []:
        counts = item.get("counts") or {}
        findings_by_scanner[item["scanner"]] = sum(int(v) for v in counts.values() if isinstance(v, int))

    banner(
        f"Execution {str(run.get('id', ''))[:12]}  {status_badge(run.get('status'))}",
        f"Repo: {source.get('repository', '-')}  Branch: {source.get('branch', '-')}  "
        f"Commit: {str(source.get('commit_sha', ''))[:10]}  Env: {source.get('environment', '-')}  "
        f"Elapsed: {elapsed_str(run.get('started_at'), run.get('completed_at'))}",
    )
    if gh.get("url"):
        safe_print(f"  GitHub Actions: {paint(gh['url'], C.CYAN)}")
    if run.get("failure"):
        safe_print(f"  Failure: {paint(run['failure'], C.RED)}")

    resolved: list[dict[str, Any]] = []
    for st in stages:
        spec = specs.get(st["key"], {})
        job = jobs.get(st["key"])
        status = resolve_stage_status(st, job)
        steps = (job or {}).get("steps") or []
        done_steps = sum(1 for s in steps if s.get("status") == "completed")
        failed_steps = [s.get("name", "step") for s in steps if s.get("conclusion") in {"failure", "timed_out"}]
        scanner = spec.get("scanner")
        resolved.append({
            "row": st,
            "spec": spec,
            "job": job,
            "status": status,
            "phase": spec.get("phase", 99),
            "name": spec.get("name") or st["key"],
            "adapter": spec.get("adapter", "-"),
            "deps": spec.get("dependencies") or spec.get("depends_on") or [],
            "total_steps": len(steps),
            "done_steps": done_steps,
            "failed_steps": failed_steps,
            "findings": findings_by_scanner.get(scanner, 0) if scanner else 0,
        })
    resolved.sort(key=lambda item: (item["phase"], item["name"]))

    executable = [r for r in resolved if r["adapter"] != "unavailable"]
    terminal_states = {"succeeded", "failed", "timed_out", "canceled", "skipped", "blocked"}
    finished = [r for r in executable if r["status"] in terminal_states]
    passed = sum(1 for r in executable if r["status"] == "succeeded")
    failed = sum(1 for r in executable if r["status"] in {"failed", "timed_out", "blocked"})
    running = sum(1 for r in executable if r["status"] in {"running", "preparing", "queued"})

    safe_print()
    safe_print(f"  Progress: {progress_bar(len(finished), len(executable))}   "
               f"{paint(f'Passed: {passed}', C.GREEN)}  "
               f"{paint(f'Active: {running}', C.CYAN)}  "
               f"{paint(f'Failed: {failed}', C.RED if failed else C.GRAY)}")

    section("Stage Dependency Graph & Progress")
    current_phase = None
    for item in resolved:
        st = item["row"]
        if item["phase"] != current_phase:
            current_phase = item["phase"]
            safe_print(paint(f"  Phase {current_phase}", C.BOLD, C.MAGENTA))
        deps = f" <- [{', '.join(item['deps'])}]" if item["deps"] else ""
        steps_lbl = (
            f"{item['done_steps']}/{item['total_steps']} steps"
            if item["total_steps"]
            else f"{st.get('attempt_count', 0)} attempt(s)"
        )
        dur = elapsed_str(
            st.get("started_at") or (item["job"] or {}).get("started_at"),
            st.get("completed_at") or (item["job"] or {}).get("completed_at"),
        )
        extra = []
        if item["findings"]:
            extra.append(paint(f"{item['findings']} finding(s)", C.YELLOW))
        if item["failed_steps"]:
            extra.append(paint("failed step: " + ", ".join(item["failed_steps"]), C.RED))
        elif st.get("failure"):
            extra.append(paint(str(st["failure"])[:80], C.RED))
        extra_str = ("  | " + " · ".join(extra)) if extra else ""
        safe_print(f"    +-> {item['name']:<26} {status_badge(item['status'])} "
                   f"{steps_lbl:<11} {dur:<7}{paint(deps, C.DIM)}{extra_str}")

    if results:
        tests = results.get("tests") or []
        artifacts = results.get("artifacts") or []
        if tests or artifacts:
            section("Tests & Artifacts")
            for t in tests:
                safe_print(f"  Test [{t.get('framework')}]: {t.get('passed', 0)} passed, "
                           f"{t.get('failed', 0)} failed, {t.get('skipped', 0)} skipped")
            for a in artifacts[:10]:
                safe_print(f"  Artifact: {a.get('filename')} ({a.get('kind')}, {a.get('size')} bytes)")


def render_investigation(inv: dict[str, Any]) -> None:
    banner(
        f"AI Investigation {str(inv.get('id', ''))[:12]}  {status_badge(inv.get('state'))}",
        f"Trigger: {inv.get('trigger', '-')}  "
        f"Model: {(inv.get('model') or {}).get('provider', '-')} / {(inv.get('model') or {}).get('model', '-')}",
    )
    if inv.get("question"):
        safe_print(f"  Question: {inv['question']}")
    usage = inv.get("usage") or {}
    if usage:
        safe_print(f"  Usage: in={usage.get('input_tokens', 0)} out={usage.get('output_tokens', 0)} "
                   f"tools={usage.get('tools', 0)}")
    if inv.get("error"):
        safe_print(f"  Error: {paint(inv['error'], C.RED)}")

    tasks = inv.get("tasks") or []
    if tasks:
        section("Agent Tasks")
        rows = []
        for t in tasks:
            rows.append([t.get("agent"), status_badge(t.get("state")), t.get("error") or "-"])
        table(["Agent", "State", "Error"], rows)

    sections = (inv.get("result") or {}).get("sections") or []
    for sec in sections:
        section(f"{str(sec.get('agent', 'agent')).title()} Agent Analysis")
        safe_print(f"  Status: {status_badge(sec.get('status'))}  Problem: {paint(sec.get('problem', '-'), C.BOLD)}")
        hyps = sec.get("hypotheses") or []
        if hyps:
            safe_print(paint("  Why it happened:", C.CYAN))
            for h in hyps:
                refs = ", ".join(h.get("evidence_ids") or [])
                safe_print(f"    * {h.get('description')} {paint(f'[{refs}]' if refs else '', C.DIM)}")
        recs = sec.get("recommendations") or []
        if recs:
            safe_print(paint("  Recommended actions:", C.GREEN))
            for r in recs:
                files = ", ".join(r.get("affected_files") or [])
                safe_print(f"    -> {paint(r.get('action', ''), C.BOLD)}"
                           + (f" ({paint(files, C.CYAN)})" if files else ""))
                if r.get("expected_outcome"):
                    safe_print(f"       Expected: {r['expected_outcome']}")
        missing = sec.get("missing_information") or []
        if missing:
            safe_print(paint("  Missing evidence: ", C.YELLOW) + " · ".join(missing))


def render_diff(diff_text: str) -> None:
    if not diff_text:
        safe_print(paint("  (empty diff)", C.DIM))
        return
    for line in diff_text.splitlines():
        if line.startswith(("+++", "---", "diff ")):
            safe_print(paint("  " + line, C.BOLD, C.YELLOW))
        elif line.startswith("@@"):
            safe_print(paint("  " + line, C.CYAN))
        elif line.startswith("+"):
            safe_print(paint("  " + line, C.GREEN))
        elif line.startswith("-"):
            safe_print(paint("  " + line, C.RED))
        else:
            safe_print("  " + line)

