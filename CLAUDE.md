@AGENTS.md

# Claude Code environment notes

- Use the project environment: `.venv\Scripts\python.exe` (Python 3.13). The system `python` is 3.10 and must not be used.
- Run tools from the venv: `.venv\Scripts\pytest.exe`, `.venv\Scripts\ruff.exe check src tests`, `.venv\Scripts\ruff.exe format`, `.venv\Scripts\mypy.exe`.
- Poetry lives in `%USERPROFILE%\.poetry-venv\Scripts`. Use `poetry check --lock` before release tags.
- Open test windows and dialogs on the second monitor when one is available (AGENTS.md section 7).
- `progression.md` is long. Read only its "Current State" section and the newest entries, not the whole file.
- Windows beta build and handoff: use the `windows-beta-handoff` skill.
- Graphify CLI is not on PATH. Wherever the `## graphify` section below says `graphify`, run `.tooling\graphify-venv\Scripts\graphify.exe` (or prepend `.tooling\graphify-venv\Scripts` to PATH for the shell). `.graphifyignore` leaves out the journals (`progression.md`, `questions_open_topics.md`), `.claude/`, `packaging/` and `poetry.lock`. The Stop hook `.claude/hooks/graphify_update.py` (registered in `.claude/settings.json`) rebuilds the graph automatically at the end of a turn when sources are newer than `graphify-out/graph.json`; run `graphify update .` by hand only when you query right after editing.
- Subagent `agy-hydrogen-medium` (`.claude/agents/agy-hydrogen-medium.md`) runs medium-load, well-scoped tasks through the Antigravity CLI: `agy -p "<prompt>" --model gemini-4-hydrogen-medium --mode plan`. Use it for routine work (standard features, bug fixes with a known cause, small multi-file changes, test and lint runs). Keep design-heavy numerical, WCS and registration work, and the journal and ADR records, in the main session. It sends project content to an external model, so give it only what the task needs.
- Library documentation (Astropy, reproject, PySide6, SciPy) is available through the Context7 MCP server in `.mcp.json`.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
