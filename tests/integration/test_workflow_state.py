"""R6a workflow state: what the guided flow does next, without Qt."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits

from astromosaic.astrometry.hints import PanelOptics
from astromosaic.astrometry.solve import SolveOptions
from astromosaic.pipeline.workflow import (
    PanelFacts,
    WorkflowFacts,
    panel_facts,
    solver_ready,
    workflow_state,
)
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    PanelInspection,
    ProjectPanel,
)
from tests.composition_scene import scene_project

KNOWN = PanelFacts("Missing", 14.0, 4.5, False, "ILCE-7M3")


def _project(tmp_path: Path, count: int = 2) -> MosaicProject:
    panels = []
    for index in range(count):
        path = tmp_path / f"p{index}.fits"
        fits.writeto(path, np.zeros((8, 8), np.float32))
        panels.append(ProjectPanel(FileReference.capture(path)))
    return MosaicProject(tuple(panels))


def _facts(*panels: PanelFacts, ready: bool = True, auto: bool = True) -> WorkflowFacts:
    return WorkflowFacts(tuple(panels), ready, auto)


def test_empty_project_is_add_panels() -> None:
    state = workflow_state(MosaicProject(), _facts())
    assert state.step == "add-panels"
    assert state.to_solve == ()


def test_missing_focal_blocks_and_lists_panel(tmp_path: Path) -> None:
    state = workflow_state(_project(tmp_path), _facts(replace(KNOWN, focal_mm=None), KNOWN))
    assert state.step == "complete-optics"
    assert state.missing_optics == (0,)
    assert state.to_solve == (1,)
    assert state.panels[0] == "needs-focal"
    assert state.status_text(0) == "Needs focal length"


def test_missing_pixel_size_text(tmp_path: Path) -> None:
    state = workflow_state(_project(tmp_path, 1), _facts(replace(KNOWN, pixel_um=None)))
    assert state.panels == ("needs-pixel",)
    assert state.status_text(0) == "Needs pixel size"


def test_catalog_pixel_estimate_counts_as_known(tmp_path: Path) -> None:
    state = workflow_state(_project(tmp_path, 1), _facts(replace(KNOWN, pixel_estimated=True)))
    assert state.step == "solve"
    assert state.to_solve == (0,)
    assert state.panels == ("waiting",)
    assert state.status_text(0) == "Waiting to solve"


def test_no_solver_is_complete_optics(tmp_path: Path) -> None:
    state = workflow_state(_project(tmp_path, 1), _facts(KNOWN, ready=False))
    assert state.step == "complete-optics"
    assert state.missing_optics == ()
    assert state.to_solve == (0,)


def test_embedded_and_sidecar_wcs_not_solved(tmp_path: Path) -> None:
    state = workflow_state(
        _project(tmp_path),
        _facts(replace(KNOWN, wcs="Embedded"), replace(KNOWN, wcs="Sidecar", focal_mm=None)),
    )
    assert state.to_solve == ()
    assert state.missing_optics == ()
    assert [state.status_text(i) for i in (0, 1)] == ["WCS in file", "Solved"]
    assert state.step == "align"


def test_running_and_failed_solves(tmp_path: Path) -> None:
    state = workflow_state(
        _project(tmp_path),
        _facts(replace(KNOWN, solve="running"), replace(KNOWN, solve="failed")),
    )
    assert state.panels == ("solving", "solve-failed")
    assert state.status_text(0) == "Solving…"
    assert state.status_text(1) == "Solve failed"
    assert state.to_solve == ()


def test_uninspected_panel_is_checking(tmp_path: Path) -> None:
    state = workflow_state(_project(tmp_path, 1), _facts(replace(KNOWN, wcs=None)))
    assert state.panels == ("checking",)
    assert state.status_text(0) == "Checking…"
    assert state.to_solve == ()


def test_ground_panels_never_solved(tmp_path: Path) -> None:
    project = _project(tmp_path)
    project = replace(project, panels=(project.panels[0], project.panels[1].with_role("ground")))
    state = workflow_state(project, _facts(KNOWN, replace(KNOWN, focal_mm=None)))
    assert state.panels[1] == "ground-panel"
    assert state.status_text(1) == "Ground panel"
    assert state.to_solve == (0,)
    assert state.missing_optics == ()


@pytest.mark.parametrize("outcome", ["failed", "skipped"])
def test_failed_or_skipped_does_not_block_align(tmp_path: Path, outcome: str) -> None:
    state = workflow_state(
        _project(tmp_path, 1),
        _facts(replace(KNOWN, focal_mm=None, solve=outcome)),  # type: ignore[arg-type]
    )
    assert state.step == "align"
    assert state.missing_optics == ()


def test_opened_project_does_not_auto_solve(tmp_path: Path) -> None:
    state = workflow_state(
        _project(tmp_path), _facts(KNOWN, replace(KNOWN, focal_mm=None), auto=False)
    )
    assert state.step == "align"
    assert state.to_solve == ()
    assert state.panels == ("not-solved", "not-solved")
    assert state.status_text(1) == "Not solved"


def test_sky_ground_without_ground_solution_is_align(tmp_path: Path) -> None:
    project = replace(scene_project(tmp_path), ground_solution=None)
    facts = _facts(*(replace(KNOWN, wcs="Sidecar"),) * 3)
    assert workflow_state(project, facts).step == "align"


def test_current_alignment_is_ready(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    facts = _facts(*(replace(KNOWN, wcs="Sidecar"),) * 3)
    assert workflow_state(project, facts).step == "ready"


def test_facts_must_match_panels(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="one fact per panel"):
        workflow_state(_project(tmp_path), _facts(KNOWN))


def test_panel_facts_prefers_typed_optics(tmp_path: Path) -> None:
    panel = replace(_project(tmp_path, 1).panels[0], optics=PanelOptics(24.0, None, None))
    info = PanelInspection(
        "Missing", "", PanelOptics(14.0, 5.9, 5.9), "ILCE-7M3", catalog_pixel_size=True
    )
    facts = panel_facts(panel, info, "running")
    assert facts == PanelFacts("Missing", 24.0, 5.9, True, "ILCE-7M3", "running")
    assert panel_facts(panel, None) == PanelFacts(None, 24.0, None, False, None)


def test_typed_pixel_size_is_not_an_estimate(tmp_path: Path) -> None:
    panel = replace(_project(tmp_path, 1).panels[0], optics=PanelOptics(None, 4.0, 4.0))
    info = PanelInspection("Missing", "", PanelOptics(14.0, 5.9, 5.9), catalog_pixel_size=True)
    assert panel_facts(panel, info).pixel_estimated is False


def test_solver_ready() -> None:
    assert not solver_ready(SolveOptions())
    assert solver_ready(SolveOptions(astap=Path("a.exe"), astap_catalog=Path("d")))
    assert not solver_ready(SolveOptions(astap=Path("a.exe")))
    assert solver_ready(SolveOptions(gaia_catalog=Path("g"), gaia_index=Path("i")))
