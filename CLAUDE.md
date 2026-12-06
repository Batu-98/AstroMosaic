@AGENTS.md

# Claude Code environment notes

- Use the project environment: `.venv\Scripts\python.exe` (Python 3.13). The system `python` is 3.10 and must not be used.
- Run tools from the venv: `.venv\Scripts\pytest.exe`, `.venv\Scripts\ruff.exe check src tests`, `.venv\Scripts\ruff.exe format`, `.venv\Scripts\mypy.exe`.
- Poetry lives in `%USERPROFILE%\.poetry-venv\Scripts`. Use `poetry check --lock` before release tags.
- Open test windows and dialogs on the second monitor when one is available (AGENTS.md section 7).
- `progression.md` is long. Read only its "Current State" section and the newest entries, not the whole file.
- Windows beta build and handoff: use the `windows-beta-handoff` skill.
- Graphify CLI is not on PATH. Wherever the `## graphify` section below says `graphify`, run `.tooling\graphify-venv\Scripts\graphify.exe` (or prepend `.tooling\graphify-venv\Scripts` to PATH for the shell). `.graphifyignore` leaves out the journals (`progression.md`, `questions_open_topics.md`), `.claude/`, `packaging/` and `poetry.lock`. The Stop hook `.claude/hooks/graphify_update.py` (registered in `.claude/settings.json`) rebuilds the graph automatically at the end of a turn when sources are newer than `graphify-out/graph.json`; run `graphify update .` by hand only when you query right after editing.

## Lead and coder workflow (token saving)

The owner sets direction only; Claude leads (plans, splits, briefs, decides, records, commits). Do not write routine code yourself: for UI and CLI wiring, tests, bug fixes with a known cause, refactors, small multi-file changes and lint fixes, use the `agy-team` skill (agy Hydrogen Medium codes, agy Neon Medium reviews). Numerical algorithms, WCS, registration, background and color science, export correctness, architecture and the records stay in the lead session.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- When graphify-out/graph.json exists, run `graphify query "<question>"` before your first grep, search or source-file read for a codebase question, and put this rule in every subagent prompt that explores code. Read raw files only for lines the graph or an earlier read already located. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. When the answer is under a Markdown heading, `graphify section "<heading>"` prints that section's text, so the .md need not be opened. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- A committed graphify-out/graph.json is rewritten whole on every build, so a large diff to it in a pull request is expected. Do not flag it as churn or suggest skipping the graph rebuild or its hooks.
