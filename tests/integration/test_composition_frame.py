"""The composition frames like the sky preview (R6a: export what you see)."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from composition_scene import scene_project

from astromosaic.alignment.ground_solution import GroundPlacement
from astromosaic.alignment.solution import PanelPlacement
from astromosaic.core.job import JobContext
from astromosaic.storage import project as project_module


class _Stop(Exception):
    pass


@pytest.mark.parametrize("auto", [True, False])
def test_composition_sky_set_uses_the_project_framing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, auto: bool
) -> None:
    project = replace(
        scene_project(tmp_path), auto_frame_preview=auto, frame_locks=frozenset({"scale"})
    )
    seen: dict[str, Any] = {}

    def spy(**kwargs: Any) -> None:
        seen.update(kwargs)
        raise _Stop

    monkeypatch.setattr(project_module, "_prepare_mosaic", spy)
    with pytest.raises(_Stop), project_module._layer_sets(project, JobContext()):
        pass
    assert seen["auto_frame"] is auto
    assert seen["frame_locks"] == frozenset({"scale"})


def test_automatic_grid_fits_native_scale_in_a_relative_frame(tmp_path: Path) -> None:
    project = scene_project(tmp_path)  # unanchored alignment, saved scale 412 arcsec/px
    native = project_module._layer_sets
    with native(project, JobContext()) as (sky, _, _):
        saved_scale = sky.spec.scale_arcsec
    auto = replace(
        project, auto_frame_preview=True, render=replace(project.render, scale_arcsec=2.0)
    )
    with native(auto, JobContext()) as (sky, _, _):
        fitted = sky.spec.scale_arcsec
    assert saved_scale == 412.0
    assert fitted > 100.0  # the native scale, not the 2 arcsec/px project default
    locked = replace(auto, frame_locks=frozenset({"scale"}))
    with native(locked, JobContext()) as (sky, _, _):
        assert sky.spec.scale_arcsec == 2.0


@pytest.mark.parametrize("roles", [None, ("sky", "ground", "ground")])
def test_ground_set_fits_no_brightness_in_the_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, roles: tuple[Any, ...] | None
) -> None:
    """The ground tone sets the ground level, also when no panel shows both sky and ground."""
    project = scene_project(tmp_path, raw=True)
    if roles is not None:
        panels = tuple(p.with_role(r) for p, r in zip(project.panels, roles, strict=True))
        project = replace(project, panels=panels)
        assert project.alignment is not None and project.ground_solution is not None
        project = replace(
            project,
            alignment=replace(
                project.alignment,
                sources_key=project.alignment_sources_key(),
                panels=(
                    project.alignment.panels[0],
                    *(PanelPlacement("unplaced") for _ in range(2)),
                ),
            ),
            ground_solution=replace(
                project.ground_solution,
                sources_key=project.ground_sources_key(),
                panels=(
                    GroundPlacement("unplaced", reason="no foreground"),
                    *project.ground_solution.panels[1:],
                ),
            ),
        )
    seen: list[str] = []
    prepare = project_module.__dict__["_prepare_mosaic"]

    def spy(**kwargs: Any) -> Any:
        seen.append(kwargs["photo_inputs"].settings.brightness)
        return prepare(**kwargs)

    monkeypatch.setattr(project_module, "_prepare_mosaic", spy)
    with project_module._layer_sets(project, JobContext(), photo=True) as (_, ground, _):
        assert all(panel.correction is not None for panel in ground.panels)
    assert seen == [project.photo_settings.brightness, "off"]
    assert project.photo_settings.brightness != "off"
