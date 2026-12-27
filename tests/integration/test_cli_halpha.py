"""`project set-halpha`, and the H-alpha panels in the reports of validate and export-photo."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from halpha_scene import halpha_project

from astromosaic.alignment.solution import PanelPlacement
from astromosaic.cli import main
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.storage.project import MosaicProject, load_project, save_project


def _run(capsys: pytest.CaptureFixture[str], *arguments: str) -> tuple[int, dict[str, Any]]:
    status = main(["project", *arguments, "--json"])
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return status, json.loads(lines[-1])


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    project: MosaicProject = halpha_project(
        tmp_path_factory.mktemp("cli_halpha"), halpha=(3.0, -3.0)
    )
    return project


def _saved(tmp_path: Path, project: MosaicProject, name: str = "source") -> str:
    path = tmp_path / f"{name}.astromosaic"
    save_project(path, project)
    return str(path)


def _unmarked(project: MosaicProject) -> MosaicProject:
    return replace(project, panels=tuple(panel.with_halpha(False) for panel in project.panels))


def test_marks_and_unmarks_panels(
    scene: MosaicProject, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _saved(tmp_path, _unmarked(scene))
    marked, fewer = tmp_path / "marked.astromosaic", tmp_path / "fewer.astromosaic"
    status, report = _run(
        capsys, "set-halpha", source, "--panel", "3", "--panel", "4", "--strength", "55",
        "--threshold", "1.5", "--star-light", "-20", "-o", str(marked),
    )  # fmt: skip
    assert status == 0, report
    assert report["halpha"] == {
        "panels": [3, 4], "strength": 55, "threshold": 1.5, "star_light": -20,
    }  # fmt: skip
    assert load_project(marked).halpha_indices() == (2, 3)
    assert load_project(marked).halpha == HalphaSettings(55, 1.5, -20)
    assert load_project(Path(source)).halpha_indices() == ()

    status, report = _run(capsys, "set-halpha", str(marked), "--remove", "3", "-o", str(fewer))
    assert status == 0 and report["halpha"]["panels"] == [4]
    assert load_project(fewer).halpha == HalphaSettings(55, 1.5, -20)  # what is not named stays


@pytest.mark.parametrize(
    "option", [("--strength", "101"), ("--threshold", "0.7"), ("--star-light", "-101")]
)
def test_a_value_outside_its_range_is_a_usage_error(
    scene: MosaicProject, tmp_path: Path, capsys: pytest.CaptureFixture[str],
    option: tuple[str, str],
) -> None:  # fmt: skip
    output = tmp_path / "out.astromosaic"
    with pytest.raises(SystemExit) as stopped:
        main(["project", "set-halpha", _saved(tmp_path, scene), *option, "-o", str(output)])
    assert stopped.value.code == 2
    assert f"H-alpha {option[0][2:].replace('-', ' ')} must be" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (("--panel", "3", "--remove", "3"), "Panel 3 is both marked and unmarked."),
        (("--panel", "5"), "The panel number is outside the project."),
        (("--remove", "0"), "The panel number is outside the project."),
        ((), "Name a panel or a setting to change."),
    ],
)
def test_refuses_an_unclear_request(
    scene: MosaicProject, tmp_path: Path, capsys: pytest.CaptureFixture[str],
    arguments: tuple[str, ...], message: str,
) -> None:  # fmt: skip
    output = tmp_path / "out.astromosaic"
    status, report = _run(
        capsys, "set-halpha", _saved(tmp_path, scene), *arguments, "-o", str(output)
    )
    assert (status, report["message"]) == (1, message)
    assert not output.exists()


def test_keeps_an_existing_output(
    scene: MosaicProject, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source, taken = _saved(tmp_path, scene), tmp_path / "taken.astromosaic"
    taken.write_text("mine", encoding="utf-8")
    status, _ = _run(capsys, "set-halpha", source, "--strength", "10", "-o", str(taken))
    assert status == 1 and taken.read_text(encoding="utf-8") == "mine"


def test_reports_name_the_panels_and_the_reasons(
    scene: MosaicProject, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert scene.alignment is not None
    placements = scene.alignment.panels
    alone = (*placements[:3], PanelPlacement("unplaced"))
    solution = replace(scene.alignment, panels=alone)
    project = replace(scene, alignment=solution, halpha=HalphaSettings(strength=55))
    source, photo = _saved(tmp_path, project), str(tmp_path / "photo.tif")
    expected = {
        "panels": [3],
        "left_out": [{"panel": 4, "reason": "Not aligned with the color panels"}],
        "strength": 55,
    }
    status, report = _run(capsys, "validate", source)
    assert status == 0, report
    assert report["halpha"] == expected
    assert main(["project", "validate", source]) == 0
    text = capsys.readouterr().out
    assert "Left out of H-alpha: panel 4 (Not aligned with the color panels)." in text
    status, report = _run(capsys, "export-photo", source, "-o", photo)
    assert status == 0, report
    assert report["halpha"] == expected

    other = str(tmp_path / "other.tif")
    assert main(["project", "export-photo", source, "-o", other]) == 0
    text = capsys.readouterr().out
    assert "H-alpha: panel 3 at strength 55%." in text
    assert "Left out of H-alpha: panel 4 (Not aligned with the color panels)." in text


def test_reports_of_other_projects_stay_the_same(
    scene: MosaicProject, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = _saved(tmp_path, _unmarked(scene))
    for arguments in (("validate", source), ("export-photo", source, "-o", str(tmp_path / "a.tif"))):
        status, report = _run(capsys, *arguments)
        assert status == 0, report
        assert not {"halpha", "cpu_reason"} & report.keys()


def test_a_band_has_no_halpha(
    scene: MosaicProject, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    labeled = tuple(replace(panel, band_override="C") for panel in scene.panels)
    source = _saved(tmp_path, replace(scene, panels=labeled))
    status, report = _run(capsys, "validate", source, "--band", "C")
    assert status == 0, report
    assert "halpha" not in report
