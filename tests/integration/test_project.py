import json
from dataclasses import replace
from pathlib import Path

import pytest

from astromosaic.astrometry.hints import PanelOptics
from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.refinement import RefinementSpec
from astromosaic.pipeline.smoke import write_smoke_panel
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    load_project,
    render_project,
    save_project,
)


def test_project_manifest_reopens_with_settings_and_relocates_with_its_files(
    tmp_path: Path,
) -> None:
    original = tmp_path / "original"
    original.mkdir()
    source = original / "Gökyüzü.fits"
    write_smoke_panel(source)
    mask = original / "mask.fits"
    mask.write_bytes(b"mask placeholder")
    wcs = original / "panel.wcs.json"
    wcs.write_text('{"version": 1, "stage": "gaia-dr3"}', encoding="utf-8")
    panel = ProjectPanel(
        FileReference.capture(source),
        0.75,
        FileReference.capture(mask),
        FileReference.capture(wcs),
        optics=PanelOptics(420, 3.75, 3.75),
    )
    spec = RenderSpec((359.999, 20.0), (13, 11), 7.2, 23, Region(1, 2, 8, 6), 3)
    project = MosaicProject((panel,), spec, "L", True, RefinementSpec(4.0, "plane"))
    path = original / "Night.astromosaic"
    save_project(path, project)
    assert load_project(path) == project
    data = json.loads(path.read_text(encoding="utf-8"))
    # A crop needs the top-down row order of manifest version 13.
    assert data["version"] == 13
    assert data["render"]["projection"] == "TAN"
    assert data["panels"][0]["source"]["path"] == source.name
    relocated = original.rename(tmp_path / "relocated")
    reopened = load_project(relocated / path.name)
    assert reopened.render == spec
    assert all(
        ref.path.parent == relocated and ref.status() == "Ready"
        for _, ref in reopened.panels[0].references()
    )
    legacy = relocated / "legacy.astromosaic"
    # Earlier manifests count crop rows from the south edge; loading keeps the same sky.
    save_project(legacy, replace(reopened, render=replace(spec, crop=None)))
    data = json.loads(legacy.read_text(encoding="utf-8"))
    data["render"]["crop"] = {"x": 1, "y": 2, "width": 8, "height": 6}
    data["version"] = 3
    del data["panels"][0]["optics"]
    legacy.write_text(json.dumps(data), encoding="utf-8")
    old_project = replace(
        reopened,
        panels=(replace(reopened.panels[0], optics=PanelOptics()),),
        render=replace(spec, crop=Region(1, 11 - 2 - 6, 8, 6)),
    )
    assert load_project(legacy) == old_project
    data["version"] = 1
    for key in ("foreground_suggestion", "foreground_override", "source_mask", "include_sky"):
        del data["panels"][0][key]
    legacy.write_text(json.dumps(data), encoding="utf-8")
    assert load_project(legacy) == old_project


def test_zea_manifest_requires_a_versioned_projection_record(tmp_path: Path) -> None:
    project = MosaicProject(render=RenderSpec((359.4, 23), (63, 39), 2880, projection="ZEA"))
    path = tmp_path / "wide.astromosaic"
    save_project(path, project)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 5 and data["render"]["projection"] == "ZEA"
    assert load_project(path) == project
    data["version"] = 4
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="requires project manifest version 5"):
        load_project(path)
    data["version"] = 5
    data["render"]["projection"] = "CAR"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="requires project manifest version 12"):
        load_project(path)
    del data["render"]["projection"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid project manifest.*projection"):
        load_project(path)


def test_relink_requires_saved_fingerprint_and_changes_are_checked_before_render(
    tmp_path: Path,
) -> None:
    source = tmp_path / "light.fits"
    write_smoke_panel(source)
    project = MosaicProject((ProjectPanel(FileReference.capture(source)),))
    moved = source.rename(tmp_path / "renamed.fits")
    assert project.panels[0].source.status() == "Missing"
    output = tmp_path / "mosaic.tiff"
    with pytest.raises(ValueError, match="Source file is missing"):
        render_project(project, output, JobContext())
    wrong = tmp_path / "wrong.fits"
    wrong.write_bytes(b"not the source")
    with pytest.raises(ValueError, match="differs from the saved reference"):
        project.relink_panel(0, wrong)
    relinked = project.relink_panel(0, moved)
    assert relinked.panels[0].source.status() == "Ready"
    with moved.open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match="Source file is changed"):
        render_project(relinked, output, JobContext())
    assert not output.exists()


def test_replacing_project_is_atomic_when_publication_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "project.astromosaic"
    project = MosaicProject()
    save_project(path, project)
    candidate = replace(project, filter_name="RGB")
    with pytest.raises(FileExistsError):
        save_project(path, candidate)

    def fail(_temporary: Path, _target: Path) -> Path:
        raise PermissionError("Publication failed")

    with monkeypatch.context() as patch:
        patch.setattr(type(path), "replace", fail)
        with pytest.raises(PermissionError, match="Publication failed"):
            save_project(path, candidate, replace_existing=True)
    assert load_project(path) == project
    assert not list(tmp_path.glob("*.part"))
    save_project(path, candidate, replace_existing=True)
    assert load_project(path) == candidate


@pytest.mark.parametrize(("field", "value"), [("version", 99), ("panels", {}), ("render", [])])
def test_invalid_project_is_rejected(tmp_path: Path, field: str, value: object) -> None:
    path = tmp_path / "project.astromosaic"
    save_project(path, MosaicProject())
    data = json.loads(path.read_text(encoding="utf-8"))
    data[field] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid project manifest"):
        load_project(path)


def test_tonal_terms_round_trip_in_manifest_version_14(tmp_path: Path) -> None:
    from astromosaic.photometry.photo_settings import PhotoSettings

    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    project = MosaicProject(
        (ProjectPanel(FileReference.capture(source)),),
        photo_settings=PhotoSettings(vignetting=False),
    )
    path = tmp_path / "Night.astromosaic"
    save_project(path, project)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 14
    assert data["photo"]["vignetting"] is False and data["photo"]["gradient"] is True
    assert load_project(path) == project
    # Default terms keep the earlier manifest version and record.
    path = tmp_path / "Default.astromosaic"
    save_project(path, replace(project, photo_settings=PhotoSettings(brightness="off")))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] < 14 and "vignetting" not in data["photo"]
    # The CLI saves the terms in a copy; a later call keeps what it does not name.
    from astromosaic.cli import main

    copy = tmp_path / "Copy.astromosaic"
    assert main(["project", "set-photo", str(path), "-o", str(copy), "--no-gradient"]) == 0
    assert load_project(copy).photo_settings == PhotoSettings(brightness="off", gradient=False)
    again = tmp_path / "Again.astromosaic"
    assert main(["project", "set-photo", str(copy), "-o", str(again), "--vignetting"]) == 0
    assert load_project(again).photo_settings.gradient is False


def test_guides_round_trip_in_manifest_version_15(tmp_path: Path) -> None:
    from astromosaic.pipeline.rulers import Guide

    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    project = MosaicProject(
        (ProjectPanel(FileReference.capture(source)),),
        guides=(Guide("horizontal", 120.5), Guide("vertical", -3.0)),
    )
    path = tmp_path / "Guides.astromosaic"
    save_project(path, project)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 15
    assert data["guides"] == [
        {"axis": "horizontal", "position": 120.5}, {"axis": "vertical", "position": -3.0}
    ]
    assert load_project(path) == project
    # Without guides the record and the version stay as before.
    save_project(tmp_path / "Plain.astromosaic", replace(project, guides=()))
    plain = json.loads((tmp_path / "Plain.astromosaic").read_text(encoding="utf-8"))
    assert plain["version"] < 15 and "guides" not in plain
    # Guides need version 15 and a known axis.
    for version, guide in ((14, {"axis": "horizontal", "position": 1}), (15, {"axis": "up", "position": 1})):
        plain["version"], plain["guides"] = version, [guide]
        path.write_text(json.dumps(plain), encoding="utf-8")
        with pytest.raises(ValueError, match="Invalid project manifest"):
            load_project(path)


def _mixed_panel(tmp_path: Path, name: str = "panel.fits") -> ProjectPanel:
    source = tmp_path / name
    write_smoke_panel(source)
    return ProjectPanel(FileReference.capture(source))


def test_panel_role_follows_sky_flag_and_override(tmp_path: Path) -> None:
    panel = _mixed_panel(tmp_path)
    assert panel.role == "sky" and not panel.role_manual
    assert replace(panel, foreground_suggestion="uncertain").role == "sky-ground"
    assert replace(panel, foreground_suggestion="mixed").role == "sky-ground"
    ground = panel.with_role("ground")
    assert (ground.include_sky, ground.foreground_override, ground.role) == (
        False, "mixed", "ground"
    )
    assert ground.role_manual
    back = ground.with_role("sky")
    assert (back.include_sky, back.foreground_override, back.role_manual) == (
        True, "sky-only", True
    )
    both = panel.with_role("sky-ground")
    assert (both.include_sky, both.foreground_override, both.role) == (True, "mixed", "sky-ground")


def test_mask_status_reports_missing_auto_and_edited(tmp_path: Path) -> None:
    from astromosaic.core.masks import SourceMask

    panel = _mixed_panel(tmp_path).with_role("sky-ground")
    assert panel.mask_status == "missing"
    mask = SourceMask((4, 2), bytes([1, 1, 1, 1, 2, 2, 2, 2]))
    assert replace(panel, source_mask=mask, mask_state="review").mask_status == "review"
    assert replace(panel, source_mask=mask, mask_state="auto").mask_status == "auto"
    assert replace(panel, source_mask=mask).mask_status == "edited"
    assert panel.with_role("sky").mask_status is None


def test_ground_role_leaves_the_sky_inputs(tmp_path: Path) -> None:
    first, second = _mixed_panel(tmp_path, "a.fits"), _mixed_panel(tmp_path, "b.fits")
    project = MosaicProject((first, second))
    assert project.sky_indices() == (0, 1)
    changed = replace(project, panels=(first.with_role("ground"), second))
    assert changed.sky_indices() == (1,)
    restored = replace(changed, panels=(changed.panels[0].with_role("sky"), second))
    assert restored.sky_indices() == (0, 1)


def test_sky_role_drops_an_automatic_mask_but_keeps_an_edited_one(tmp_path: Path) -> None:
    from astromosaic.core.masks import SourceMask

    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    mask = SourceMask((4, 2), bytes([1, 1, 1, 1, 2, 2, 2, 2]))
    ground = ProjectPanel(FileReference.capture(source)).with_role("ground")
    for state in ("auto", "review"):
        automatic = replace(ground, source_mask=mask, mask_state=state)
        sky = automatic.with_role("sky")
        assert sky.source_mask is None and sky.mask_state is None
        assert sky.sky_input() is None  # the whole frame joins the sky again
    edited = replace(ground, source_mask=mask).with_role("sky")
    assert edited.source_mask == mask and edited.sky_input() == mask


def test_workflow_and_mask_state_round_trip_in_manifest_16(tmp_path: Path) -> None:
    from astromosaic.core.masks import SourceMask

    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    mask = SourceMask((4, 2), bytes([1, 1, 1, 1, 2, 2, 2, 2]))
    panel = replace(
        ProjectPanel(FileReference.capture(source)).with_role("sky-ground"),
        source_mask=mask,
        mask_state="review",
    )
    project = MosaicProject((panel,), workflow="sky-ground")
    path = tmp_path / "Layers.astromosaic"
    save_project(path, project)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] == 16
    assert data["workflow"] == "sky-ground"
    assert data["panels"][0]["mask_state"] == "review"
    assert load_project(path) == project


def test_default_project_keeps_its_manifest_version(tmp_path: Path) -> None:
    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    project = MosaicProject((ProjectPanel(FileReference.capture(source)),))
    path = tmp_path / "Plain.astromosaic"
    save_project(path, project)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["version"] <= 15
    assert "workflow" not in data and "mask_state" not in data["panels"][0]
    loaded = load_project(path)
    assert loaded.workflow == "simple" and loaded.panels[0].mask_state is None


@pytest.mark.parametrize(
    ("version", "key", "value"),
    [
        (16, "workflow", "both"),
        (16, "mask_state", "guessed"),
        (15, "workflow", "sky-ground"),
        (15, "mask_state", "auto"),
    ],
)
def test_unknown_or_early_workflow_and_mask_state_are_refused(
    tmp_path: Path, version: int, key: str, value: str
) -> None:
    source = tmp_path / "panel.fits"
    write_smoke_panel(source)
    path = tmp_path / "Bad.astromosaic"
    save_project(path, MosaicProject((ProjectPanel(FileReference.capture(source)),)))
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = version
    if key == "workflow":
        data["workflow"] = value
    else:
        data["panels"][0]["mask_state"] = value
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load_project(path)


def _smoke_project(tmp_path: Path, count: int = 2) -> Path:
    panels = []
    for number in range(count):
        source = tmp_path / f"panel{number}.fits"
        write_smoke_panel(source)
        panels.append(ProjectPanel(FileReference.capture(source)))
    path = tmp_path / "Night.astromosaic"
    save_project(path, MosaicProject(tuple(panels)))
    return path


def test_cli_set_role_and_mode_save_manifest_16(tmp_path: Path) -> None:
    from astromosaic.cli import main

    path = _smoke_project(tmp_path)
    roles, mode = tmp_path / "Roles.astromosaic", tmp_path / "Mode.astromosaic"
    assert main(["project", "set-role", str(path), "-o", str(roles), "--panel", "2=ground"]) == 0
    assert [p.role for p in load_project(roles).panels] == ["sky", "ground"]
    assert main(["project", "set-mode", str(roles), "-o", str(mode), "sky-ground"]) == 0
    assert load_project(mode).workflow == "sky-ground"
    assert json.loads(mode.read_text(encoding="utf-8"))["version"] == 16


def test_cli_auto_masks_reports_roles_and_states(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import numpy as np
    import tifffile

    from astromosaic.cli import main

    rng = np.random.default_rng(3)
    y, x = np.mgrid[0:250, 0:384]
    sky = 1000 + rng.normal(0, 25, y.shape)
    stars = rng.random(y.shape) < 0.01
    sky[stars] += rng.uniform(200, 3000, int(stars.sum()))
    sky[y > 190 + 10 * np.sin(x / 25)] = 150
    source = tmp_path / "mixed.tiff"
    tifffile.imwrite(
        source, np.repeat((sky / 4000)[..., None], 3, axis=2).astype(np.float32), photometric="rgb"
    )
    path = tmp_path / "Mixed.astromosaic"
    save_project(path, MosaicProject((ProjectPanel(FileReference.capture(source)),)))
    out = tmp_path / "Masked.astromosaic"
    assert main(["project", "auto-masks", str(path), "-o", str(out), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["panels"] == [{"panel": 1, "role": "sky-ground", "mask": "auto"}]
    # A frame this small has no measurable star width: the report says glints were not checked.
    assert [line.split(":")[0] for line in report["problems"]] == ["mixed.tiff"]
    assert "too few measurable stars" in report["problems"][0]
    assert load_project(out).panels[0].mask_status == "auto"


def test_cli_auto_masks_names_manual_sky_panels_and_set_role_auto_frees_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from astromosaic.cli import main

    path = _smoke_project(tmp_path)
    manual = tmp_path / "Manual.astromosaic"
    assert main(["project", "set-role", str(path), "-o", str(manual), "--panel", "2=sky"]) == 0
    capsys.readouterr()
    out = tmp_path / "Masked.astromosaic"
    assert main(["project", "auto-masks", str(manual), "-o", str(out), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["manual_sky"] == [2]
    freed = tmp_path / "Freed.astromosaic"
    assert main(["project", "set-role", str(manual), "-o", str(freed), "--panel", "2=auto"]) == 0
    panel = load_project(freed).panels[1]
    assert panel.foreground_override is None and panel.include_sky and not panel.role_manual


def test_cli_set_role_rejects_a_missing_panel(tmp_path: Path) -> None:
    from astromosaic.cli import main

    path = _smoke_project(tmp_path)
    out = tmp_path / "Out.astromosaic"
    assert main(["project", "set-role", str(path), "-o", str(out), "--panel", "9=sky"]) == 1
    assert main(["project", "set-role", str(path), "-o", str(out), "--panel", "1=trees"]) == 1
    assert not out.exists()
