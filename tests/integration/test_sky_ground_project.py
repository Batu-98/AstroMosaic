import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from scipy.ndimage import distance_transform_edt, gaussian_filter

from astromosaic.alignment.ground_solution import (
    GroundLinkStat,
    GroundPlacement,
    GroundSolution,
)
from astromosaic.alignment.solution import AlignmentSolution, PanelPlacement
from astromosaic.core.job import JobContext
from astromosaic.core.masks import SourceMask
from astromosaic.pipeline.sky_ground import (
    apply_mask_estimates,
    detect_workflow,
    estimate_panel_masks,
    needs_auto_mask,
)
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    save_project,
)

_WIDTH, _HEIGHT = 384, 250


def _write_scene(path: Path, *, ground: bool, seed: int = 11) -> Path:
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:_HEIGHT, 0:_WIDTH]
    radius = np.hypot(x - _WIDTH / 2, y - _HEIGHT / 2) / np.hypot(_WIDTH, _HEIGHT) * 2
    sky = 1000 * (1 - 0.4 * radius**2) + rng.normal(0, 25, (_HEIGHT, _WIDTH))
    stars = rng.random((_HEIGHT, _WIDTH)) < 0.01
    sky[stars] += rng.uniform(200, 3000, int(stars.sum()))
    if ground:
        below = y > 190 + 10 * np.sin(x / 25)
        sky[below] = 150 + gaussian_filter(rng.normal(0, 8, (_HEIGHT, _WIDTH)), 0.5)[below]
    pixels = np.repeat((sky / 4000)[..., None], 3, axis=2).astype(np.float32)
    tifffile.imwrite(path, pixels, photometric="rgb")
    return path


def _panel(path: Path, **changes: object) -> ProjectPanel:
    return replace(ProjectPanel(FileReference.capture(path)), **changes)  # type: ignore[arg-type]


def test_detect_workflow_follows_roles(tmp_path: Path) -> None:
    sky = _panel(_write_scene(tmp_path / "sky.tiff", ground=False))
    assert detect_workflow(MosaicProject((sky, sky))) == "simple"
    mixed = replace(sky, foreground_suggestion="mixed")
    assert detect_workflow(MosaicProject((sky, mixed))) == "sky-ground"
    assert detect_workflow(MosaicProject((sky, sky.with_role("ground")))) == "sky-ground"


def test_auto_masks_fill_mixed_panels_and_keep_edited_ones(tmp_path: Path) -> None:
    edited_mask = SourceMask(
        (_WIDTH, _HEIGHT),
        bytes([1]) * (_WIDTH * _HEIGHT // 2) + bytes([2]) * (_WIDTH * _HEIGHT // 2),
    )
    project = MosaicProject(
        (
            _panel(_write_scene(tmp_path / "a.tiff", ground=True), foreground_suggestion="mixed"),
            _panel(
                _write_scene(tmp_path / "b.tiff", ground=True, seed=12),
                foreground_suggestion="mixed",
                source_mask=edited_mask,
            ),
            _panel(
                _write_scene(tmp_path / "c.tiff", ground=False), foreground_suggestion="sky-only"
            ),
        )
    )
    assert [needs_auto_mask(p) for p in project.panels] == [True, False, False]
    estimates, problems = estimate_panel_masks(project, range(3), JobContext())
    updated = apply_mask_estimates(project, estimates)
    # The sparse synthetic stars cannot set the typical star width: the panel says so.
    assert [line.split(":")[0] for line in problems] == ["a.tiff", "b.tiff"]
    assert all("too few measurable stars" in line for line in problems)
    assert estimates[0].glints_unchecked
    assert updated.panels[0].mask_status in ("auto", "review")
    assert updated.panels[0].source_mask is not None
    assert updated.panels[1].source_mask == edited_mask
    assert updated.panels[1].mask_status == "edited"
    assert updated.panels[2].source_mask is None and updated.panels[2].role == "sky"
    assert [p.include_sky for p in updated.panels] == [True, True, True]
    assert [p.foreground_override for p in updated.panels] == [None, None, None]


def _write_lit_tree(path: Path) -> tuple[Path, np.ndarray]:
    """A starry sky over lit foliage at the sky's level whose glints are wide spots."""
    width, height = 1920, 1250  # a 384 x 250 mask grid
    rng = np.random.default_rng(77)
    image = 1000 + rng.normal(0, 6, (height, width))
    y, x = np.mgrid[0:height, 0:width]
    tree = (x - 300) ** 2 / 750**2 + (y - 1250) ** 2 / 850**2 < 1
    spot_y, spot_x = np.mgrid[-12:13, -12:13]
    for count, sigma, inside, brightness in ((3000, 1.2, False, 1.0), (600, 3.5, True, 2.0)):
        placed = 0
        while placed < count:
            sx, sy = rng.uniform(12, width - 13), rng.uniform(12, height - 13)
            if tree[int(sy), int(sx)] != inside:
                continue
            cx, cy = int(sx), int(sy)
            flux = brightness * rng.uniform(3000, 12000)
            spot = np.exp(-((spot_x + cx - sx) ** 2 + (spot_y + cy - sy) ** 2) / (2 * sigma**2))
            image[cy - 12 : cy + 13, cx - 12 : cx + 13] += flux / (2 * np.pi * sigma**2) * spot
            placed += 1
    pixels = np.repeat((image / 4000)[..., None], 3, axis=2).astype(np.float32)
    tifffile.imwrite(path, pixels, photometric="rgb")
    cells = tree[2::5, 2::5]  # cell centers of the 384 x 250 grid
    return path, cells


def test_auto_masks_take_wide_glints_on_lit_foliage_for_ground(tmp_path: Path) -> None:
    path, tree = _write_lit_tree(tmp_path / "lit.tiff")
    project = MosaicProject((_panel(path, foreground_suggestion="mixed"),))
    estimates, problems = estimate_panel_masks(project, [0], JobContext())
    assert problems == ()
    mask = estimates[0].mask
    assert mask is not None
    labels = mask.grid()
    inside = distance_transform_edt(tree) > 16  # the star-free window places the edge
    assert np.mean(labels[inside] == 2) > 0.98
    assert np.mean(labels[~tree][: 50 * 384] == 1) > 0.95


def test_auto_masks_follow_the_detected_suggestion(tmp_path: Path) -> None:
    project = MosaicProject((_panel(_write_scene(tmp_path / "a.tiff", ground=True)),))
    assert not needs_auto_mask(project.panels[0])  # unchecked panels count as sky
    estimates, _ = estimate_panel_masks(project, [0], JobContext())
    updated = apply_mask_estimates(project, estimates)
    assert updated.panels[0].role == "sky-ground"
    assert updated.panels[0].mask_status in ("auto", "review")


def test_attached_fits_mask_is_never_replaced(tmp_path: Path) -> None:
    source = _write_scene(tmp_path / "a.tiff", ground=True)
    attached = tmp_path / "mask.fits"
    attached.write_bytes(b"mask placeholder")
    panel = _panel(source, sky_mask=FileReference.capture(attached)).with_role("sky-ground")
    assert not needs_auto_mask(panel)
    assert panel.mask_status == "edited"
    project = MosaicProject((panel,))
    estimates, _ = estimate_panel_masks(project, [0], JobContext())
    updated = apply_mask_estimates(project, estimates).panels[0]
    assert (updated.sky_mask, updated.source_mask, updated.mask_state, updated.role) == (
        panel.sky_mask,
        None,
        None,
        "sky-ground",
    )


def test_unreadable_panel_is_reported_and_others_continue(tmp_path: Path) -> None:
    gone = _write_scene(tmp_path / "gone.tiff", ground=True)
    kept = _write_scene(tmp_path / "kept.tiff", ground=True, seed=13)
    project = MosaicProject(
        (
            _panel(gone, foreground_suggestion="mixed"),
            _panel(kept, foreground_suggestion="mixed"),
        )
    )
    gone.unlink()
    estimates, problems = estimate_panel_masks(project, range(2), JobContext())
    assert list(estimates) == [1]
    assert problems[0].startswith("gone.tiff:")
    assert all(line.startswith("kept.tiff:") for line in problems[1:])
    updated = apply_mask_estimates(project, estimates)
    assert updated.panels[0].mask_status == "missing"
    assert updated.panels[1].mask_status in ("auto", "review")


def test_cancellation_stops_the_estimates(tmp_path: Path) -> None:
    from astromosaic.core.job import MosaicCancelled

    project = MosaicProject(
        (_panel(_write_scene(tmp_path / "a.tiff", ground=True), foreground_suggestion="mixed"),)
    )
    with pytest.raises(MosaicCancelled):
        estimate_panel_masks(project, [0], JobContext(lambda: True))


def _ground_project(tmp_path: Path) -> MosaicProject:
    mask = SourceMask((_WIDTH, _HEIGHT), bytes([1]) * (_WIDTH * _HEIGHT))
    sky = _panel(_write_scene(tmp_path / "sky.tiff", ground=False)).with_role("sky")
    ground_a = _panel(
        _write_scene(tmp_path / "a.tiff", ground=True), source_mask=mask, mask_state="edited"
    ).with_role("sky-ground")
    ground_b = _panel(
        _write_scene(tmp_path / "b.tiff", ground=True, seed=12),
        source_mask=mask,
        mask_state="edited",
    ).with_role("ground")
    return MosaicProject((sky, ground_a, ground_b), workflow="sky-ground")


def _with_ground_solution(project: MosaicProject) -> MosaicProject:
    solution = GroundSolution(
        project.ground_sources_key(),
        (
            GroundPlacement("unplaced", reason="Sky panel"),
            GroundPlacement("placed", 0, (0.0, 0.1, -0.2), 40),
            GroundPlacement("placed", 0, (0.01, 0.0, 0.3), 55),
        ),
        (GroundLinkStat(1, 2, 40, 12, 0.4, 1.1),),
        1.1,
        "0.0.0",
    )
    return replace(project, ground_solution=solution)


def test_ground_solution_round_trips(tmp_path: Path) -> None:
    project = _with_ground_solution(_ground_project(tmp_path))
    path = tmp_path / "ground.astromosaic"
    save_project(path, project)
    assert json.loads(path.read_bytes())["version"] == 17
    assert load_project(path).ground_solution == project.ground_solution


def test_project_without_ground_solution_stays_version_16(tmp_path: Path) -> None:
    path = tmp_path / "plain.astromosaic"
    save_project(path, _ground_project(tmp_path))
    assert json.loads(path.read_bytes())["version"] == 16


def _with_sky_alignment(project: MosaicProject) -> MosaicProject:
    alignment = AlignmentSolution(
        project.alignment_sources_key(),
        (),
        tuple(PanelPlacement("unplaced") for _ in project.panels),
        "0.0.0",
    )
    return replace(project, alignment=alignment)


def _stale_but_sky_unchanged(project: MosaicProject, changed: MosaicProject) -> None:
    assert project.current_alignment() is not None
    assert project.current_ground_solution() is project.ground_solution
    assert changed.current_alignment() == project.current_alignment()
    assert changed.current_ground_solution() is None


def test_mask_edit_makes_ground_solution_stale(tmp_path: Path) -> None:
    project = _with_sky_alignment(_with_ground_solution(_ground_project(tmp_path)))
    edited = SourceMask((_WIDTH, _HEIGHT), bytes([2]) * (_WIDTH * _HEIGHT))
    panels = list(project.panels)
    panels[1] = replace(panels[1], source_mask=edited)
    _stale_but_sky_unchanged(project, replace(project, panels=tuple(panels)))


def test_role_change_makes_ground_solution_stale(tmp_path: Path) -> None:
    project = _with_sky_alignment(_with_ground_solution(_ground_project(tmp_path)))
    panels = list(project.panels)
    panels[2] = panels[2].with_role("sky-ground")
    _stale_but_sky_unchanged(project, replace(project, panels=tuple(panels)))


def test_attached_sky_mask_reference_makes_ground_solution_stale(tmp_path: Path) -> None:
    project = _with_ground_solution(_ground_project(tmp_path))
    first = tmp_path / "mask_a.fits"
    first.write_bytes(b"a" * 100)
    attached = replace(
        project,
        panels=(
            project.panels[0],
            replace(
                project.panels[1],
                source_mask=None,
                mask_state=None,
                sky_mask=FileReference.capture(first),
            ),
            project.panels[2],
        ),
    )
    assert project.ground_solution is not None
    attached = replace(
        attached,
        ground_solution=replace(project.ground_solution, sources_key=attached.ground_sources_key()),
    )
    assert attached.current_ground_solution() is attached.ground_solution
    assert project.current_ground_solution() is project.ground_solution
    other = tmp_path / "mask_b.fits"
    other.write_bytes(b"b" * 150)
    swapped = replace(
        attached,
        panels=(
            attached.panels[0],
            replace(attached.panels[1], sky_mask=FileReference.capture(other)),
            attached.panels[2],
        ),
    )
    assert swapped.current_ground_solution() is None


def test_sky_role_panel_mask_edit_keeps_ground_solution(tmp_path: Path) -> None:
    project = _ground_project(tmp_path)
    mask = SourceMask((_WIDTH, _HEIGHT), bytes([1]) * (_WIDTH * _HEIGHT))
    sky = replace(project.panels[0].with_role("sky"), source_mask=mask, mask_state="edited")
    assert sky.role == "sky"
    project = _with_ground_solution(replace(project, panels=(sky, *project.panels[1:])))
    edited = SourceMask((_WIDTH, _HEIGHT), bytes([2]) * (_WIDTH * _HEIGHT))
    changed = replace(project, panels=(replace(sky, source_mask=edited), *project.panels[1:]))
    assert changed.panels[0].role == "sky"
    assert changed.current_ground_solution() is project.ground_solution


def test_ground_solution_with_null_rotation_element_is_invalid(tmp_path: Path) -> None:
    project = _with_ground_solution(_ground_project(tmp_path))
    path = tmp_path / "ground.astromosaic"
    save_project(path, project)
    data = json.loads(path.read_bytes())
    data["ground_solution"]["panels"][1]["rotation_vector"] = [None, 0, 0]
    path.write_bytes(json.dumps(data).encode())
    with pytest.raises(ValueError):
        load_project(path)


def test_ground_solution_needs_manifest_17(tmp_path: Path) -> None:
    project = _with_ground_solution(_ground_project(tmp_path))
    path = tmp_path / "ground.astromosaic"
    save_project(path, project)
    data = json.loads(path.read_bytes())
    data["version"] = 16
    path.write_bytes(json.dumps(data).encode())
    with pytest.raises(ValueError, match="version 17"):
        load_project(path)


def test_ground_placement_validates() -> None:
    with pytest.raises(ValueError):
        GroundPlacement("placed", 0, None)
    with pytest.raises(ValueError):
        GroundPlacement("unplaced")
    with pytest.raises(ValueError):
        GroundPlacement("placed", 0, (0.0, float("nan"), 0.0))
    with pytest.raises(ValueError):
        GroundSolution("xyz", (), (), None, "0")


def _cli_align(
    monkeypatch: pytest.MonkeyPatch,
    project: MosaicProject,
    *,
    ground_error: str | None = None,
) -> list[MosaicProject]:
    """Replace both stages with fakes; return the projects the ground stage received."""
    from astromosaic.pipeline import alignment as alignment_module
    from astromosaic.pipeline import ground_align as ground_module

    sky = _with_sky_alignment(project).alignment
    assert sky is not None
    seen: list[MosaicProject] = []

    def fake_sky(project, options, budget, context, links_only=False):  # type: ignore[no-untyped-def]
        return alignment_module.AlignResult(None, sky, {"links": 0})  # type: ignore[arg-type]

    def fake_ground(project, budget, context):  # type: ignore[no-untyped-def]
        seen.append(project)
        if ground_error is not None:
            raise ValueError(ground_error)
        solution = _with_ground_solution(project).ground_solution
        assert solution is not None
        return ground_module.GroundAlignResult(solution, {"placed": 2})

    monkeypatch.setattr(alignment_module, "align_project", fake_sky)
    monkeypatch.setattr(ground_module, "align_ground", fake_ground)
    return seen


def _cli_report(
    capsys: pytest.CaptureFixture[str], *arguments: str
) -> tuple[int, dict[str, object]]:
    from astromosaic.cli import main

    status = main(["align", *arguments])
    return status, json.loads(capsys.readouterr().out)


def test_align_reports_ground_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _ground_project(tmp_path)
    path = tmp_path / "sg.astromosaic"
    save_project(path, project)
    seen = _cli_align(monkeypatch, project)
    status, report = _cli_report(capsys, str(path), "--save")
    assert status == 0
    assert report["ground"] == {"placed": 2}
    assert len(seen) == 1 and seen[0].current_alignment() is not None  # the fresh sky solution
    saved = load_project(path)
    assert saved.current_alignment() is not None
    assert saved.current_ground_solution() is not None


def test_align_no_ground_matches_simple_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _ground_project(tmp_path)
    path = tmp_path / "sg.astromosaic"
    save_project(path, project)
    seen = _cli_align(monkeypatch, project)
    status, report = _cli_report(capsys, str(path), "--save", "--no-ground")
    assert status == 0 and "ground" not in report and not seen
    assert load_project(path).ground_solution is None
    simple = replace(project, workflow="simple")
    save_project(path, simple, replace_existing=True)
    status, plain = _cli_report(capsys, str(path))
    assert status == 0 and "ground" not in plain and not seen
    assert {k: v for k, v in report.items() if k != "saved"} == plain


def test_align_keeps_the_sky_result_when_the_ground_stage_cannot_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _ground_project(tmp_path)
    path = tmp_path / "sg.astromosaic"
    save_project(path, project)
    _cli_align(monkeypatch, project, ground_error="No panel has a ground label.")
    status, report = _cli_report(capsys, str(path), "--save")
    assert status == 0
    assert report["ground"] == {"error": "No panel has a ground label."}
    saved = load_project(path)
    assert saved.current_alignment() is not None and saved.ground_solution is None


def _saved_with_ground(tmp_path: Path) -> tuple[MosaicProject, Path]:
    project = _with_ground_solution(_ground_project(tmp_path))
    path = tmp_path / "sg.astromosaic"
    save_project(path, project)
    assert json.loads(path.read_bytes())["version"] == 17
    return project, path


def test_no_ground_save_drops_the_older_ground_solution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project, path = _saved_with_ground(tmp_path)
    _cli_align(monkeypatch, project)
    status, _ = _cli_report(capsys, str(path), "--save", "--no-ground")
    assert status == 0
    assert json.loads(path.read_bytes())["version"] == 16
    saved = load_project(path)
    assert saved.ground_solution is None and saved.current_alignment() is not None


def test_ground_error_save_drops_the_older_ground_solution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project, path = _saved_with_ground(tmp_path)
    _cli_align(monkeypatch, project, ground_error="disk error")
    status, report = _cli_report(capsys, str(path), "--save")
    assert status == 0 and report["ground"] == {"error": "disk error"}
    assert load_project(path).ground_solution is None
    assert json.loads(path.read_bytes())["version"] == 16


def test_ground_oserror_is_reported_like_a_value_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project = _ground_project(tmp_path)
    path = tmp_path / "sg.astromosaic"
    save_project(path, project)
    seen = _cli_align(monkeypatch, project)
    from astromosaic.pipeline import ground_align as ground_module

    def failing(project, budget, context):  # type: ignore[no-untyped-def]
        seen.append(project)
        raise OSError("cannot read panel")

    monkeypatch.setattr(ground_module, "align_ground", failing)
    status, report = _cli_report(capsys, str(path), "--save")
    assert status == 0 and report["ground"] == {"error": "cannot read panel"}
    assert load_project(path).current_alignment() is not None


def test_successful_ground_run_replaces_the_stored_solution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    project, path = _saved_with_ground(tmp_path)
    _cli_align(monkeypatch, project)
    status, _ = _cli_report(capsys, str(path), "--save")
    assert status == 0
    assert json.loads(path.read_bytes())["version"] == 17
    assert load_project(path).current_ground_solution() is not None


def test_align_runs_the_real_ground_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    pytest.importorskip("cv2")
    from test_ground_align import _project as synthetic_ground_project

    from astromosaic.pipeline import alignment as alignment_module

    aligned, _ = synthetic_ground_project(tmp_path)
    sky = aligned.alignment
    assert sky is not None
    path = tmp_path / "real.astromosaic"
    save_project(path, replace(aligned, alignment=None))
    monkeypatch.setattr(
        alignment_module,
        "align_project",
        lambda project, options, budget, context, links_only=False: alignment_module.AlignResult(
            None,  # type: ignore[arg-type]
            sky,
            {},
        ),
    )
    status, report = _cli_report(capsys, str(path), "--save")
    assert status == 0
    json.dumps(report["ground"])
    rows = report["ground"]["panels"]  # type: ignore[index]
    assert [row["panel"] for row in rows] == [1, 2, 3, 4]
    assert [row["status"] for row in rows] == ["unplaced", "placed", "placed", "placed"]
    assert json.loads(path.read_bytes())["version"] == 17
    assert load_project(path).current_ground_solution() is not None
