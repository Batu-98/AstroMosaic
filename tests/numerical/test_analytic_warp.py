"""Float32 analytic viewer warp against the float64 camera-model renderer."""

from math import cos, radians, sin

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from astromosaic.geometry import TileSky
from astromosaic.geometry.analytic_warp import ViewFrame, analytic_source_pixels
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.pipeline.mosaic import RenderSpec

_LENSES = (
    LensIntrinsics(1200, 800, 900.0, "rectilinear", k1=-0.04, k2=0.01, cx=6.0, cy=-4.0),
    LensIntrinsics(1200, 800, 520.0, "equisolid", k1=0.02, cx=-3.0, cy=2.0),
)


def _camera(direction: tuple[float, float], twist: float, lens: LensIntrinsics) -> CameraGeometry:
    ra, dec = map(radians, direction)
    forward = np.array([cos(dec) * cos(ra), cos(dec) * sin(ra), sin(dec)])
    east = np.array([-sin(ra), cos(ra), 0.0])
    up = np.cross(forward, east)
    matrix = (
        np.column_stack((-east, -up, forward))
        @ Rotation.from_euler("z", twist, degrees=True).as_matrix()
    )
    rotation = tuple(float(value) for value in Rotation.from_matrix(matrix).as_rotvec())
    return CameraGeometry(PanelCamera(lens, rotation), anchored=True)  # type: ignore[arg-type]


@pytest.mark.parametrize("projection", ["TAN", "ZEA", "STG", "CAR", "CEA", "MER", "PANINI"])
@pytest.mark.parametrize("lens", _LENSES, ids=["rectilinear", "equisolid"])
def test_analytic_warp_matches_the_float64_renderer(projection: str, lens: LensIntrinsics) -> None:
    spec = RenderSpec(
        (130.0, 35.0),
        (1801, 1201),
        90.0,
        23.0,
        projection=projection,  # type: ignore[arg-type]
    )
    target = spec.output_geometry()
    frame = ViewFrame.from_geometry(target, projection, spec.scale_arcsec)
    worst, compared = 0.0, 0
    for direction, twist in (((130.0, 35.0), 10.0), ((150.0, 45.0), -30.0), ((112.0, 22.0), 75.0)):
        camera = _camera(direction, twist, lens)
        rows, columns = np.mgrid[0 : spec.size[1] : 7, 0 : spec.size[0] : 7].astype(np.float64)
        x, y = columns.ravel(), rows.ravel()
        ex, ey, ok = TileSky.from_pixels(target, x, y).in_panel(camera)
        ok &= (ex >= 0) & (ex <= lens.width - 1) & (ey >= 0) & (ey <= lens.height - 1)
        sx, sy, usable = analytic_source_pixels(frame, camera.camera, x, y)
        inside = (sx >= 0) & (sx <= lens.width - 1) & (sy >= 0) & (sy <= lens.height - 1)
        both = ok & usable & inside
        # Coverage agrees apart from samples within a hair of the detector edge.
        edge = np.minimum.reduce([ex, ey, lens.width - 1 - ex, lens.height - 1 - ey])
        assert not (ok & ~(usable & inside) & (edge > 0.05)).any()
        compared += int(both.sum())
        worst = max(worst, float(np.hypot(sx[both] - ex[both], sy[both] - ey[both]).max()))
    assert compared > 1000
    assert worst < 0.05
