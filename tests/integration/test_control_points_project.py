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
    assert history.value.control_pairs == ()
    assert history.redo() == "Edit Control Points"
    assert history.value.control_pairs == (pair,)
