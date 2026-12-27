"""The H-alpha blend in the preview: the light of the export, and no job for the sliders."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import tifffile
from halpha_scene import halpha_project
from numpy.typing import NDArray

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.display import (
    DisplayFrame,
    TonedPicture,
    halpha_frame,
    neutral_frame,
    normalize_preview,
    stretch_rgba,
)
from astromosaic.io.output_format import PhotoOptions
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.photometry.photo import PhotoTone
from astromosaic.pipeline.mosaic import PreviewFrame
from astromosaic.pipeline.preview_worker import encode
from astromosaic.storage.project import MosaicProject, preview_project, render_project_photo
from astromosaic.ui.detail_tiles import DetailTiles
from astromosaic.ui.preview_state import PreviewSelection

WINDOW = Region(400, 0, 400, 500)  # on two detail tiles


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> MosaicProject:
    project: MosaicProject = halpha_project(tmp_path_factory.mktemp("halpha_preview"))
    return project


@pytest.fixture(scope="module")
def frame(scene: MosaicProject) -> PreviewFrame:
    return preview_project(scene, JobContext(), allow_visual=True, adaptive_edge=1024)


@pytest.fixture(scope="module")
def shown(frame: PreviewFrame) -> DisplayFrame:
    return normalize_preview(frame)


def _at(strength: int, threshold: float = 1.0) -> HalphaSettings:
    return HalphaSettings(strength, threshold)


def _same(first: DisplayFrame, second: DisplayFrame) -> bool:
    assert first.preserved_rgba is not None and second.preserved_rgba is not None
    return np.array_equal(first.rgba, second.rgba) and np.array_equal(
        first.preserved_rgba, second.preserved_rgba
    )


@pytest.mark.parametrize("midtones", [0.25, None])
def test_preview_matches_the_export(
    scene: MosaicProject, frame: PreviewFrame, shown: DisplayFrame, tmp_path: Path,
    midtones: float | None,
) -> None:  # fmt: skip
    assert (shown.size, shown.halpha is not None) == (frame.output_size, True)  # one pixel each
    levels = (0.02, 0.6)  # a white level far above the cloud
    shown = normalize_preview(frame, levels=levels, shadows=shown.shadow_level)
    tone = PhotoTone(midtones, levels, True, shown.shadow_level)
    seen, apart = [], []
    for strength in (0, 80):
        path = tmp_path / f"{strength}.tif"
        render_project_photo(
            replace(scene, halpha=_at(strength)), path, JobContext(), tone=tone,
            options=PhotoOptions(bit_depth=8),
        )  # fmt: skip
        blended = halpha_frame(neutral_frame(shown), _at(strength))
        picture = stretch_rgba(blended, midtones or 0.25, preserve_tone=midtones is None)
        seen.append(picture[..., :3].astype(int))
        apart.append(np.abs(seen[-1] - tifffile.imread(path)[..., :3]))
    # A preview samples the frames in float32 only, and so differs a little on its own.
    assert (apart[1] - apart[0]).max() <= 1
    assert np.percentile(apart[1], 99) <= 1
    assert (seen[1][..., 0] - seen[0][..., 0]).max() > 5
    np.testing.assert_array_equal(seen[1][..., 1:], seen[0][..., 1:])


def test_reduced_preview_averages_the_light(scene: MosaicProject, shown: DisplayFrame) -> None:
    small = normalize_preview(
        preview_project(
            scene, JobContext(), allow_visual=True, adaptive_edge=1024, resolution_scale=50
        )
    )
    assert small.halpha is not None and shown.halpha is not None
    assert small.size[0] < 0.6 * shown.size[0]
    assert small.halpha[..., 0].max() == pytest.approx(shown.halpha[..., 0].max(), rel=0.1)
    assert small.halpha[..., 1].max() == pytest.approx(1)
    assert (small.halpha[small.rgba[..., 3] == 0] == 0).all()


def test_blend_starts_from_the_untouched_frame(shown: DisplayFrame) -> None:
    before = shown.rgba.copy()
    strong = halpha_frame(shown, _at(80))
    weak = halpha_frame(shown, _at(20))
    assert before[..., 0].sum() < weak.rgba[..., 0].sum() < strong.rgba[..., 0].sum()
    assert strong.halpha is None and halpha_frame(strong, _at(20)) is strong  # never added twice
    np.testing.assert_array_equal(shown.rgba, before)
    assert halpha_frame(shown, _at(0)) is shown
    plain = replace(shown, halpha=None)
    assert halpha_frame(plain, _at(80)) is plain


def test_only_shows_the_light_in_gray(shown: DisplayFrame) -> None:
    only = halpha_frame(shown, _at(100), only=True)
    assert only.preserved_rgba is not None and shown.halpha is not None
    gray = only.rgba[..., 0]
    for channel in (1, 2):
        np.testing.assert_array_equal(only.rgba[..., channel], gray)
    np.testing.assert_array_equal(only.preserved_rgba[..., 0], gray)
    assert 0.1 < gray.max() < 1 and np.median(gray[shown.rgba[..., 3] > 0]) < 0.02
    np.testing.assert_array_equal(only.rgba[..., 3], shown.rgba[..., 3])


def test_strength_starts_no_job(scene: MosaicProject) -> None:
    def selection(**changes: object) -> PreviewSelection:
        settings = replace(scene.halpha, **changes)  # type: ignore[arg-type]
        return PreviewSelection(replace(scene, halpha=settings), "sky", None)

    first = PreviewSelection(scene, "sky", None)
    assert first == selection(strength=0) == selection(strength=90, threshold=3.0)
    assert first != selection(star_light=10)
    unmarked = replace(scene, panels=(*scene.panels[:2], scene.panels[2].with_halpha(False)))
    assert first != PreviewSelection(unmarked, "sky", None)


def _red(region: Region, image: Any) -> NDArray[np.int64]:
    bits = np.frombuffer(image.constBits(), dtype=np.uint8)
    return bits.reshape(region.height, region.width, 4)[..., 0].astype(np.int64)


def test_detail_tile_matches_the_overview_tone(
    scene: MosaicProject, frame: PreviewFrame, shown: DisplayFrame
) -> None:
    assert frame.fitted_grid is not None
    window = preview_project(
        scene, JobContext(), allow_visual=True, grid=frame.fitted_grid, window=WINDOW
    )
    detail = neutral_frame(
        normalize_preview(window, levels=shown.photo_levels, shadows=shown.shadow_level)
    )
    tiles = DetailTiles()
    tiles.add(WINDOW, detail)
    whole = neutral_frame(shown)
    for settings, only in ((_at(80), False), (_at(20, 0.0), False), (_at(100), True)):
        expected = stretch_rgba(halpha_frame(whole, settings, only=only), 0.25)
        images = tiles.images(WINDOW, 0.25, False, False, halpha=(settings, only))
        assert len(images) == 2
        for region, image in images:
            assert np.abs(_red(region, image) - expected[region.slices][..., 0]).max() <= 1
    for region, image in tiles.images(WINDOW, 0.25, False, False):  # without a blend again
        plain = stretch_rgba(whole, 0.25)[region.slices][..., 0]
        assert np.abs(_red(region, image) - plain).max() <= 1


def test_toned_picture_follows_every_setting(shown: DisplayFrame) -> None:
    picture = TonedPicture(shown)
    for settings, only in ((_at(70), False), (_at(0), False), (_at(50), True), (_at(30), False)):
        picture.set_halpha(settings, only=only)
        blended = halpha_frame(shown, settings, only=only)
        for preserve in (False, True):
            expected: NDArray[np.uint8] = stretch_rgba(blended, 0.3, preserve_tone=preserve)
            seen = picture.rgba(0.3, preserve_tone=preserve)
            assert np.abs(seen.astype(int) - expected).max() <= 1


def test_no_gpu_scene_with_active_halpha(scene: MosaicProject) -> None:
    unmarked = replace(scene, panels=(*scene.panels[:2], scene.panels[2].with_halpha(False)))
    for project, wanted in ((scene, False), (unmarked, True)):
        found = preview_project(project, JobContext(), allow_visual=True, gpu_scene=True)
        assert (found.gpu_scene is not None) == wanted


def test_report_and_layer_travel_to_the_window(frame: PreviewFrame) -> None:
    import pickle

    assert frame.halpha is not None and frame.halpha_report is not None
    assert not frame.halpha.flags.writeable
    _, copy = pickle.loads(encode(("done", replace(frame, output_wcs=None))))
    np.testing.assert_array_equal(copy.halpha, frame.halpha)
    assert copy.halpha_report == frame.halpha_report and copy.halpha_report.tone is not None
