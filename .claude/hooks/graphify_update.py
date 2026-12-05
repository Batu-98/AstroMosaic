"""Stop hook: rebuild the Graphify code graph when sources changed since the last build.

AST-only update (no LLM, nothing uploaded, about 12 s). Never blocks the session:
every failure is reported on stderr and the hook still exits 0.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / ".tooling" / "graphify-venv" / "Scripts" / "graphify.exe"
GRAPH = ROOT / "graphify-out" / "graph.json"
WATCHED = ("src", "tests", "tools", "docs", "examples")
SUFFIXES = {".py", ".md", ".toml", ".ps1"}


def newest_source_mtime() -> float:
    newest = 0.0
    for name in WATCHED:
        for path in (ROOT / name).rglob("*"):
            if path.suffix in SUFFIXES and "__pycache__" not in path.parts:
                newest = max(newest, path.stat().st_mtime)
    for path in ROOT.glob("*.md"):
        if path.name not in {"progression.md", "questions_open_topics.md"}:
            newest = max(newest, path.stat().st_mtime)
    return newest


def main() -> int:
    try:
        if sys.stdin and not sys.stdin.isatty():
            data = json.load(sys.stdin)
            if data.get("stop_hook_active"):
                return 0
        if not EXE.exists():
            return 0
        if GRAPH.exists() and newest_source_mtime() <= GRAPH.stat().st_mtime:
            return 0
        result = subprocess.run(
            [str(EXE), "update", "."], capture_output=True, text=True, cwd=ROOT, timeout=300
        )
        if result.returncode != 0:
            print("graphify update failed:\n" + result.stderr[-800:], file=sys.stderr)
        elif GRAPH.exists():
            os.utime(GRAPH)  # an unchanged graph is not rewritten; mark it as checked
    except Exception as exc:  # the hook must never block a session
        print(f"graphify hook skipped: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
