"""Ground alignment entry point on synthetic panels of one viewpoint with known rotations."""

import copy
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from numpy.typing import NDArray
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial.transform import Rotation

from astromosaic.alignment.anchors import AnchorCheck
from astromosaic.alignment.ground_links import candidate_pairs, match_ground_pair
from astromosaic.alignment.ground_solution import GroundPlacement, GroundSolution
from astromosaic.alignment.links import PairLink
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement, SolvedFrame
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.masks import FOREGROUND, MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.geometry.camera import LensIntrinsics
from astromosaic.pipeline import ground_align
from astromosaic.pipeline.ground_align import GroundAlignResult, align_ground
from astromosaic.pipeline.ground_stitch_features import (
    GroundFeatures,
    GroundPoints,
    detect_ground_points,
)
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    save_project,
)

pytest.importorskip("cv2")

LENS = LensIntrinsics(480, 320, 500.0)
SIZE = (LENS.width, LENS.height)
BUDGET = 256 * 1024**2
YAWS = (0.0, 12.0, 24.0)

FloatArray = NDArray[np.float64]


def _world() -> NDArray[np.float32]:
    """A two-scale random texture over a wide rectilinear 'world' view."""
    rng = np.random.default_rng(5)
    fine = gaussian_filter(rng.random((1400, 2400)), 1.5)
    coarse = gaussian_filter(rng.random((1400, 2400)), 8.0)
    texture = (fine - fine.min()) / np.ptp(fine) + 2 * (coarse - coarse.min()) / np.ptp(coarse)
    result: NDArray[np.float32] = texture.astype(np.float32)
    return result


_WORLD_LENS = LensIntrinsics(2400, 1400, 1000.0)


def _rotation(yaw_deg: float) -> FloatArray:
    """Camera-to-world rotation of a horizontal pan with a slight tilt."""
    angles = [np.radians(yaw_deg - 12.0), np.radians(0.5 * yaw_deg / 12.0)]
    matrix: FloatArray = Rotation.from_euler("yx", angles).as_matrix()
    return matrix


def _render(world: NDArray[np.float32], rotation: FloatArray) -> NDArray[np.float32]:
    y, x = np.mgrid[0 : LENS.height, 0 : LENS.width].astype(np.float64)
    rays, valid = LENS.pixels_to_rays(x.ravel(), y.ravel())
    wx, wy, mapped = _WORLD_LENS.rays_to_pixels(rays @ rotation.T)
    assert valid.all() and mapped.all()
    sampled = map_coordinates(world, [wy, wx], order=1, mode="nearest")
    image: NDArray[np.float32] = sampled.reshape(LENS.height, LENS.width).astype(np.float32)
    return image


def _ground_mask(sky_rows: int = 0) -> SourceMask:
    width, height = bounded_grid(SIZE, MASK_EDGE)
    labels = np.full((height, width), FOREGROUND, dtype=np.uint8)
    labels[:sky_rows] = SKY
    return SourceMask(SIZE, labels.tobytes())


def _write(path: Path, image: NDArray[np.float32]) -> ProjectPanel:
    fits.writeto(path, image, overwrite=True)
    return ProjectPanel(FileReference.capture(path))


def _rotvec(matrix: FloatArray) -> tuple[float, float, float]:
    values = Rotation.from_matrix(matrix).as_rotvec()
    return float(values[0]), float(values[1]), float(values[2])


def _aligned(project: MosaicProject, placed: dict[int, FloatArray]) -> MosaicProject:
    """The project with an unanchored sky alignment placing ``placed`` panels in one frame."""
    reference = min(placed)
    frame = SolvedFrame(reference, "unanchored", LENS, (), 0, 0, None, None)
    panels = tuple(
        PanelPlacement("unanchored", 0, _rotvec(placed[i]))
        if i in placed
        else PanelPlacement("unplaced")
        for i in range(len(project.panels))
    )
    solution = AlignmentSolution(project.alignment_sources_key(), (frame,), panels, "0.0.0")
    return replace(project, alignment=solution)


def _project(tmp_path: Path) -> tuple[MosaicProject, list[FloatArray]]:
    """A sky panel and three ground panels; the sky alignment places panels 0 to 2."""
    world = _world()
    truth = [_rotation(yaw) for yaw in YAWS]
    mask = _ground_mask(sky_rows=20)
    sky = _write(tmp_path / "sky.fits", _render(world, truth[0])).with_role("sky")
    ground = [
        replace(
            _write(tmp_path / f"ground{i}.fits", _render(world, rotation)),
            source_mask=mask,
            mask_state="edited",
        )
        for i, rotation in enumerate(truth)
    ]
    panels = (
        sky,
        ground[0].with_role("sky-ground"),
        ground[1].with_role("sky-ground"),
        ground[2].with_role("ground"),
    )
    project = MosaicProject(panels, workflow="sky-ground")
    # The sky placed the sky panel and the two Sky + Ground panels; the Ground panel has none.
    project = _aligned(project, {0: truth[0], 1: truth[0], 2: truth[1]})
    return project, truth


def _relative_deg(first: FloatArray, second: FloatArray) -> float:
    return float(np.degrees(Rotation.from_matrix(first.T @ second).magnitude()))


def test_ground_align_places_all_panels(tmp_path: Path) -> None:
    project, truth = _project(tmp_path)
    result = align_ground(project, BUDGET, JobContext())

    assert isinstance(result, GroundAlignResult)
    panels = result.solution.panels
    assert [panel.status for panel in panels] == ["unplaced", "placed", "placed", "placed"]
    assert panels[0].reason == "sky panel"
    assert {panels[i].group for i in (1, 2, 3)} == {0}
    poses = {i: Rotation.from_rotvec(panels[i].rotation_vector).as_matrix() for i in (1, 2, 3)}
    # Relative rotations between panels match the truth (the group gauge is free).
    for a, b in ((1, 2), (1, 3), (2, 3)):
        solved = poses[a].T @ poses[b]
        expected = truth[a - 1].T @ truth[b - 1]
        assert _relative_deg(solved, expected) < 0.02
    assert result.solution.held_out_p95_px is not None
    assert result.solution.held_out_p95_px < 1.5

    report = result.report
    assert set(report) == {"panels", "links", "groups", "held_out_p95_px", "seconds"}
    rows = report["panels"]
    assert isinstance(rows, list)
    assert [row["panel"] for row in rows] == [1, 2, 3, 4]
    assert report["groups"] == [[2, 3, 4]]
    assert [row["group"] for row in rows] == [None, 1, 1, 1]
    links = report["links"]
    assert isinstance(links, list) and len(links) == 3
    assert {tuple(link["panels"]) for link in links} == {(2, 3), (2, 4), (3, 4)}
    assert all(link["held_out"] > 0 and link["inliers"] >= 12 for link in links)
    assert isinstance(report["seconds"], float)


def test_sky_alignment_is_unchanged(tmp_path: Path) -> None:
    project, _ = _project(tmp_path)
    snapshot = copy.deepcopy(project.alignment)
    result = align_ground(project, BUDGET, JobContext())

    assert project.alignment == snapshot
    assert project.ground_solution is None
    stored = replace(project, ground_solution=result.solution)
    assert stored.current_alignment() == snapshot
    assert stored.current_ground_solution() is result.solution


def test_requires_a_current_sky_alignment(tmp_path: Path) -> None:
    project, _ = _project(tmp_path)
    message = "Ground alignment needs a current sky alignment; align the sky first."
    with pytest.raises(ValueError, match=message):
        align_ground(replace(project, alignment=None), BUDGET, JobContext())

    # Reordering the panels makes the saved sky alignment stale.
    panels = project.panels
    stale = replace(project, panels=(panels[0], panels[2], panels[1], panels[3]))
    assert stale.alignment is not None and stale.current_alignment() is None
    with pytest.raises(ValueError, match=message):
        align_ground(stale, BUDGET, JobContext())


def test_no_ground_label_is_an_error(tmp_path: Path) -> None:
    project, _ = _project(tmp_path)
    sky_only = SourceMask(SIZE, bytes([SKY]) * len(_ground_mask().labels))
    panels = tuple(
        panel if panel.role == "sky" else replace(panel, source_mask=sky_only)
        for panel in project.panels
    )
    with pytest.raises(ValueError, match="ground label"):
        align_ground(replace(project, panels=panels), BUDGET, JobContext())


def test_progress_and_cancellation(tmp_path: Path) -> None:
    project, _ = _project(tmp_path)
    progress: list[tuple[int, int]] = []
    job = JobContext(
        is_cancelled=lambda: bool(progress),
        on_progress=lambda done, total: progress.append((done, total)),
    )
    with pytest.raises(MosaicCancelled):
        align_ground(project, BUDGET, job)
    assert progress == [(1, 6)]  # three panels to detect, three pairs to match
    assert project.ground_solution is None

    progress.clear()
    full = JobContext(on_progress=lambda done, total: progress.append((done, total)))
    align_ground(project, BUDGET, full)
    assert progress == [(n, 6) for n in range(1, 7)]


def test_excluded_panels_get_their_reasons_and_the_others_place(tmp_path: Path) -> None:
    project, _ = _project(tmp_path)
    world = _world()
    attached = tmp_path / "mask.fits"
    attached.write_bytes(b"mask placeholder")
    fits_only = replace(
        _write(tmp_path / "fits_only.fits", _render(world, _rotation(6.0))),
        sky_mask=FileReference.capture(attached),
    ).with_role("sky-ground")
    small = LensIntrinsics(240, 160, 250.0)
    other_size = replace(
        _write(tmp_path / "small.fits", np.zeros((small.height, small.width), np.float32)),
        source_mask=SourceMask(
            (small.width, small.height), bytes([FOREGROUND]) * (small.width * small.height)
        ),
        mask_state="edited",
    ).with_role("ground")
    gone_path = tmp_path / "gone.fits"
    gone = replace(
        _write(gone_path, _render(world, _rotation(18.0))),
        source_mask=_ground_mask(),
        mask_state="edited",
    ).with_role("ground")
    panels = (*project.panels, fits_only, other_size, gone)
    widened = MosaicProject(panels, workflow="sky-ground")
    assert project.alignment is not None
    placed = {
        i: Rotation.from_rotvec(project.alignment.panels[i].rotation_vector).as_matrix()
        for i in (0, 1, 2)
    }
    widened = _aligned(widened, placed)
    gone_path.unlink()

    result = align_ground(widened, BUDGET, JobContext())
    rows = result.solution.panels
    assert [row.status for row in rows[:4]] == ["unplaced", "placed", "placed", "placed"]
    assert rows[4].status == "unplaced" and "ground label" in (rows[4].reason or "")
    assert rows[5].status == "unplaced" and rows[5].reason == "no lens group"
    assert rows[6].status == "unplaced" and "gone.fits" in (rows[6].reason or "")
    report_rows = result.report["panels"]
    assert isinstance(report_rows, list)
    assert [row["reason"] for row in report_rows] == [row.reason for row in rows]


def _euler(axes: str, *degrees: float) -> FloatArray:
    matrix: FloatArray = Rotation.from_euler(axes, degrees, degrees=True).as_matrix()
    return matrix


def _sky_ground_project(
    tmp_path: Path, placements: list[tuple[int, FloatArray]], images: list[FloatArray]
) -> MosaicProject:
    """A sky panel and Sky + Ground panels placed by ``placements`` as (frame, rotation).

    Panel 0 is the sky panel; ``images`` gives the true rotation each panel is
    rendered with. Each frame's reference is its lowest panel.
    """
    world = _world()
    mask = _ground_mask(sky_rows=20)
    panels = [_write(tmp_path / "sky.fits", _render(world, images[0])).with_role("sky")]
    for i, rotation in enumerate(images[1:], start=1):
        panel = replace(
            _write(tmp_path / f"ground{i}.fits", _render(world, rotation)),
            source_mask=mask,
            mask_state="edited",
        )
        panels.append(panel.with_role("sky-ground"))
    project = MosaicProject(tuple(panels), workflow="sky-ground")
    frames = sorted({frame for frame, _ in placements})
    solved = tuple(
        SolvedFrame(
            min(i for i, (f, _) in enumerate(placements) if f == frame),
            "unanchored",
            LENS,
            (),
            0,
            0,
            None,
            None,
        )
        for frame in frames
    )
    rows = tuple(
        PanelPlacement("unanchored", frame, _rotvec(rotation)) for frame, rotation in placements
    )
    alignment = AlignmentSolution(project.alignment_sources_key(), solved, rows, "0.0.0")
    return replace(project, alignment=alignment)


def _record_pairs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, int]]:
    tried: list[tuple[int, int]] = []
    original = match_ground_pair

    def counting(
        left: GroundFeatures, right: GroundFeatures, *, lens: LensIntrinsics | None = None
    ) -> PairLink:
        tried.append((left.panel, right.panel))
        return original(left, right, lens=lens)

    monkeypatch.setattr(ground_align, "match_ground_pair", counting)
    return tried


def test_sky_rotations_decide_which_sky_ground_pairs_are_tried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Camera-to-frame rotations: panel 2 looks 90 degrees away from panel 1, and
    # panel 3 looks the same way as panel 1 rolled 90 degrees about the view axis.
    first = _euler("y", 90.0)
    away = np.eye(3)
    rolled = first @ _euler("z", 90.0)
    placements = [(0, first), (0, first), (0, away), (0, rolled)]
    images = [_rotation(0.0), _rotation(0.0), _rotation(12.0), _rotation(24.0)]
    project = _sky_ground_project(tmp_path, placements, images)
    tried = _record_pairs(monkeypatch)

    result = align_ground(project, BUDGET, JobContext())

    # Only the rolled pair overlaps (two thirds of the frame); 90 degrees apart is never tried.
    assert tried == [(1, 3)]
    pairs = {(link.left, link.right) for link in result.solution.links}
    assert (1, 2) not in pairs and (2, 3) not in pairs
    assert result.solution.panels[2].status == "unplaced"
    # Inverted matrices (frame to camera) would turn the roll into a 90-degree
    # tilt about the frame x axis and drop the pair, so this test catches them.
    roles = dict.fromkeys((1, 2, 3), "sky-ground")
    inverted = {1: first.T, 2: away.T, 3: rolled.T}
    assert candidate_pairs([1, 2, 3], roles, inverted, LENS) == []  # type: ignore[arg-type]


def test_panels_of_another_sky_frame_are_paired_with_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    truth = [_rotation(yaw) for yaw in YAWS]
    # Panel 2 sits in its own sky frame; its rotation there means nothing in frame 0.
    placements = [(0, truth[0]), (0, truth[0]), (1, _euler("y", 90.0)), (0, truth[2])]
    project = _sky_ground_project(tmp_path, placements, [truth[0], *truth])
    tried = _record_pairs(monkeypatch)

    result = align_ground(project, BUDGET, JobContext())

    assert sorted(tried) == [(1, 2), (1, 3), (2, 3)]
    panels = result.solution.panels
    assert [panel.status for panel in panels] == ["unplaced", "placed", "placed", "placed"]
    assert {panels[i].group for i in (1, 2, 3)} == {0}
    poses = {i: Rotation.from_rotvec(panels[i].rotation_vector).as_matrix() for i in (1, 2, 3)}
    for a, b in ((1, 2), (2, 3)):
        assert _relative_deg(poses[a].T @ poses[b], truth[a - 1].T @ truth[b - 1]) < 0.02


def _with_prior_solution(project: MosaicProject) -> MosaicProject:
    prior = GroundSolution(
        project.ground_sources_key(),
        tuple(GroundPlacement("unplaced", reason="earlier run") for _ in project.panels),
        (),
        None,
        "0.0.0",
    )
    return replace(project, ground_solution=prior)


def _files(root: Path) -> dict[Path, tuple[int, int]]:
    return {
        path: (path.stat().st_size, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }


def test_cancellation_inside_detection_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _with_prior_solution(_project(tmp_path)[0])
    before, prior, files = copy.deepcopy(project), project.ground_solution, _files(tmp_path)
    original = detect_ground_points
    calls: list[int] = []

    def cancelling(*args: object, **kwargs: object) -> GroundPoints:
        calls.append(1)
        if len(calls) == 2:
            raise MosaicCancelled("The job was cancelled.")
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(ground_align, "detect_ground_points", cancelling)
    with pytest.raises(MosaicCancelled):
        align_ground(project, BUDGET, JobContext())
    assert len(calls) == 2
    assert project.ground_solution is prior and project == before
    assert _files(tmp_path) == files


def test_cancellation_inside_the_pair_loop_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _with_prior_solution(_project(tmp_path)[0])
    before, prior, files = copy.deepcopy(project), project.ground_solution, _files(tmp_path)
    calls: list[int] = []

    def cancelling(*args: object, **kwargs: object) -> PairLink:
        calls.append(1)
        raise MosaicCancelled("The job was cancelled.")

    monkeypatch.setattr(ground_align, "match_ground_pair", cancelling)
    with pytest.raises(MosaicCancelled):
        align_ground(project, BUDGET, JobContext())
    assert calls == [1]
    assert project.ground_solution is prior and project == before
    assert _files(tmp_path) == files


def _with_ground(project: MosaicProject) -> MosaicProject:
    return replace(project, ground_solution=align_ground(project, BUDGET, JobContext()).solution)


def _with_frame(project: MosaicProject, **changes: object) -> MosaicProject:
    solution = project.alignment
    assert solution is not None
    frame = replace(solution.frames[0], **changes)  # type: ignore[arg-type]
    return replace(project, alignment=replace(solution, frames=(frame,)))


def test_another_sky_alignment_makes_the_ground_solution_stale(tmp_path: Path) -> None:
    project, _ = _project(tmp_path)
    project = _with_ground(project)
    alignment = project.alignment
    assert alignment is not None and project.current_ground_solution() is not None

    lens = replace(LENS, focal_px=LENS.focal_px * 1.001)
    assert _with_frame(project, lens=lens).current_ground_solution() is None
    linked = tuple(
        panel if panel.frame is None else replace(panel, status="linked")
        for panel in alignment.panels
    )
    frame = replace(
        alignment.frames[0],
        status="anchored",
        sky_rotation=(0.1, 0.0, 0.0),
        anchors=(AnchorCheck(0, "astap-crop", True, 0.5),),
    )
    anchored = replace(alignment, frames=(frame,), panels=linked)
    assert replace(project, alignment=anchored).current_ground_solution() is None
    turned = replace(alignment.panels[2], rotation_vector=(0.0, 0.2, 0.0))
    panels = (*alignment.panels[:2], turned, alignment.panels[3])
    moved = replace(project, alignment=replace(alignment, panels=panels))
    assert moved.current_ground_solution() is None
    assert replace(project, alignment=None).current_ground_solution() is None
    # Residuals and the application version describe the fit; they do not change the geometry.
    assert _with_frame(project, p50_px=0.2, p95_px=0.5).current_ground_solution() is not None
    newer = replace(project, alignment=replace(alignment, application_version="9.9.9"))
    assert newer.current_ground_solution() is not None


def test_saved_ground_solution_stays_bound_to_its_sky_alignment(tmp_path: Path) -> None:
    project, _ = _project(tmp_path)
    project = _with_ground(project)
    path = tmp_path / "bound.astromosaic"
    save_project(path, project)
    loaded = load_project(path)
    assert loaded.ground_solution == project.ground_solution
    assert loaded.current_ground_solution() is not None

    # A project saved before the key existed keeps its ground solution and is bound on load.
    data = json.loads(path.read_bytes())
    del data["ground_solution"]["alignment_key"]
    path.write_bytes(json.dumps(data).encode())
    legacy = load_project(path)
    assert legacy.current_ground_solution() == project.ground_solution
    lens = replace(LENS, focal_px=LENS.focal_px * 1.001)
    assert _with_frame(legacy, lens=lens).current_ground_solution() is None

    data["ground_solution"]["alignment_key"] = "bad"
    path.write_bytes(json.dumps(data).encode())
    with pytest.raises(ValueError):
        load_project(path)
