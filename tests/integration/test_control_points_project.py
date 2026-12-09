"""R6b control points and lens groups in the manifest (version 19) and the edit history."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from composition_scene import scene_project

from astromosaic.alignment.control_points import make_pair
from astromosaic.storage.project import load_project, save_project
from astromosaic.ui.edit_history import EditHistory


def test_control_pairs_and_lens_groups_round_trip_in_manifest_19(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    assert len(project.panels) >= 2
    pair = make_pair("sky", 1, 0, [(10.5, 20.0, 30.0, 40.0), (1, 2, 3, 4)])
    panels = (replace(project.panels[0], lens_group="24mm"), *project.panels[1:])
    edited = replace(project, panels=panels, control_pairs=(pair,))
    path = tmp_path / "control.astromosaic"
    save_project(path, edited)

    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 19
    assert data["control_pairs"][0]["left"] == 0
    loaded = load_project(path)
    assert loaded.control_pairs == (pair,)
    assert loaded.panels[0].lens_group == "24mm"
    assert loaded.panels[1].lens_group is None

    plain = tmp_path / "plain.astromosaic"
    save_project(plain, project)
    assert json.loads(plain.read_text(encoding="utf-8"))["version"] < 19
    assert "control_pairs" not in plain.read_text(encoding="utf-8")


def test_manifest_rejects_invalid_control_data(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    with pytest.raises(ValueError):
        replace(project, control_pairs=(make_pair("sky", 0, 99, [(0, 0, 0, 0)]),)).validate()
    with pytest.raises(ValueError):
        replace(project.panels[0], lens_group=" padded ")
    path = tmp_path / "old.astromosaic"
    save_project(path, project)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["control_pairs"] = [make_pair("sky", 0, 1, [(0, 0, 0, 0)]).to_json()]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="version 19"):
        load_project(path)


def test_control_point_edits_undo_and_redo(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    history = EditHistory(project)
    pair = make_pair("ground", 0, 1, [(1, 2, 3, 4), (5, 6, 7, 8), (9, 9, 9, 9)])
    assert history.commit(replace(project, control_pairs=(pair,)), "Edit Control Points")
    grouped = (replace(history.value.panels[0], lens_group="a"), *history.value.panels[1:])
    assert history.commit(replace(history.value, panels=grouped), "Edit Lens Groups")
    assert history.undo() == "Edit Lens Groups"
    assert history.value.panels[0].lens_group is None
    assert history.value.control_pairs == (pair,)
    assert history.undo() == "Edit Control Points"
    assert not history.value.control_pairs
    assert history.redo() == "Edit Control Points"
    assert history.value.control_pairs == (pair,)


def _cli(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, dict[str, object]]:
    from astromosaic.cli import main

    status = main(["project", *arguments, "--json"])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return status, json.loads(lines[-1])


def test_cli_saves_lists_and_clears_control_points_and_lens_groups(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "scene.astromosaic"
    save_project(source, scene_project(tmp_path))
    points = tmp_path / "points.astromosaic"
    status, report = _cli(
        capsys,
        "set-control-points", str(source), "-o", str(points), "--panels", "2", "1",
        "--point", "1", "2", "3", "4", "--point", "5", "6", "7", "8",
    )  # fmt: skip
    assert status == 0, report
    pairs = load_project(points).control_pairs
    assert [(p.layer, p.left, p.right) for p in pairs] == [("sky", 0, 1)]
    assert pairs[0].points == ((3.0, 4.0, 1.0, 2.0), (7.0, 8.0, 5.0, 6.0))

    grouped = tmp_path / "grouped.astromosaic"
    status, report = _cli(
        capsys, "set-lens-group", str(points), "-o", str(grouped), "--panel", "1", "--group", "14mm"
    )
    assert status == 0 and report["lens_groups"] == {"1": "14mm"}
    status, report = _cli(capsys, "control-points", str(grouped))
    assert status == 0
    assert report["control_pairs"] == [
        {"layer": "sky", "panels": [1, 2], "points": [[3, 4, 1, 2], [7, 8, 5, 6]]}
    ]

    added = tmp_path / "added.astromosaic"
    status, _ = _cli(
        capsys,
        "set-control-points", str(grouped), "-o", str(added), "--panels", "1", "2",
        "--point", "9", "9", "8", "8", "--add",
    )  # fmt: skip
    assert status == 0
    assert len(load_project(added).control_pairs[0].points) == 3

    cleared = tmp_path / "cleared.astromosaic"
    status, _ = _cli(
        capsys,
        "set-control-points", str(grouped), "-o", str(cleared), "--panels", "1", "2", "--clear",
    )  # fmt: skip
    assert status == 0
    assert load_project(cleared).control_pairs == ()
    assert load_project(cleared).panels[0].lens_group == "14mm"
    status, report = _cli(
        capsys, "set-control-points", str(source), "-o", str(tmp_path / "x.astromosaic"),
        "--panels", "1", "1", "--point", "0", "0", "0", "0",
    )  # fmt: skip
    assert status == 1 and "distinct" in str(report["message"])
