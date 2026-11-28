"""PostToolUse hook: format and lint edited Python files with the project's ruff."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUFF = ROOT / ".venv" / "Scripts" / "ruff.exe"


def main() -> int:
    data = json.load(sys.stdin)
    path = (data.get("tool_input") or {}).get("file_path", "")
    if not path.endswith(".py") or not RUFF.exists():
        return 0
    subprocess.run([str(RUFF), "format", path], capture_output=True, text=True, cwd=ROOT)
    result = subprocess.run(
        [str(RUFF), "check", path], capture_output=True, text=True, cwd=ROOT
    )
    if result.returncode != 0:
        print(result.stdout + result.stderr, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
