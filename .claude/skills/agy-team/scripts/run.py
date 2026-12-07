"""Run one coding task through the agy CLI, check it, and print a short report.

Usage:
    .venv\\Scripts\\python.exe .claude/skills/agy-team/scripts/run.py <brief.md> [--mode accept-edits|plan]
        [--model gemini-4-hydrogen-medium] [--timeout 900s] [--fix-rounds 2]

Flow:
1. CODER_RULES.md is prepended to the brief and sent to agy (it edits files;
   it cannot run shell commands in headless mode).
2. The runner executes the commands listed under the brief's "## Checks"
   heading (each a `.venv\\Scripts\\...` command in backticks).
3. If a check fails, the failure output goes back to the same agy
   conversation for another attempt, up to --fix-rounds times.

Only the STATUS block, the check results, changed files and rule violations
are printed. Full transcripts go to .claude/skills/agy-team/runs/<timestamp>.log.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from review import review, verdict_word  # noqa: E402
from status import Tracker  # noqa: E402

SKILL = HERE.parent
ROOT = HERE.parents[3]
RUNS = SKILL / "runs"
PROTECTED = (
    "progression.md",
    "questions_open_topics.md",
    "docs/adr/",
    "pyproject.toml",
    "poetry.lock",
    "CLAUDE.md",
    "AGENTS.md",
    ".claude/",
)
ALLOWED_CHECK_PREFIX = (".venv\\Scripts\\", ".venv/Scripts/")
FAIL_TAIL_LINES = 40
CHECK_TIMEOUT_S = 900


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8"
    )
    return result.stdout.strip()


def changed_paths() -> dict[str, str]:
    """Map each modified or untracked path to a hash of its current content."""
    lines = git("status", "--porcelain", "--untracked-files=all").splitlines()
    paths = {line[3:].strip().strip('"') for line in lines if line}
    snapshot = {}
    for path in paths:
        file = ROOT / path
        data = file.read_bytes() if file.is_file() else b""
        snapshot[path] = hashlib.sha1(data).hexdigest()
    return snapshot


def parse_checks(brief: str) -> list[str]:
    match = re.search(r"^## Checks\s*$(.*?)(?=^## |\Z)", brief, re.M | re.S)
    if not match:
        return []
    return re.findall(r"^\s*-\s*`([^`]+)`", match.group(1), re.M)


def run_agy(prompt: str, args: argparse.Namespace, conversation: str | None) -> dict:
    command = [
        "agy",
        "-p",
        prompt,
        "--model",
        args.model,
        "--mode",
        args.mode,
        "--print-timeout",
        args.timeout,
        "--disable-slash-commands",
        "--output-format",
        "json",
    ]
    if conversation:
        command += ["--conversation", conversation]
    result = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        data = {"response": result.stdout}
    data["exit"] = result.returncode
    data["stderr"] = result.stderr.strip()
    return data


def run_checks(checks: list[str]) -> list[tuple[str, bool, str]]:
    results = []
    for check in checks:
        if not check.startswith(ALLOWED_CHECK_PREFIX):
            results.append((check, False, "refused: checks must start with .venv\\Scripts\\"))
            continue
        proc = subprocess.Popen(
            check,
            cwd=ROOT,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        try:
            stdout, _ = proc.communicate(timeout=CHECK_TIMEOUT_S)
            output, ok = stdout or "", proc.returncode == 0
        except subprocess.TimeoutExpired:
            # The shell's child (pytest) keeps the pipe open; kill the whole tree.
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False
            )
            try:
                proc.communicate(timeout=30)
            except subprocess.TimeoutExpired:
                pass
            output, ok = f"timed out after {CHECK_TIMEOUT_S}s (a test may be waiting on a dialog)", False
        results.append((check, ok, output.strip()))
    return results


def summary_line(output: str) -> str:
    lines = [line for line in output.splitlines() if line.strip()]
    return lines[-1][:160] if lines else ""


def final_block(text: str) -> str:
    index = text.rfind("STATUS:")
    if index >= 0:
        return text[index:].strip().strip("`").strip()
    tail = "\n".join(text.strip().splitlines()[-15:])
    return f"(no STATUS block; last lines)\n{tail}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("brief", type=Path)
    parser.add_argument("--mode", default="accept-edits", choices=["accept-edits", "plan"])
    parser.add_argument("--model", default="gemini-4-hydrogen-medium")
    parser.add_argument("--timeout", default="900s")
    parser.add_argument("--fix-rounds", type=int, default=2)
    parser.add_argument("--no-review", action="store_true", help="skip the Neon code review")
    args = parser.parse_args()

    brief = args.brief.read_text(encoding="utf-8")
    rules = (SKILL / "CODER_RULES.md").read_text(encoding="utf-8")
    checks = parse_checks(brief) if args.mode == "accept-edits" else []

    head_before = git("rev-parse", "HEAD")
    dirty_before = changed_paths()
    RUNS.mkdir(exist_ok=True)
    log_path = RUNS / f"{datetime.now():%Y%m%d-%H%M%S}.log"
    log = [f"model={args.model} mode={args.mode}\n\n{brief}"]
    started = datetime.now()
    task = brief.splitlines()[0].lstrip("# ").removeprefix("Task:").strip() if brief else "task"
    tracker = Tracker(task, args.mode, args.fix_rounds)

    tracker.stage("coding")
    reply = run_agy(f"{rules}\n\n---\n\n{brief}", args, None)
    tracker.add_usage("coder", reply)
    conversation = reply.get("conversation_id")
    log.append(f"=== agy round 0 ===\n{reply.get('response', '')}\n{reply['stderr']}")
    tracker.stage("checks")
    results = run_checks(checks)
    tracker.checks(results)
    rounds = 0
    while any(not ok for _, ok, _ in results) and rounds < args.fix_rounds and conversation:
        rounds += 1
        failures = "\n\n".join(
            f"$ {cmd}\n" + "\n".join(out.splitlines()[-FAIL_TAIL_LINES:])
            for cmd, ok, out in results
            if not ok
        )
        log.append(f"=== check failures before round {rounds} ===\n{failures}")
        prompt = (
            f"The lead ran the checks and these failed:\n\n{failures}\n\n"
            "Fix the cause (do not weaken tests), then end with the STATUS block."
        )
        tracker.stage("fixing", round=rounds)
        reply = run_agy(prompt, args, conversation)
        tracker.add_usage("coder", reply)
        log.append(f"=== agy round {rounds} ===\n{reply.get('response', '')}\n{reply['stderr']}")
        tracker.stage("checks")
        results = run_checks(checks)
        tracker.checks(results)

    for cmd, ok, out in results:
        log.append(f"=== final check {'PASS' if ok else 'FAIL'}: {cmd} ===\n{out}")
    log_path.write_text("\n\n".join(log), encoding="utf-8")

    dirty_after = changed_paths()
    new_changes = sorted(p for p, h in dirty_after.items() if dirty_before.get(p) != h)
    violations = [p for p in new_changes if p.startswith(PROTECTED)]
    if git("rev-parse", "HEAD") != head_before:
        violations.append("HEAD moved (agy committed)")
    elapsed = (datetime.now() - started).total_seconds()

    print(
        f"exit={reply['exit']} fix_rounds={rounds} time={elapsed:.0f}s "
        f"log={log_path.relative_to(ROOT)}"
    )
    print(final_block(reply.get("response") or reply["stderr"]))
    for cmd, ok, out in results:
        print(f"CHECK {'PASS' if ok else 'FAIL'}: {cmd} | {summary_line(out)}")
    if not checks and args.mode == "accept-edits":
        print("CHECK: none listed in brief")
    print("NEW CHANGES:", ", ".join(new_changes) or "none")
    if violations:
        print("VIOLATIONS:", ", ".join(violations))
    failed = bool(reply["exit"] or violations or any(not ok for _, ok, _ in results))
    verdict = None
    if not failed and new_changes and args.mode == "accept-edits" and not args.no_review:
        report, review_log = review(new_changes, brief, tracker=tracker)
        verdict = verdict_word(report)
        print(f"--- review ({review_log.relative_to(ROOT) if review_log else 'none'}) ---")
        print(report)
        failed = not report.startswith("VERDICT: approve")
    tracker.finish(not failed, verdict)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
