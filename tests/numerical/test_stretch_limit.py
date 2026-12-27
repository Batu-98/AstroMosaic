"""Numerical checks for Panini stretch, Auto Frame cropping, and manifest persistence."""

import json
from math import acosh, cos, degrees, radians, sin
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.core import Region
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.geometry.panini import PaniniPlane
from astromosaic.pipeline.framing import DEFAULT_STRETCH_LIMIT, fit_preview_grid
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.storage.project import MosaicProject, load_project, save_project


def _unit(ra_deg: float, dec_deg: float) -> NDArray[np.float64]:
    ra, dec = radians(ra_deg), radians(dec_deg)
    return np.array([cos(dec) * cos(ra), cos(dec) * sin(ra), sin(dec)], dtype=np.float64)


def _pan_head_camera(
    axis: NDArray[np.float64], azimuth: float, altitude: float
) -> CameraGeometry:
    u = np.cross(axis, (1.0, 0.0, 0.0))
    u /= np.linalg.norm(u)
    v = np.cross(axis, u)
    az, alt = radians(azimuth), radians(altitude)
    forward = cos(alt) * (cos(az) * u + sin(az) * v) + sin(alt) * axis
    right = np.cross(forward, axis)
    right /= np.linalg.norm(right)
    down = np.cross(forward, right)
    matrix = np.column_stack((right, down, forward))
    rotation = tuple(float(value) for value in Rotation.from_matrix(matrix).as_rotvec())
    intrinsics = LensIntrinsics(800, 600, 500.0)
    return CameraGeometry(PanelCamera(intrinsics, rotation), anchored=True)  # type: ignore[arg-type]


def _high_altitude_panels() -> list[tuple[Path, CameraGeometry, Region]]:
    zenith = _unit(75.0, 40.0)
    return [
        (
            Path(f"{row}-{azimuth}.fits"),
            _pan_head_camera(zenith, azimuth, altitude),
            Region(0, 0, 800, 600),
        )
        for row, altitude in enumerate((15.0, 50.0, 75.0))
        for azimuth in range(-120, 121, 30)
    ]


@pytest.mark.parametrize("distance", [0.5, 1.0, 2.0])
def test_panini_stretch_matches_finite_difference_jacobian(distance: float) -> None:
    plane = PaniniPlane(distance)
    center = plane.stretch(np.array([0.0]), np.array([0.0]))
    assert center[0] == pytest.approx(1.0, abs=1e-12)

    outside_x = np.array([np.inf, np.nan, 10.0]) if distance > 1.0 else np.array([np.inf, np.nan])
    outside = plane.stretch(outside_x, np.zeros_like(outside_x))
    assert np.all(np.isinf(outside))

    eps = 1e-6
    sample_points = [
        (0.0, 0.0),
        (0.4, 0.0),
        (-0.8, 0.3),
        (1.0, -0.6),
        (0.2, 0.8),
    ]
    for lon, lat in sample_points:
        if abs(lon) >= 0.9 * plane.max_longitude:
            continue
        x, y, valid = plane.forward(np.array([lon]), np.array([lat]))
        assert valid[0]
        dlon = eps / cos(lat)
        xe1, ye1, _ = plane.forward(np.array([lon + dlon]), np.array([lat]))
        xe0, ye0, _ = plane.forward(np.array([lon - dlon]), np.array([lat]))
        xn1, yn1, _ = plane.forward(np.array([lon]), np.array([lat + eps]))
        xn0, yn0, _ = plane.forward(np.array([lon]), np.array([lat - eps]))
        jacobian = np.array(
            [
                [(xe1[0] - xe0[0]) / (2 * eps), (xn1[0] - xn0[0]) / (2 * eps)],
                [(ye1[0] - ye0[0]) / (2 * eps), (yn1[0] - yn0[0]) / (2 * eps)],
            ],
            dtype=np.float64,
        )
        largest_sv = float(np.linalg.svd(jacobian, compute_uv=False)[0])
        assert plane.stretch(x, y)[0] == pytest.approx(largest_sv, rel=1e-6, abs=1e-6)


def test_auto_frame_stretch_limit_behavior() -> None:
    regions = _high_altitude_panels()

    mer_3 = fit_preview_grid(
        RenderSpec((0.0, 0.0), (64, 64), 600.0, 0.0, projection="MER", stretch_limit=3.0),
        regions,
        DEFAULT_JOB_CONTEXT,
    )
    mer_6 = fit_preview_grid(
        RenderSpec((0.0, 0.0), (64, 64), 600.0, 0.0, projection="MER", stretch_limit=6.0),
        regions,
        DEFAULT_JOB_CONTEXT,
    )
    mer_20 = fit_preview_grid(
        RenderSpec((0.0, 0.0), (64, 64), 600.0, 0.0, projection="MER", stretch_limit=20.0),
        regions,
        DEFAULT_JOB_CONTEXT,
    )
    assert mer_3.grid.size == mer_20.grid.size
    assert mer_3.grid.center == mer_20.grid.center

    y_limit = degrees(acosh(3.0)) * 3600.0 / mer_3.grid.scale_arcsec
    max_half_height = y_limit + 2.0 + 0.02 * (2.0 * y_limit)
    center_y = (mer_3.grid.size[1] - 1) / 2.0
    crop_3 = mer_3.suggested_crop
    assert abs(crop_3.y - center_y) <= max_half_height + 2.0
    assert abs(crop_3.y + crop_3.height - 1 - center_y) <= max_half_height + 2.0

    assert mer_6.suggested_crop.height >= mer_3.suggested_crop.height
    assert mer_20.suggested_crop.height >= mer_6.suggested_crop.height

    car_3 = fit_preview_grid(
        RenderSpec((0.0, 0.0), (64, 64), 600.0, 0.0, projection="CAR", stretch_limit=3.0),
        regions,
        DEFAULT_JOB_CONTEXT,
    )
    car_20 = fit_preview_grid(
        RenderSpec((0.0, 0.0), (64, 64), 600.0, 0.0, projection="CAR", stretch_limit=20.0),
        regions,
        DEFAULT_JOB_CONTEXT,
    )
    assert car_3.grid.size == car_20.grid.size
    assert car_3.grid.center == car_20.grid.center
    assert car_3.suggested_crop == car_20.suggested_crop

    panini_3 = fit_preview_grid(
        RenderSpec((0.0, 0.0), (64, 64), 600.0, 0.0, projection="PANINI", stretch_limit=3.0),
        regions,
        DEFAULT_JOB_CONTEXT,
    )
    panini_20 = fit_preview_grid(
        RenderSpec((0.0, 0.0), (64, 64), 600.0, 0.0, projection="PANINI", stretch_limit=20.0),
        regions,
        DEFAULT_JOB_CONTEXT,
    )
    assert panini_20.suggested_crop.contains(panini_3.suggested_crop)


def test_stretch_limit_manifest_and_validation(tmp_path: Path) -> None:
    custom_path = tmp_path / "custom.astromosaic"
    custom = MosaicProject(render=RenderSpec((0.0, 0.0), (100, 100), 10.0, stretch_limit=4.5))
    save_project(custom_path, custom)
    raw_custom = json.loads(custom_path.read_text(encoding="utf-8"))
    assert raw_custom["version"] == 24
    assert raw_custom["render"]["stretch_limit"] == 4.5
    assert load_project(custom_path).render.stretch_limit == 4.5

    default_path = tmp_path / "default.astromosaic"
    default = MosaicProject(
        render=RenderSpec((0.0, 0.0), (100, 100), 10.0, stretch_limit=DEFAULT_STRETCH_LIMIT)
    )
    save_project(default_path, default)
    raw_default = json.loads(default_path.read_text(encoding="utf-8"))
    assert "stretch_limit" not in raw_default["render"]

    v23_path = tmp_path / "v23.astromosaic"
    raw_custom["version"] = 23
    v23_path.write_text(json.dumps(raw_custom), encoding="utf-8")
    with pytest.raises(ValueError, match="requires project manifest version 24"):
        load_project(v23_path)

    with pytest.raises(ValueError, match="stretch limit"):
        RenderSpec((0.0, 0.0), (100, 100), 10.0, stretch_limit=1.4).output_region()
