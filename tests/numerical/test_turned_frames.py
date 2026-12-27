"""Landscape and portrait frames of one lens link, adjust and render as one lens group."""

from __future__ import annotations

import json
from contextlib import nullcontext
from dataclasses import replace
from math import ceil
from pathlib import Path

import numpy as np
import pytest
import test_place_panels as placing
from astropy.coordinates import SkyCoord
from astropy.io import fits
from astropy.wcs.utils import fit_wcs_from_points
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation
from test_alignment_solution import _component

from astromosaic.alignment import anchor_solve
from astromosaic.alignment.anchor_solve import AstapCrops, collect_anchors
from astromosaic.alignment.anchors import central_crop, rotation_angle_deg
from astromosaic.alignment.catalog_match import catalog_adjust_frame
from astromosaic.alignment.control_points import make_pair
from astromosaic.alignment.features import COVERAGE_CELL, StarList, load_star_list
from astromosaic.alignment.graph import (
    PanelFeatures,
    PanelGraph,
    graph_components,
    graph_report,
    link_panels,
    turn_minority,
)
from astromosaic.alignment.place_panels import place_unplaced_panels
from astromosaic.alignment.solution import (
    AlignmentSolution,
    PanelPlacement,
    SolvedFrame,
    solution_from_adjustment,
)
from astromosaic.alignment.turns import turn_points, turned_camera, turned_lens, turned_stars
from astromosaic.astrometry.hints import PanelOptics
from astromosaic.astrometry.star_catalog import StarCatalog, catalog_query
from astromosaic.cli import main
from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.geometry import PanelGeometry, read_panel_geometry
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.pipeline.alignment import AlignOptions, adjust_graph, align_project
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    _verified_ground_inputs,
    load_project,
    save_project,
)

FloatArray = NDArray[np.float64]
# The key of `_component()` before turns existed; projects without turns must keep it.
KEY_BEFORE = "82526c73be6cd2881373e00ae5aa0803928ec56c35600f81a97ef89f7ca9179e"
SENSOR = LensIntrinsics(1200, 800, 1000.0)  # the true lens of the synthetic frames


def _rotvec(rotation: Rotation) -> tuple[float, float, float]:
    x, y, z = rotation.as_rotvec()
    return float(x), float(y), float(z)


def _sky(count: int, seed: int = 12) -> tuple[FloatArray, FloatArray]:
    rng = np.random.default_rng(seed)
    stars = rng.normal(size=(count, 3))
    stars /= np.linalg.norm(stars, axis=1, keepdims=True)
    return stars, 400 * rng.pareto(1.3, count) + 200


def _frame_stars(
    lens: LensIntrinsics, rotation: Rotation, sky: FloatArray, flux: FloatArray, file_turns: int
) -> StarList:
    """The stars of a sensor image that was saved after ``file_turns`` quarter turns."""
    x, y, seen = lens.rays_to_pixels(rotation.inv().apply(sky))
    keep = seen & (x > 5) & (y > 5) & (x < lens.width - 6) & (y < lens.height - 6)
    x, y = x[keep], y[keep]
    count = x.size
    cover = np.ones(
        (ceil(lens.height / COVERAGE_CELL), ceil(lens.width / COVERAGE_CELL)), dtype=bool
    )
    stars = StarList(
        lens.width, lens.height, x, y, flux[keep], flux[keep],
        np.full(count, 2.5), np.ones(count), cover, lens.width * lens.height,
    )  # fmt: skip
    return turned_stars(stars, file_turns)


@pytest.mark.parametrize("mirrored", [False, True])
@pytest.mark.parametrize("turns", [1, 2, 3])
def test_turned_camera_sees_the_same_sky(turns: int, mirrored: bool) -> None:
    lens = LensIntrinsics(4040, 6064, 8300.0, k1=0.02, cx=12.0, cy=-7.0)
    camera = PanelCamera(lens, (0.1, -0.4, 0.2), mirrored)
    width, height = (4040, 6064) if turns == 2 else (6064, 4040)
    x, y = np.array([0.0, width - 9.0, 300.0]), np.array([0.0, 100.0, height - 1.0])
    original = turned_camera(camera, turns)
    assert (original.intrinsics.width, original.intrinsics.height) == (width, height)
    expected, _ = camera.pixels_to_vectors(*turn_points(x, y, width, height, turns))
    np.testing.assert_allclose(original.pixels_to_vectors(x, y)[0], expected, atol=1e-12)


@pytest.mark.parametrize("turns", [0, 1, 2, 3])
def test_points_and_stars_turn_like_the_image(turns: int) -> None:
    image = np.zeros((64, 96), dtype=bool)
    image[10, 70] = True
    x, y = turn_points(np.array([70.0]), np.array([10.0]), 96, 64, turns)
    assert np.argwhere(np.rot90(image, turns)).tolist() == [[int(y[0]), int(x[0])]]

    cover = np.array([[True, False, True], [True, True, True]])
    one = np.ones(1)
    stars = StarList(96, 64, np.array([70.0]), np.array([10.0]), one, one, one, one, cover, 5000)
    turned = turned_stars(stars, turns)
    assert (turned.height, turned.width) == np.rot90(image, turns).shape
    assert (turned.x[0], turned.y[0]) == (x[0], y[0])
    np.testing.assert_array_equal(turned.coverage, np.rot90(cover, turns))
    assert turned.valid_pixels == stars.valid_pixels
    back = turned_stars(turned, -turns)
    assert (back.width, back.height, back.x[0], back.y[0]) == (96, 64, 70.0, 10.0)


def _panel(index: int, lens: LensIntrinsics) -> PanelFeatures:
    stars, flux = _sky(500)
    return PanelFeatures(
        index, "detected", _frame_stars(lens, Rotation.identity(), stars, flux, 0), lens
    )


def test_the_majority_leads_and_a_tie_goes_to_the_lowest_panel() -> None:
    wide, tall = SENSOR, replace(SENSOR, width=800, height=1200)

    def turned(lenses: list[LensIntrinsics], names: dict[int, str] | None = None) -> list[bool]:
        items = [_panel(index, lens) for index, lens in enumerate(lenses)]
        return [item.turns != 0 for item in turn_minority(items, names)]

    assert turned([wide, tall, tall]) == [True, False, False]
    assert turned([tall, wide]) == [False, True]
    assert turned([wide, tall]) == [False, True]
    assert turned([wide, wide]) == [False, False]
    # Another focal length is another lens; a shared name overrides that, a different one splits.
    other = replace(tall, focal_px=1500.0)
    assert turned([wide, wide, other]) == [False, False, False]
    assert turned([wide, wide, other], {0: "a", 1: "a", 2: "a"}) == [False, False, True]
    assert turned([wide, wide, tall], {2: "b"}) == [False, False, False]


@pytest.mark.parametrize("sensor_turns", [1, 3])
def test_a_decentered_lens_shows_which_way_the_camera_was_turned(sensor_turns: int) -> None:
    lens = LensIntrinsics(1200, 800, 1000.0, k1=-0.08, k2=0.02, cx=25.0, cy=-18.0)
    sky, flux = _sky(9_000)
    poses = [
        Rotation.from_euler("yxz", angles, degrees=True)
        for angles in ((0, 0, 0), (14, 4, 1), (7, -9, 90), (-6, 6, 91))
    ]
    features = []
    for index, pose in enumerate(poses):
        portrait = index >= 2
        found = _frame_stars(lens, pose, sky, flux, 4 - sensor_turns if portrait else 0)
        given = LensIntrinsics(found.width, found.height, 1000.0)
        features.append(PanelFeatures(index, "detected", found, given))
    turned = turn_minority(features)
    links, skipped, lenses = link_panels(turned, JobContext())
    graph = PanelGraph(tuple(turned), tuple(links), graph_components(links), 0, 0, skipped, lenses)
    graph, components = adjust_graph(graph)

    assert [item.turns for item in graph.panels] == [0, 0, sensor_turns, sensor_turns]
    (component,) = components
    assert component.p50_px < 0.05
    assert component.lens.cx == pytest.approx(25.0, abs=1.0)
    assert component.lens.cy == pytest.approx(-18.0, abs=1.0)
    for item in graph.panels:
        assert item.stars is not None
        rays, _ = component.lens.pixels_to_rays(item.stars.x, item.stars.y)
        # The stars, the poses and the links of the graph describe the same orientation.
        reference = poses[component.reference].inv() * poses[item.index]
        error = Rotation.from_matrix(component.poses[item.index]).inv() * reference
        assert np.degrees(error.magnitude()) < 0.05
        assert np.isfinite(rays).all()
    for link in graph.links:
        if link.accepted:
            assert link.rotation_vector is not None
            between = poses[link.right].inv() * poses[link.left]
            error = between * Rotation.from_rotvec(link.rotation_vector).inv()
            # The links know no decentering; a wrong direction would be half a turn off.
            assert np.degrees(error.magnitude()) < 5


POSES = (
    Rotation.identity(),
    Rotation.from_euler("y", 20.0, degrees=True),
    Rotation.from_euler("yxz", [10.0, 8.0, 88.0], degrees=True),
)


def _write(
    path: Path, rotation: Rotation, sky: FloatArray, flux: FloatArray, seed: int, file_turns: int
) -> None:
    x, y, seen = SENSOR.rays_to_pixels(rotation.inv().apply(sky))
    inside = seen & (x > 10) & (y > 10) & (x < SENSOR.width - 11) & (y < SENSOR.height - 11)
    image = np.random.default_rng(seed).normal(100.0, 2.0, (SENSOR.height, SENSOR.width))
    yy, xx = np.mgrid[-6:7, -6:7]
    for sx, sy, f in zip(x[inside], y[inside], flux[inside], strict=True):
        column, row = int(sx), int(sy)
        spot = np.exp(-((xx + column - sx) ** 2 + (yy + row - sy) ** 2) / (2 * 1.3**2))
        image[row - 6 : row + 7, column - 6 : column + 7] += f / 10.6 * spot
    fits.writeto(path, np.rot90(image, file_turns).astype(np.float32), overwrite=True)


@pytest.fixture(scope="module")
def mixed(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    """Two landscape files and a portrait file of the same lens."""
    folder = tmp_path_factory.mktemp("mixed")
    sky, flux = _sky(6_000)
    panels = []
    for index, pose in enumerate(POSES):
        path = folder / f"p{index}.fits"
        _write(path, pose, sky, flux, index, 1 if index == 2 else 0)
        optics = PanelOptics(focal_length_mm=5.0, pixel_size_x_um=5.0, pixel_size_y_um=5.0)
        panels.append(ProjectPanel(FileReference.capture(path), optics=optics))
    return MosaicProject(tuple(panels))


def _align(project: MosaicProject) -> tuple[AlignmentSolution, PanelGraph]:
    result = align_project(project, AlignOptions(anchors=False), 1024**3, JobContext())
    assert result.solution is not None
    return result.solution, result.graph


def test_mixed_orientations_form_one_group(mixed: MosaicProject, tmp_path: Path) -> None:
    solution, graph = _align(mixed)
    assert all(panel.status != "unplaced" for panel in solution.panels)
    assert [panel.turns for panel in solution.panels[:2]] == [0, 0]
    assert solution.panels[2].turns in (1, 3)
    rows = graph_report(graph)["panels"]
    assert isinstance(rows, list)
    assert ["turns" in row for row in rows] == [False, False, True]

    # The cameras describe the pixels of the files, also of the turned one.
    sky, _ = _sky(6_000)
    height, width = 1200, 800
    camera = solution.camera(2)
    assert camera is not None
    assert (camera.intrinsics.width, camera.intrinsics.height) == (width, height)
    seen = []
    for index, pose in enumerate(POSES):
        x, y, inside = SENSOR.rays_to_pixels(pose.inv().apply(sky))
        inside &= (x > 0) & (y > 0) & (x < SENSOR.width - 1) & (y < SENSOR.height - 1)
        if index == 2:
            x, y = turn_points(x, y, SENSOR.width, SENSOR.height, 1)
        panel_camera = solution.camera(index)
        assert panel_camera is not None
        vectors, valid = panel_camera.pixels_to_vectors(x, y)
        seen.append((vectors, valid & inside))
    for left, right in ((0, 1), (0, 2), (1, 2)):
        both = seen[left][1] & seen[right][1]
        assert np.count_nonzero(both) > 20
        apart = np.linalg.norm(seen[left][0][both] - seen[right][0][both], axis=1)
        assert np.median(apart) * SENSOR.focal_px < 0.3

    manifest = tmp_path / "mixed.astromosaic"
    saved = replace(mixed, alignment=solution)
    save_project(manifest, saved)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert data["version"] == 26 and data["alignment"]["format"] == 4
    loaded = load_project(manifest)
    assert loaded.current_alignment() == solution
    data["version"] = 25
    manifest.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="version 26"):
        load_project(manifest)


def test_control_points_stay_in_the_pixels_of_the_files(mixed: MosaicProject) -> None:
    sky, flux = _sky(6_000)
    pixels = []
    for index in (0, 2):
        x, y, seen = SENSOR.rays_to_pixels(POSES[index].inv().apply(sky))
        seen &= (x > 40) & (y > 40) & (x < SENSOR.width - 40) & (y < SENSOR.height - 40)
        if index == 2:
            x, y = turn_points(x, y, SENSOR.width, SENSOR.height, 1)
        pixels.append((x, y, seen))
    both = np.flatnonzero(pixels[0][2] & pixels[1][2])
    # Unrelated stars hide the shared ones, so the automatic match fails and the points decide.
    chosen = both[np.argsort(-flux[both])][:26]
    features = []
    for index, (x, y, _) in zip((0, 2), pixels, strict=True):
        width, height = (800, 1200) if index == 2 else (1200, 800)
        rng = np.random.default_rng(index)
        extra = 150
        one = np.ones(chosen.size + extra)
        cover = np.ones((ceil(height / COVERAGE_CELL), ceil(width / COVERAGE_CELL)), dtype=bool)
        stars = StarList(
            width,
            height,
            np.r_[x[chosen], rng.uniform(0, width, extra)],
            np.r_[y[chosen], rng.uniform(0, height, extra)],
            rng.random(one.size),
            one,
            one,
            one,
            cover,
            width * height,
        )
        features.append(
            PanelFeatures(index, "detected", stars, LensIntrinsics(width, height, 1000.0))
        )
    picks = chosen[[0, 5, 10, 15]]
    points = [
        (float(pixels[0][0][i]), float(pixels[0][1][i]), float(pixels[1][0][i]), float(pixels[1][1][i]))
        for i in picks
    ]  # fmt: skip
    links, _, _ = link_panels(
        turn_minority(features), JobContext(), control_pairs=[make_pair("sky", 0, 2, points)]
    )
    assert [link.reason for link in links] == ["manual"], links[0].reason


def test_one_orientation_keeps_its_solution() -> None:
    solution = solution_from_adjustment(3, [_component()], "0" * 64, "0.1")
    encoded = solution.to_json()
    assert encoded["format"] == 3 and "turns" not in json.dumps(encoded)
    assert solution.geometry_key() == KEY_BEFORE


def test_a_turn_is_part_of_the_geometry() -> None:
    plain = solution_from_adjustment(3, [_component()], "0" * 64, "0.1")
    turned = solution_from_adjustment(3, [_component()], "0" * 64, "0.1", turns={1: 1, 2: 3})
    assert turned.geometry_key() != plain.geometry_key()
    # An unplaced panel has no turn, so it does not raise the format.
    assert [panel.turns for panel in turned.panels] == [0, 1, 0]
    data = json.loads(json.dumps(turned.to_json()))
    assert AlignmentSolution.from_json(data, 3) == turned
    data["panels"][1]["turns"] = 4
    with pytest.raises(ValueError, match="turn"):
        AlignmentSolution.from_json(data, 3)


@pytest.mark.parametrize("by_sidecar", [False, True])
def test_an_unlinked_turned_panel_joins_its_frame(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray], by_sidecar: bool
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    stars = placing._panel_stars(vectors, magnitudes)
    portrait = turned_stars(stars[2], 1)
    features = [PanelFeatures(index, "detected", stars[index], placing.LENS) for index in (0, 1)]
    tall = turned_lens(placing.LENS, 3)
    features = turn_minority([*features, PanelFeatures(2, "detected", portrait, tall)])
    graph = PanelGraph(
        tuple(features), (), (), 0.0, 0.0, 0, {index: placing.LENS for index in range(3)}
    )
    truth = turned_camera(PanelCamera(placing.LENS, placing._rotvec(placing.POSES[2])), 3)
    sidecars = {}
    if by_sidecar:
        sidecars[2] = _portrait_sidecar(truth)
    placed, run = place_unplaced_panels(
        placing._anchored_solution(),
        graph,
        sidecars=sidecars,
        catalog=None if by_sidecar else catalog,
    )
    assert run.placed == [2]
    assert placed.panels[2].turns == features[2].turns != 0
    x, y = np.array([10.0, 2000.0, 3900.0]), np.array([50.0, 3000.0, 5900.0])
    camera = placed.camera(2)
    assert camera is not None
    apart = camera.pixels_to_vectors(x, y)[0] - truth.pixels_to_vectors(x, y)[0]
    assert np.abs(apart).max() * placing.LENS.focal_px < 3

    found = {item.index: item.stars for item in features if item.stars is not None}
    result = catalog_adjust_frame(placed, 0, [], found, catalog_query(catalog))
    assert result is not None
    verified = [item.panel for item in result.matches if item.accepted]
    assert 2 in verified
    adjusted = placed.with_catalog_adjustment(0, result.component, verified)
    assert adjusted.panels[2].turns == placed.panels[2].turns


def _portrait_sidecar(camera: PanelCamera) -> PanelGeometry:
    window = central_crop(camera.intrinsics)
    x, y = np.meshgrid(
        np.linspace(window.x, window.x + window.width - 1, 12),
        np.linspace(window.y, window.y + window.height - 1, 12),
    )
    rays, _ = camera.pixels_to_vectors(x.ravel(), y.ravel())
    sky = rays @ placing.TRUTH.T
    ra, dec = np.degrees(np.arctan2(sky[:, 1], sky[:, 0])) % 360, np.degrees(np.arcsin(sky[:, 2]))
    wcs = fit_wcs_from_points((x.ravel(), y.ravel()), SkyCoord(ra, dec, unit="deg"))
    return read_panel_geometry(wcs.to_header(), camera.intrinsics.width, camera.intrinsics.height)


synthetic_catalog = placing.synthetic_catalog


def _crop_geometry(camera: PanelCamera) -> PanelGeometry:
    """A solve of the panel's central crop in crop pixels, as ASTAP reports it."""
    window = central_crop(camera.intrinsics)
    x, y = np.meshgrid(np.linspace(0, window.width - 1, 12), np.linspace(0, window.height - 1, 12))
    px, py = x.ravel(), y.ravel()
    sky = camera.pixels_to_vectors(px + window.x, py + window.y)[0] @ placing.TRUTH.T
    ra, dec = np.degrees(np.arctan2(sky[:, 1], sky[:, 0])) % 360, np.degrees(np.arcsin(sky[:, 2]))
    wcs = fit_wcs_from_points((px, py), SkyCoord(ra, dec, unit="deg"))
    return read_panel_geometry(wcs.to_header(), window.width, window.height)


@pytest.mark.parametrize("method", ["wcs-sidecar", "wide-pattern", "blind"])
def test_a_turned_panel_anchors_its_frame(
    synthetic_catalog: tuple[Path, StarCatalog, FloatArray, FloatArray],
    method: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, catalog, vectors, magnitudes = synthetic_catalog
    frame = SolvedFrame(0, "unanchored", placing.LENS, (), 0, 0, None, None)
    panel = PanelPlacement("unanchored", 0, placing._rotvec(placing.POSES[1]), turns=1)
    solution = AlignmentSolution("0" * 64, (frame,), (panel,), "0.1")
    camera = solution.camera(0)
    assert camera is not None
    stars = placing._panel_stars(vectors, magnitudes)[1]
    if method == "wcs-sidecar":
        run = collect_anchors(solution, {0: _portrait_sidecar(camera)}, context=JobContext())
    elif method == "wide-pattern":
        run = collect_anchors(solution, {}, stars={0: stars}, catalog=catalog, context=JobContext())
    else:
        # Only stars in the crop as the group sees it: the window of the file would count none.
        ours, files = central_crop(placing.LENS), central_crop(camera.intrinsics)
        rng = np.random.default_rng(3)
        x = rng.uniform(ours.x, ours.x + ours.width, 400)
        y = rng.uniform(ours.y, ours.y + ours.height, 400)
        apart = (x < files.x) | (x >= files.x + files.width) | (y < files.y)
        x, y = x[apart], y[apart]
        assert x.size > 100
        one = np.ones(x.size)
        chosen = replace(stars, x=x, y=y, flux=one, peak=one, fwhm=one, elongation=one)

        def solve_crop(
            source: object, window: Region, seen: PanelCamera, *_: object
        ) -> PanelGeometry:
            assert (window, seen) == (files, camera)
            return _crop_geometry(camera)

        monkeypatch.setattr(anchor_solve, "check_astap_setup", lambda *_: object())
        monkeypatch.setattr(anchor_solve, "_solve_crop", solve_crop)
        run = collect_anchors(
            solution,
            {},
            open_source=lambda index: nullcontext(index),  # type: ignore[arg-type]
            stars={0: chosen},
            astap=AstapCrops(Path("astap"), Path("catalog")),
            context=JobContext(),
        )
    assert [(item.method, item.outcome) for item in run.attempts] == [(method, "candidate")]
    (candidate,) = run.anchoring[0].checks
    assert candidate.panel == 0
    rotation = run.anchoring[0].rotation
    assert rotation is not None
    assert rotation_angle_deg(rotation, placing.TRUTH) < 0.05


def test_saved_stars_are_in_the_pixels_of_the_files(mixed: MosaicProject, tmp_path: Path) -> None:
    manifest, folder = tmp_path / "mixed.astromosaic", tmp_path / "stars"
    save_project(manifest, mixed)
    assert main(["align", str(manifest), "--no-anchors", "--save-stars", str(folder)]) == 0
    stars = load_star_list(folder / "panel-3.npz")
    assert (stars.width, stars.height) == (800, 1200)
    with fits.open(mixed.panels[2].source.path) as hdus:
        image = np.asarray(hdus[0].data)
    # Every saved star lies on a peak of the file.
    peaks = image[np.rint(stars.y).astype(int), np.rint(stars.x).astype(int)]
    assert len(stars) > 50 and np.percentile(peaks, 5) > 110


def test_ground_panels_take_the_lens_of_their_own_orientation(tmp_path: Path) -> None:
    from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution

    lens = LensIntrinsics(480, 320, 500.0, cx=6.0, cy=-4.0)
    panels = []
    for index, turned in enumerate((False, False, True)):
        size = (320, 480) if turned else (480, 320)
        path = tmp_path / f"p{index}.fits"
        fits.writeto(path, np.ones(size[::-1], dtype=np.float32))
        columns, rows = bounded_grid(size, MASK_EDGE)
        labels = np.full((rows, columns), SKY, dtype=np.uint8)
        labels[rows // 2 :] = FOREGROUND
        panel = replace(
            ProjectPanel(FileReference.capture(path)),
            source_mask=SourceMask(size, labels.tobytes()),
            mask_state="edited",
        )
        panels.append(panel.with_role("sky-ground" if turned else "sky"))
    project = MosaicProject(tuple(panels), workflow="sky-ground", assume_surface_brightness=True)
    frame = SolvedFrame(0, "unanchored", lens, (), 0, 0, None, None)
    placements = tuple(
        PanelPlacement("unanchored", 0, (0.0, 0.1 * index, 0.0), turns=3 if index == 2 else 0)
        for index in range(3)
    )
    alignment = AlignmentSolution(project.alignment_sources_key(), (frame,), placements, "0")
    project = replace(project, alignment=alignment)
    camera = alignment.camera(2)
    assert camera is not None
    ground = GroundSolution(
        project.ground_sources_key(),
        (
            GroundPlacement("unplaced", reason="sky panel"),
            GroundPlacement("unplaced", reason="sky panel"),
            GroundPlacement("placed", 0, camera.rotation_vector, 30),
        ),
        (),
        None,
        "test",
    )
    project = replace(project, ground_solution=ground)
    prepared = _verified_ground_inputs(project, JobContext(), project.sky_indices())
    assert prepared is not None
    used = prepared.inputs["cameras"][0].camera
    assert used.intrinsics == camera.intrinsics
    assert (used.intrinsics.width, used.intrinsics.height) == (320, 480)
