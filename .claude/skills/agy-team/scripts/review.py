"""Review a working-tree change with the agy reviewer model and print its report.

Usage:
    .venv\\Scripts\\python.exe .claude/skills/agy-team/scripts/review.py [paths ...] [--brief brief.md]
        [--base HEAD] [--model gemini-4-neon-high] [--timeout 600s]

With no paths it reviews every tracked change against --base plus untracked
files. The diff is written to .claude/skills/agy-team/runs/ and the reviewer (read-only,
plan mode) reads it from there, so large diffs do not hit the command-line
limit. Only the reviewer's report block is printed.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from status import Tracker  # noqa: E402

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
ROOT = HERE.parents[3]
RUNS = SKILL / "runs"
DEFAULT_MODEL = "gemini-4-neon-high"


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return result.stdout


VERIFY_PREFIXES = (
    ".venv\\Scripts\\python.exe -m pytest ",
    ".venv/Scripts/python.exe -m pytest ",
    ".venv\\Scripts\\ruff.exe ",
    ".venv/Scripts/ruff.exe ",
    ".venv\\Scripts\\mypy.exe ",
    ".venv/Scripts/mypy.exe ",
)
MAX_VERIFY = 4
VERIFY_TIMEOUT_S = 600
VERIFY_TAIL_LINES = 60


def _call_agy(prompt: str, model: str, timeout: str, conversation: str | None = None) -> dict:
    command = [
        "agy", "-p", prompt, "--model", model, "--mode", "plan",
        "--print-timeout", timeout, "--disable-slash-commands", "--output-format", "json",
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
    data["_stderr"] = result.stderr
    return data


def verify_requests(response: str) -> list[str]:
    """Backticked commands under a VERIFY: line, limited to read-only test and lint tools."""
    commands: list[str] = []
    active = False
    for line in response.splitlines():
        stripped = line.strip()
        if stripped.startswith("VERIFY:"):
            active = True
            stripped = stripped.removeprefix("VERIFY:").strip()
        if not active or "`" not in stripped:
            continue
        command = stripped.split("`")[1].strip()
        unsafe = any(mark in command for mark in ("&", "|", ";", ">", "<"))
        if command.startswith(VERIFY_PREFIXES) and not unsafe and command not in commands:
            commands.append(command)
    return commands[:MAX_VERIFY]


def run_verification(command: str) -> tuple[str, int, str]:
    proc = subprocess.Popen(
        command, cwd=ROOT, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    try:
        output, _ = proc.communicate(timeout=VERIFY_TIMEOUT_S)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False
        )
        output, code = f"timed out after {VERIFY_TIMEOUT_S}s", -1
    tail = "\n".join((output or "").strip().splitlines()[-VERIFY_TAIL_LINES:])
    return command, code, tail


def build_diff(paths: list[str], base: str) -> str:
    tracked = git("diff", base, "--", *paths) if paths else git("diff", base)
    untracked = git("ls-files", "--others", "--exclude-standard", "--", *paths).split()
    parts = [tracked]
    for path in untracked:
        parts.append(git("diff", "--no-index", "--", "/dev/null", path))
    return "\n".join(part for part in parts if part.strip())


def review(
    paths: list[str],
    brief: str | None,
    base: str = "HEAD",
    model: str = DEFAULT_MODEL,
    timeout: str = "600s",
    tracker: Tracker | None = None,
) -> tuple[str, Path | None]:
    """Run the reviewer and return (report, log path). Report is empty-diff text if no change."""
    diff = build_diff(paths, base)
    if not diff.strip():
        return "VERDICT: approve\nSUMMARY: no changes to review", None
    if tracker:
        tracker.stage("review")
    RUNS.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    diff_path = RUNS / f"review-{stamp}.diff"
    diff_path.write_text(diff, encoding="utf-8")

    rules = (SKILL / "REVIEWER_RULES.md").read_text(encoding="utf-8")
    brief_part = f"## Task brief\n\n{brief}" if brief else "## Task brief\n\n(none given)"
    prompt = (
        f"{rules}\n\n---\n\nDiff file to review: `{diff_path.relative_to(ROOT).as_posix()}`"
        f"\n\n{brief_part}"
    )
    data = _call_agy(prompt, model, timeout)
    conversation = data.get("conversation_id")
    response = data.get("response", "")
    if tracker:
        tracker.add_usage("reviewer", data)
    transcript = [f"{prompt}\n\n=== response ===\n{response}\n{data.get('_stderr', '')}"]

    requests = verify_requests(response)
    if requests and "VERDICT:" not in response and conversation:
        if tracker:
            tracker.stage("review-verify")
        results = [run_verification(command) for command in requests]
        follow_up = (
            "Here are the outputs of the commands you asked for. Give the final report block now"
            " (no more VERIFY requests).\n\n"
            + "\n\n".join(
                f"$ {command}\nexit={code}\n{output}" for command, code, output in results
            )
        )
        data = _call_agy(follow_up, model, timeout, conversation)
        response = data.get("response", "")
        if tracker:
            tracker.add_usage("reviewer", data)
        transcript.append(f"=== verification ===\n{follow_up}\n\n=== response ===\n{response}")

    log_path = RUNS / f"review-{stamp}.log"
    log_path.write_text("\n\n".join(transcript), encoding="utf-8")

    index = response.rfind("VERDICT:")
    if index < 0:
        tail = "\n".join((response or data.get("_stderr", "")).strip().splitlines()[-15:])
        return f"VERDICT: error (no report block)\n{tail}", log_path
    return response[index:].strip().strip("`").strip(), log_path


def verdict_word(report: str) -> str:
    first = report.splitlines()[0] if report else ""
    return first.removeprefix("VERDICT:").strip().split(" ")[0] or "error"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--brief", type=Path)
    parser.add_argument("--base", default="HEAD")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--timeout", default="600s")
    args = parser.parse_args()

    brief = args.brief.read_text(encoding="utf-8") if args.brief else None
    task = brief.splitlines()[0].lstrip("# ").strip() if brief else "manual review"
    tracker = Tracker(task, "review")
    report, log_path = review(args.paths, brief, args.base, args.model, args.timeout, tracker)
    approved = report.startswith("VERDICT: approve")
    tracker.finish(approved, verdict_word(report))
    if log_path:
        print(f"review log={log_path.relative_to(ROOT)}")
    print(report)
    return 0 if approved else 1


if __name__ == "__main__":
    sys.exit(main())
