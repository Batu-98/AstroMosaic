---
name: agy-team
description: Delegate routine coding to the agy coder (Gemini Hydrogen Medium) and review it with the agy reviewer (Gemini Neon Medium), with Claude as lead. Use before writing or changing code for UI and CLI wiring, tests, bug fixes with a known cause, refactors, small multi-file changes or lint fixes, and to get an independent review of any diff.
---

# agy team: Claude leads, agy codes and reviews

The owner sets direction only. Claude is the lead: it plans, splits the work, writes briefs, decides on review findings, and keeps the records, commits and merges. The aim is to save Claude tokens: agy does the typing, fixing and first review; Claude reads short reports.

- **Coder:** `gemini-4-hydrogen-medium`, accept-edits mode. It edits files but cannot run shell commands headless (agy allow rules match exact command lines only).
- **Reviewer:** `gemini-4-neon-high`, plan mode, read-only. It may ask once for up to 4 verification commands (pytest, ruff, mypy only); `scripts/review.py` runs them and returns the output before the final verdict.

Paths below are relative to this skill folder (`.claude/skills/agy-team/`); run commands from the repository root.

## What goes where

| Delegate to agy | Keep in the lead session |
|---|---|
| UI and CLI wiring, tests, bug fixes with a known cause, refactors, small multi-file changes, lint fixes | numerical algorithms, WCS, registration, background and color science, export correctness, architecture, `progression.md`, `questions_open_topics.md`, ADRs, commits, merges, releases |

A mixed task: the lead designs and writes the delicate core, agy does the wiring and tests around it.

## Workflow

1. **Brief.** Copy `BRIEF_TEMPLATE.md` to the scratchpad and fill it: exact files, the pattern to follow as `path:line`, the edge cases, and a `## Checks` list of backticked `.venv\Scripts\...` commands (targeted tests, `ruff check`, `ruff format --check`). Do not repeat project rules: `CODER_RULES.md` is prepended automatically. Give only what the task needs; no secrets, user images or private data (agy is an external model).
2. **Run.** `.venv\Scripts\python.exe .claude/skills/agy-team/scripts/run.py <brief.md>`
   - Options: `--timeout 900s` (default), `--fix-rounds 2` (default), `--no-review`, `--mode plan` (read-only analysis, no checks or review).
   - Run it with a Bash timeout above the agy timeout, and one task at a time per set of files.
3. **What the runner does without Claude tokens:** agy edits; the runner executes the `## Checks`; failures go back to the same agy conversation up to `--fix-rounds` times; when all checks pass, `scripts/review.py` sends the changed files and the brief to the reviewer.
4. **Read the report.** It prints agy's `STATUS` block, one `CHECK PASS|FAIL` line per check, `NEW CHANGES`, any `VIOLATIONS` (protected files edited or a commit made), then the review block. Exit code 0 means checks passed and the review approved.
5. **Decide** (see below), then commit and record in the lead session.

Live progress: both scripts write `runs/status.json` at each stage (coding, checks, fixing, review, done) with check results, verdict and Gemini token counts, and append finished runs to `runs/history.jsonl`. The `agy-monitor` mod reads them for the `/agent-monitor` pane and the status line; the lead never needs to poll them.

Full transcripts and review diffs are in `runs/` (git-ignored). Open them only when the status is `partial` or `blocked`, a check still fails, or the review reports an error.

## Controlling the reviewer

The reviewer advises; the lead decides.

- Confirm each `high` or `medium` finding at its `path:line` (or with a quick test) before acting. Drop the ones that do not hold.
- Send confirmed findings to the coder in one corrective brief that quotes them, with `--no-review` off so the fix is reviewed again.
- `low` findings are optional. A `block` verdict is never merged unconfirmed.
- When the reviewer repeats a false positive or misses a class of defect, tighten `REVIEWER_RULES.md`.

Review any diff by hand, including the lead's own work:
`.venv\Scripts\python.exe .claude/skills/agy-team/scripts/review.py [paths ...] [--brief b.md] [--base main]`

Report format (from `REVIEWER_RULES.md`):

```
VERDICT: approve | changes | block
SUMMARY: <one line>
FINDINGS:
- [high|medium|low] <path>:<line> | <defect> | <failing input> | <fix>
TESTS: ok | missing: ... | weak: ...
SCOPE: ok | extra: ...
```

## When it fails

- `VIOLATIONS`: revert the protected-file change or the commit, then tighten the brief.
- A check still fails, or `STATUS: partial|blocked`: read the NOTES; send one corrective brief (what is wrong, `path:line`, expected behavior).
- Second failure, or the fix needs design judgment: do it in the lead session.
- agy errors or times out: report the error; do not switch models silently.

## Files

- `scripts/run.py`: coder run, checks, fix rounds, review hook, short report.
- `scripts/review.py`: reviewer run on a diff.
- `scripts/status.py`: live `status.json` and `history.jsonl` for the monitor pane.
- `CODER_RULES.md`: coder environment, code rules, forbidden files, `STATUS` block.
- `REVIEWER_RULES.md`: review scope, severities, report format.
- `BRIEF_TEMPLATE.md`: the brief skeleton.
