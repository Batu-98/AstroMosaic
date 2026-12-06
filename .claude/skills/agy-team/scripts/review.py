"""Review a working-tree change with the agy reviewer model and print its report.

Usage:
    .venv\\Scripts\\python.exe .claude/skills/agy-team/scripts/review.py [paths ...] [--brief brief.md]
        [--base HEAD] [--model gemini-4-neon-medium] [--timeout 600s]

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
DEFAULT_MODEL = "gemini-4-neon-medium"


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
    result = subprocess.run(
        [
            "agy",
            "-p",
            prompt,
            "--model",
            model,
            "--mode",
            "plan",
            "--print-timeout",
            timeout,
            "--disable-slash-commands",
            "--output-format",
            "json",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        data = {"response": result.stdout}
    response = data.get("response", "")
    if tracker:
        tracker.add_usage("reviewer", data)
    log_path = RUNS / f"review-{stamp}.log"
    log_path.write_text(
        f"{prompt}\n\n=== response ===\n{response}\n{result.stderr}", encoding="utf-8"
    )

    index = response.rfind("VERDICT:")
    if index < 0:
        tail = "\n".join((response or result.stderr).strip().splitlines()[-15:])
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
