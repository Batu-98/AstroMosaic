"""S2 acceptance on the real master set: ground stitch of `pano16-denoise`.

The held-out P95 target (1.5 px) is recorded, not asserted. Set
``ASTROMOSAIC_GROUND_REPORT`` to a JSON path to keep the report; otherwise it
is written in the test's temporary folder and printed.
"""

import json
import os
from dataclasses import replace
from pathlib import Path
from time import perf_counter

import pytest

from astromosaic.core.job import JobContext
from astromosaic.pipeline.alignment import AlignOptions, align_project
from astromosaic.pipeline.ground_align import align_ground
from astromosaic.pipeline.sky_ground import apply_mask_estimates, estimate_panel_masks
from astromosaic.storage.project import load_project, save_project

_ROOT = Path(__file__).resolve().parents[2]
_SET = _ROOT / "data/pano16_denoise"
_PROJECT = _SET / "pano16_denoise.astromosaic"
_PANELS = ("DSC07211", "DSC07217", "DSC07223", "DSC07229", "DSC07235")


def _require() -> None:
    paths = [_PROJECT, *(_SET / f"{name}.tiff" for name in _PANELS)]
    if not all(path.is_file() for path in paths):
        pytest.skip("Place the pano16-denoise set in data/pano16_denoise (docs/regression-set.md).")


def test_pano16_denoise_ground_links_every_adjacent_pair(tmp_path: Path) -> None:
    _require()
    pytest.importorskip("cv2")
    job = JobContext()
    project = load_project(_PROJECT)
    # As in the S1 run: clear the manual Sky tags and estimate the masks automatically.
    project = replace(
        project,
        workflow="sky-ground",
        panels=tuple(panel.with_automatic_role() for panel in project.panels),
    )
    started = perf_counter()
    estimates, problems = estimate_panel_masks(project, range(len(project.panels)), job)
    assert not problems
    project = apply_mask_estimates(project, estimates)
    masks_seconds = perf_counter() - started

    started = perf_counter()
    # Offline sky alignment: no ASTAP anchors, so the run needs only the images.
    sky = align_project(
        project, AlignOptions(anchors=False), project.render.working_bytes, job
    ).solution
    assert sky is not None
    sky_seconds = perf_counter() - started
    sky_json = sky.to_json()
    aligned = replace(project, alignment=sky)

    started = perf_counter()
    result = align_ground(aligned, project.render.working_bytes, job)
    ground_seconds = perf_counter() - started
    solution = result.solution

    report = {
        "set": "pano16-denoise",
        "roles": [panel.role for panel in project.panels],
        "mask_states": [panel.mask_status for panel in project.panels],
        "seconds": {"masks": masks_seconds, "sky": sky_seconds, "ground": ground_seconds},
        "target_held_out_p95_px": 1.5,
        "ground": result.report,
    }
    destination = Path(os.environ.get("ASTROMOSAIC_GROUND_REPORT", tmp_path / "ground.json"))
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))

    linked = {(link.left, link.right) for link in solution.links}
    assert {(index, index + 1) for index in range(len(_PANELS) - 1)} <= linked

    # The ground stage leaves the sky alignment as it was, also after a save and reload.
    assert aligned.alignment is sky and sky.to_json() == sky_json
    path = tmp_path / "ground.astromosaic"
    save_project(path, replace(aligned, ground_solution=solution))
    reloaded = load_project(path)
    current = reloaded.current_alignment()
    assert current is not None and current.to_json() == sky_json
    assert reloaded.current_ground_solution() == solution
