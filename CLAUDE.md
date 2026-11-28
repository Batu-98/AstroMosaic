@AGENTS.md

# Claude Code environment notes

- Use the project environment: `.venv\Scripts\python.exe` (Python 3.13). The system `python` is 3.10 and must not be used.
- Run tools from the venv: `.venv\Scripts\pytest.exe`, `.venv\Scripts\ruff.exe check src tests`, `.venv\Scripts\ruff.exe format`, `.venv\Scripts\mypy.exe`.
- Poetry lives in `%USERPROFILE%\.poetry-venv\Scripts`. Use `poetry check --lock` before release tags.
- Open test windows and dialogs on the second monitor when one is available (AGENTS.md section 7).
- `progression.md` is long. Read only its "Current State" section and the newest entries, not the whole file.
- Never read or write source images (`*.fit*`, `*.tif*`, `*.xisf`, `*.fz`), `data/`, `output/`, or `*.astromosaic` files directly. Hooks and deny rules enforce this; use the CLI or test fixtures instead.
- Windows beta build and handoff: use the `windows-beta-handoff` skill.
- Library documentation (Astropy, reproject, PySide6, SciPy) is available through the Context7 MCP server in `.mcp.json`.
