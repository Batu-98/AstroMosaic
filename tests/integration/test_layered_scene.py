"""The composition preview of a Sky + Ground project carries the two-layer GPU scene (S4a)."""

from pathlib import Path

from composition_scene import scene_project

from astromosaic.core.job import JobContext
from astromosaic.storage.project import preview_project_layer


def test_composition_preview_carries_a_two_layer_scene(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    frame = preview_project_layer(project, "composition", JobContext(), gpu_scene=True)
    assert frame.gpu_scene is not None
    assert {panel.layer for panel in frame.gpu_scene.panels} == {0, 1}
    assert frame.tile.valid.any()


def test_ground_layer_preview_keeps_the_cpu_frame(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    frame = preview_project_layer(project, "ground", JobContext(), gpu_scene=True)
    assert frame.gpu_scene is None and frame.tile.valid.any()


def test_composition_preview_without_the_flag_has_no_scene(tmp_path: Path) -> None:
    frame = preview_project_layer(scene_project(tmp_path), "composition", JobContext())
    assert frame.gpu_scene is None
