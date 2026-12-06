"""The composition vs sky export timing harness (SG S4a)."""

from pathlib import Path

import pytest
from composition_scene import scene_project

from astromosaic.storage.project import save_project
from tools.composition_benchmark import time_exports


def test_time_exports_reports_both_layers_and_a_ratio(tmp_path: Path) -> None:
    project = tmp_path / "scene.astromosaic"
    save_project(project, scene_project(tmp_path))
    work = tmp_path / "work"

    times = time_exports(project, work)

    assert set(times) == {"sky", "composition", "ratio"}
    assert all(value > 0 for value in times.values())
    assert times["ratio"] == pytest.approx(times["composition"] / times["sky"])
