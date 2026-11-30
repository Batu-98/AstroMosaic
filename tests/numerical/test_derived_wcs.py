"""Check TAN-SIP WCS derived from the alignment camera model and their export."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from astropy.wcs import WCS
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchors import AnchorCheck, FrameAnchoring
from astromosaic.alignment.derived_wcs import derived_solution_wcs, tan_sip_from_camera
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.astrometry.solve import load_solution
from astromosaic.cli import main
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.io import open_panel
from astromosaic.storage.project import FileReference, MosaicProject, ProjectPanel, save_project

LENS = LensIntrinsics(1200, 800, 1000.0, k1=-0.05, k2=0.01, cx=6.0, cy=-4.0)
SKY = Rotation.from_rotvec([0.4, 1.1, -0.3]).as_matrix()
POSES = [Rotation.from_euler("y", angle, degrees=True) for angle in (0, 30)]


def _vector(rotation: Rotation) -> tuple[float, float, float]:
    values = rotation.as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def _pixel_errors(camera: PanelCamera, wcs: WCS, count: int = 4000) -> np.ndarray:
    """Distance in pixels between the camera model and the WCS at random pixels."""
    rng = np.random.default_rng(3)
    x = rng.uniform(0, camera.intrinsics.width - 1, count)
    y = rng.uniform(0, camera.intrinsics.height - 1, count)
    ra, dec = wcs.all_pix2world(x, y, 0)
    px, py, valid = camera.sky_to_pixels(ra, dec)
    assert valid.all()
    return np.hypot(px - x, py - y)


def _solution(key: str = "0" * 64) -> AlignmentSolution:
    frame = SolvedFrame(0, "unanchored", LENS, (), 100, 100, 0.5, 1.0)
    placements = tuple(
        PanelPlacement("unanchored", 0, _vector(pose), 0.5, 1.0) for pose in POSES
    ) + (PanelPlacement("unplaced"),)
    return AlignmentSolution(key, (frame,), placements, "0.1")


def _anchored(solution: AlignmentSolution) -> AlignmentSolution:
    check = AnchorCheck(0, "wcs-sidecar", True, 1.0, 0.0)
    return solution.with_anchoring(0, FrameAnchoring(SKY, (check,)))


def test_tan_sip_reproduces_a_distorted_rectilinear_camera() -> None:
    parities = []
    for mirrored in (False, True):
        camera = PanelCamera(LENS, _vector(Rotation.from_rotvec([0.3, -1.2, 0.5])), mirrored)
        derived = tan_sip_from_camera(camera)
        assert derived.accepted and derived.header is not None
        assert derived.max_error_px is not None and derived.max_error_px <= 0.06
        wcs = WCS(derived.header)
        assert wcs.wcs.ctype[0] == "RA---TAN-SIP" and wcs.sip is not None
        assert wcs.sip.ap is not None and wcs.sip.bp is not None
        assert np.allclose(wcs.wcs.crpix, np.array(LENS.principal_point) + 1)
        # Checked independently of the fit grids, through Astropy's own SIP evaluation.
        assert _pixel_errors(camera, wcs).max() < 0.06
        parities.append(np.sign(np.linalg.det(wcs.pixel_scale_matrix)))
    assert parities[0] == -parities[1]  # a mirrored camera flips the WCS parity


def test_a_wide_fisheye_is_declined_with_a_reason() -> None:
    lens = LensIntrinsics(6000, 4000, 3000.0, projection="equisolid")
    derived = tan_sip_from_camera(PanelCamera(lens, (0.1, 0.2, 0.3)))
    assert not derived.accepted and derived.reason is not None


def test_only_anchored_frames_get_a_derived_wcs() -> None:
    unanchored = derived_solution_wcs(_solution())
    assert not any(item.accepted for item in unanchored.values())
    assert "not anchored" in (unanchored[0].reason or "")
    assert "not placed" in (unanchored[2].reason or "")

    solution = _anchored(_solution())
    derived = derived_solution_wcs(solution)
    assert [item.accepted for item in derived.values()] == [True, True, False]
    cameras = solution.render_cameras(0)
    for index in (0, 1):
        header = derived[index].header
        assert header is not None
        assert _pixel_errors(cameras[index], WCS(header)).max() < 0.06


# A data-less .wcs file has NAXIS = 0, as astrometry.net writes it.
@pytest.mark.filterwarnings("ignore:The WCS transformation has more axes")
def test_cli_exports_sidecars_that_reload_against_their_sources(tmp_path: Path) -> None:
    panels = []
    for index in range(3):
        path = tmp_path / f"panel-{index + 1}.fits"
        fits.PrimaryHDU(np.full((LENS.height, LENS.width), index, np.float32)).writeto(path)
        panels.append(ProjectPanel(FileReference.capture(path)))
    project = MosaicProject(tuple(panels))
    solution = _anchored(_solution(project.alignment_sources_key()))
    manifest = tmp_path / "aligned.astromosaic"
    save_project(manifest, replace(project, alignment=solution))

    output = tmp_path / "wcs"
    assert main(["project", "export-wcs", str(manifest), "-o", str(output), "--json"]) == 0
    assert sorted(item.name for item in output.iterdir()) == [
        "01-panel-1.wcs",
        "01-panel-1.wcs.json",
        "02-panel-2.wcs",
        "02-panel-2.wcs.json",
    ]
    record = json.loads((output / "02-panel-2.wcs.json").read_text(encoding="utf-8"))
    assert record["stage"] == "camera-model" and record["quality"]["model"].startswith("TAN-SIP")
    with open_panel(panels[1].source.path) as source:
        geometry, detail = load_solution(output / "02-panel-2.wcs.json", source)
    assert detail == "camera-model WCS sidecar"
    camera = solution.render_cameras(0)[1]
    assert _pixel_errors(camera, geometry.wcs).max() < 0.06
    with fits.open(output / "02-panel-2.wcs") as hdus:
        plain = hdus[0].header
    assert plain["NAXIS"] == 0 and plain["IMAGEW"] == LENS.width
    assert _pixel_errors(camera, WCS(plain, naxis=2)).max() < 0.06

    # A second export refuses to reuse the folder; a project without alignment is an error.
    assert main(["project", "export-wcs", str(manifest), "-o", str(output)]) == 1
    bare = tmp_path / "bare.astromosaic"
    save_project(bare, project)
    assert main(["project", "export-wcs", str(bare), "-o", str(tmp_path / "none")]) == 1
    assert not (tmp_path / "none").exists()
