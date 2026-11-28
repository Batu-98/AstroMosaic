"""Stop hook: remind to update progression.md when code changed but the log did not."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    data = json.load(sys.stdin)
    if data.get("stop_hook_active"):
        return 0
    out = subprocess.run(
        ["git", "status", "--porcelain"], capture_output=True, text=True, cwd=ROOT
    ).stdout
    files = [line[3:].strip() for line in out.splitlines()]
    code = [f for f in files if f.startswith(("src/", "tests/", "tools/", "packaging/"))]
    if code and "progression.md" not in files:
        print(
            "Code changed but progression.md has no new entry. AGENTS.md section 8 requires "
            "a short entry (what changed, what was checked, what is next).",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
