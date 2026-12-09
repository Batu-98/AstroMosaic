from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from astromosaic.cli import project as cli_project
from astromosaic.core.job import JobContext


def test_solve_selection_progress_ignores_prefilled_outcomes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fake_solve(project: Any, indices: Any, *args: Any, **kwargs: Any) -> Any:
        for index in indices:
            yield SimpleNamespace(
                index=index,
                status="failed",
                stage="solve",
                error="no stars",
                budget=None,
                quality=None,
                attempts=(),
                sidecar=None,
            )

    monkeypatch.setattr("astromosaic.storage.project.solve_project_panels", fake_solve)
    @dataclass(frozen=True)
    class _Project:
        panels: tuple[None, ...]

    project = _Project((None, None, None))
    outcomes: list[dict[str, object]] = [{"panel": 9}]
    progress: list[tuple[int, int]] = []

    _, returned, failed = cli_project.solve_project_selection(
        project,  # type: ignore[arg-type]
        (0, 2),
        None,  # type: ignore[arg-type]
        tmp_path,
        JobContext(),
        on_progress=lambda done, total: progress.append((done, total)),
        outcomes=outcomes,
    )

    assert progress == [(0, 2), (1, 2), (2, 2)]
    assert failed == 2 and len(returned) == 3
