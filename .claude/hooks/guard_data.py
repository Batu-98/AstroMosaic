"""PreToolUse hook: block edits to original observational data and generated output."""
import json
import re
import sys

BLOCKED = re.compile(
    r"(\.(fit|fits|fts|fz|xisf|tif|tiff|npy|npz|astromosaic)(\.gz)?$)"
    r"|(^|[\/])(data|output|catalogs|cache)[\/]"
    r"|(^|[\/])\.env$",
    re.IGNORECASE,
)


def main() -> int:
    data = json.load(sys.stdin)
    path = (data.get("tool_input") or {}).get("file_path", "")
    if path and BLOCKED.search(path):
        print(
            f"Blocked: {path} is original data, generated output or a secret. "
            "AGENTS.md section 5 requires preserving original inputs.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
