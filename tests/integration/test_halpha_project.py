"""H-alpha panel marking, color exclusion, manifest versioning, and settings tests."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from astropy.io import fits
from composition_scene import SIZE, scene_project

from astromosaic.core.job import JobContext
from astromosaic.core.masks import MASK_EDGE, SKY, SourceMask, bounded_grid
from astromosaic.photometry.halpha_settings import HalphaSettings, suggests_halpha
from astromosaic.photometry.photo import PhotoTone
from astromosaic.photometry.photo_settings import PhotoProfile, PhotoSettings
from astromosaic.pipeline.sky_ground import apply_mask_estimates
from astromosaic.pipeline.sky_ground_mask import MaskEstimate
from astromosaic.storage.placement import sky_cameras
from astromosaic.storage.project import (
    FileReference,
    MosaicProject,
    ProjectPanel,
    _verified_ground_inputs,
    load_project,
    project_sky_bands,
    render_project_composition_photo,
    render_project_photo,
    save_project,
)


def _sky_mask(label: int) -> SourceMask:
    columns, rows = bounded_grid(SIZE, MASK_EDGE)
    return SourceMask(SIZE, bytes([label]) * (columns * rows))


def test_marking_preserves_sky_indices_and_alignment_sources_key(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    before_sky = project.sky_indices()
    before_key = project.alignment_sources_key()
    panels = list(project.panels)
    panels[2] = panels[2].with_halpha(True)
    marked = replace(project, panels=tuple(panels))
    assert marked.sky_indices() == before_sky
    assert marked.alignment_sources_key() == before_key
    assert marked.color_indices() == (0, 1)
    assert marked.halpha_indices() == (2,)
    assert marked.current_alignment() is not None


def test_marked_export_matches_band_excluded_export_pixels_and_tone(tmp_path: Path) -> None:
    context = JobContext()
    base = scene_project(tmp_path, photo=True)
    base = replace(
        base,
        halpha=HalphaSettings(strength=0),
        photo_settings=PhotoSettings(PhotoProfile("assume-srgb")),
    )
    marked_panels = list(base.panels)
    marked_panels[2] = marked_panels[2].with_halpha(True)
    marked = replace(base, panels=tuple(marked_panels))
    banded_panels = [
        replace(panel, band_override="HA" if i == 2 else "COLOR")
        for i, panel in enumerate(base.panels)
    ]
    banded = replace(base, panels=tuple(banded_panels))

    # The levels of the tone are measured on the picture, so they must not see the H-alpha panel.
    for tone, name in ((None, "linear"), (PhotoTone(0.3), "stretched")):
        marked_file, banded_file = tmp_path / f"{name}.fits", tmp_path / f"{name}-band.fits"
        first = render_project_photo(marked, marked_file, context, tone=tone)
        second = render_project_photo(banded, banded_file, context, tone=tone, band="COLOR")
        assert first.tonal is not None and first.tonal == second.tonal
        with fits.open(marked_file) as ours, fits.open(banded_file) as theirs:
            np.testing.assert_array_equal(ours[0].data, theirs[0].data)
            levels = [
                (hdus[0].header.get("PHOTOBLK"), hdus[0].header.get("PHOTOWHT"))
                for hdus in (ours, theirs)
            ]
        assert levels[0] == levels[1]
        assert (None in levels[0]) == (tone is None)


def test_marking_a_panel_does_not_turn_the_view(tmp_path: Path) -> None:
    project = scene_project(tmp_path)
    alignment = project.current_alignment()
    assert alignment is not None and alignment.frames[0].status == "unanchored"
    panels = list(project.panels)
    panels[2] = panels[2].with_halpha(True)
    marked = replace(project, panels=tuple(panels))
    # An unanchored frame is leveled from all of its panels, marked or not.
    before, after = sky_cameras(project), sky_cameras(marked)
    assert (set(before), set(after)) == ({0, 1, 2}, {0, 1})
    assert all(after[index] == before[index] for index in after)


def test_changed_halpha_source_stops_export_and_names_file(tmp_path: Path) -> None:
    project = scene_project(tmp_path, photo=True)
    panels = list(project.panels)
    panels[2] = panels[2].with_halpha(True)
    marked = replace(project, panels=tuple(panels))
    ha_path = marked.panels[2].source.path
    with ha_path.open("ab") as stream:
        stream.write(b"changed")
    with pytest.raises(ValueError, match=ha_path.name):
        render_project_photo(marked, tmp_path / "out.tif", JobContext(), tone=None)


def test_marked_panel_with_ground_mask_is_excluded_from_ground(tmp_path: Path) -> None:
    project = replace(
        scene_project(tmp_path, photo=True),
        photo_settings=PhotoSettings(PhotoProfile("assume-srgb")),
    )
    panels = list(project.panels)
    panels[2] = panels[2].with_halpha(True)
    marked = replace(project, panels=tuple(panels))
    assert marked.ground_solution is not None
    ground_solution = replace(marked.ground_solution, sources_key=marked.ground_sources_key())
    marked = replace(marked, ground_solution=ground_solution)

    assert marked.panels[2].role == "sky"
    assert [index for index, _ in marked.foreground_inputs()] == [0, 1]
    ground = _verified_ground_inputs(marked, JobContext(), marked.color_indices())
    assert ground is not None
    assert 2 not in ground.project_indices
    assert list(ground.project_indices) == [0, 1]
    out = tmp_path / "comp.tif"
    render_project_composition_photo(marked, out, JobContext(), tone=None)
    assert out.exists()


def test_only_marked_panels_raise_color_panel_error(tmp_path: Path) -> None:
    path = tmp_path / "ha.fits"
    fits.writeto(path, np.ones((16, 16), dtype=np.float32), overwrite=True)
    panel = ProjectPanel(FileReference.capture(path)).with_halpha(True)
    project = MosaicProject((panel,))
    with pytest.raises(ValueError, match="color panel"):
        project_sky_bands(project, JobContext())
    with pytest.raises(ValueError, match="color panel"):
        render_project_photo(project, tmp_path / "out.tif", JobContext(), tone=None)


def test_halpha_manifest_version_round_trip_and_guards(tmp_path: Path) -> None:
    path = tmp_path / "panel.fits"
    fits.writeto(path, np.ones((16, 16), dtype=np.float32), overwrite=True)
    plain_panel = ProjectPanel(FileReference.capture(path))
    plain_project = MosaicProject((plain_panel,))
    plain_file = tmp_path / "plain.astromosaic"
    save_project(plain_file, plain_project)
    plain_data = json.loads(plain_file.read_text(encoding="utf-8"))
    assert plain_data["version"] < 26
    assert "halpha" not in plain_data
    assert "halpha" not in plain_data["panels"][0]

    settings = HalphaSettings(strength=75, threshold=2.5, star_light=-25)
    marked_project = MosaicProject((plain_panel.with_halpha(True),), halpha=settings)
    marked_file = tmp_path / "marked.astromosaic"
    save_project(marked_file, marked_project)
    marked_data = json.loads(marked_file.read_text(encoding="utf-8"))
    assert marked_data["version"] == 26
    assert marked_data["halpha"] == {"strength": 75, "threshold": 2.5, "star_light": -25}
    assert marked_data["panels"][0]["halpha"] is True
    assert load_project(marked_file) == marked_project

    old_settings = dict(marked_data)
    old_settings["version"] = 25
    old_settings["panels"] = [
        {k: v for k, v in item.items() if k != "halpha"} for item in marked_data["panels"]
    ]
    old_settings_file = tmp_path / "old_settings.astromosaic"
    old_settings_file.write_text(json.dumps(old_settings), encoding="utf-8")
    with pytest.raises(ValueError, match="require project manifest version 26"):
        load_project(old_settings_file)

    old_panel = dict(marked_data)
    old_panel["version"] = 25
    del old_panel["halpha"]
    old_panel_file = tmp_path / "old_panel.astromosaic"
    old_panel_file.write_text(json.dumps(old_panel), encoding="utf-8")
    with pytest.raises(ValueError, match="require project manifest version 26"):
        load_project(old_panel_file)


def test_marked_panel_sky_input_with_mixed_suggestion_and_mask(tmp_path: Path) -> None:
    path = tmp_path / "m.fits"
    fits.writeto(path, np.ones((16, 16), dtype=np.float32), overwrite=True)
    ref = FileReference.capture(path)
    no_mask = ProjectPanel(ref, foreground_suggestion="mixed").with_halpha(True)
    assert no_mask.sky_input() is None

    mask = _sky_mask(SKY)
    with_mask = ProjectPanel(ref, foreground_suggestion="mixed", source_mask=mask).with_halpha(True)
    assert with_mask.sky_input() is mask


def test_include_sky_false_refused_and_ground_role_clears_mark(tmp_path: Path) -> None:
    path = tmp_path / "p.fits"
    fits.writeto(path, np.ones((16, 16), dtype=np.float32), overwrite=True)
    ref = FileReference.capture(path)
    with pytest.raises(ValueError):
        ProjectPanel(ref, include_sky=False, halpha=True)
    marked = ProjectPanel(ref, include_sky=False).with_halpha(True)
    assert marked.halpha is True
    assert marked.include_sky is True
    assert marked.with_role("ground").halpha is False
    assert marked.with_role("sky-ground").halpha is False


def test_halpha_settings_limits() -> None:
    assert HalphaSettings() == HalphaSettings(strength=50, threshold=1.0, star_light=0)
    assert HalphaSettings(strength=0, threshold=0.0, star_light=-100).strength == 0
    assert HalphaSettings(strength=100, threshold=5.0, star_light=100).star_light == 100
    assert HalphaSettings(threshold=2.5).threshold == 2.5

    for strength in (-1, 101, True):
        with pytest.raises(ValueError):
            HalphaSettings(strength=strength)
    for threshold in (-0.5, 5.5, 1.25, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            HalphaSettings(threshold=threshold)
    for star_light in (-101, 101, False):
        with pytest.raises(ValueError):
            HalphaSettings(star_light=star_light)


@pytest.mark.parametrize(
    ("file_name", "filter_name", "expected"),
    [
        ("Halpha_50mm_p1.tif", None, True),
        ("M8_Ha_01.fit", None, True),
        ("x.fit", "H-alpha", True),
        ("Hawaii.tif", None, False),
        ("Shadow.tif", "R", False),
        ("s50_p1.tif", None, False),
    ],
)
def test_suggests_halpha(file_name: str, filter_name: str | None, expected: bool) -> None:
    assert suggests_halpha(file_name, filter_name) is expected


def test_leaving_the_sky_removes_the_mark(tmp_path: Path) -> None:
    path = tmp_path / "ha.tif"
    path.write_bytes(b"x")
    marked = ProjectPanel(FileReference.capture(path)).with_halpha(True)
    out = marked.with_sky(False)
    assert (out.include_sky, out.halpha) == (False, False)
    assert marked.with_sky(True) == marked
    assert not out.with_sky(True).halpha


def test_auto_masks_keep_the_mask_of_a_marked_panel(tmp_path: Path) -> None:
    path = tmp_path / "ha.tif"
    path.write_bytes(b"x")
    marked = ProjectPanel(FileReference.capture(path)).with_halpha(True)
    mask = _sky_mask(SKY)
    trees = MaskEstimate("mixed", mask, "auto", 0.0)
    (found,) = apply_mask_estimates(MosaicProject((marked,)), {0: trees}).panels
    assert (found.halpha, found.source_mask, found.mask_state) == (True, mask, "auto")
    clear = MaskEstimate("sky-only", None, "auto", 0.0)
    (found,) = apply_mask_estimates(MosaicProject((marked,)), {0: clear}).panels
    assert found.source_mask is None and found.foreground_tag == "sky-only"
    by_hand = marked.with_role("sky").with_halpha(True)  # the user says it is all sky
    (found,) = apply_mask_estimates(MosaicProject((by_hand,)), {0: trees}).panels
    assert found.source_mask is None
