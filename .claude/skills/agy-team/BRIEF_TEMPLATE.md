# Task: <one line>

## Goal
<what must be true when done, 1-3 sentences>

## Files
- <path>: <what to change>
- <test path>: <tests to add or update>

## Details
<signatures, behavior, edge cases, the existing function or pattern to follow (path:line)>

## Checks
<!-- The runner executes each backticked command (must start with .venv\Scripts\). -->
- `.venv\Scripts\pytest.exe <test paths> -q`
- `.venv\Scripts\ruff.exe check <paths>`
- `.venv\Scripts\ruff.exe format --check <paths>`
