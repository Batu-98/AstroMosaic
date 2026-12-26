"""End-to-end check that Sky + Ground layer preparation evens out a brighter ground panel."""

from dataclasses import replace
from pathlib import Path

import pytest
from composition_scene import scene_project

import astromosaic.pipeline.ground_tone as ground_tone_pipeline
import astromosaic.pipeline.step_store as step_store
from astromosaic.alignment.ground_offset import GroundOffset
from astromosaic.core import Region
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.step_counts import step_counts
from astromosaic.photometry.ground_tone import GroundPair
from astromosaic.pipeline.framing import FRAME_LOCKS
from astromosaic.pipeline.mosaic import _PreparedMosaic
from astromosaic.storage.project import MosaicProject, _layer_sets


def _ground_gains(
    project_dir: Path, ground_gain: tuple[float, float, float] | None
) -> list[tuple[float, float, float]]:
    project = scene_project(project_dir, ground_gain=ground_gain)
    with _layer_sets(project, JobContext()) as (_, ground_set, _):
        gains: list[tuple[float, float, float]] = []
        for panel in ground_set.panels:
            assert panel.correction is not None
            assert panel.correction.tonal is not None
            gains.append(panel.correction.tonal.gain)
        return gains


def _fitted_ground_gains(project_dir: Path) -> list[tuple[float, float, float]]:
    project = scene_project(project_dir, ground_gain=None)
    with _layer_sets(project, JobContext()) as (sky, ground_set, _):
        fitted: list[tuple[float, float, float]] = []
        for sky_panel, ground_panel in zip(sky.panels, ground_set.panels, strict=True):
            assert ground_panel.correction is not None
            assert ground_panel.correction.tonal is not None
            sky_gain = (
                sky_panel.correction.tonal.gain
                if sky_panel.correction is not None and sky_panel.correction.tonal is not None
                else (1.0, 1.0, 1.0)
            )
            ground_gain = ground_panel.correction.tonal.gain
            fitted.append(
                (
                    ground_gain[0] / sky_gain[0],
                    ground_gain[1] / sky_gain[1],
                    ground_gain[2] / sky_gain[2],
                )
            )
        return fitted


def test_ground_tone_evens_out_brighter_middle_ground_panel(tmp_path: Path) -> None:
    gains = _ground_gains(tmp_path, (1.0, 1.25, 1.0))

    assert len(gains) == 3
    for channel in range(3):
        assert gains[1][channel] / gains[0][channel] == pytest.approx(0.8, rel=0.03)
        assert gains[1][channel] / gains[2][channel] == pytest.approx(0.8, rel=0.03)


def test_ground_tone_is_near_unity_without_ground_gain(tmp_path: Path) -> None:
    gains = _fitted_ground_gains(tmp_path)

    assert len(gains) == 3
    for panel_gains in gains:
        for channel_gain in panel_gains:
            assert channel_gain == pytest.approx(1.0, rel=0.01)


def test_ground_tone_cache_reuses_fit_for_same_prepared_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = scene_project(tmp_path, ground_gain=(1.0, 1.25, 1.0))
    calls = 0
    real_ground_pairs = ground_tone_pipeline.ground_pairs

    def counting_ground_pairs(prepared: _PreparedMosaic, context: JobContext) -> list[GroundPair]:
        nonlocal calls
        calls += 1
        return real_ground_pairs(prepared, context)

    monkeypatch.setattr(ground_tone_pipeline, "ground_pairs", counting_ground_pairs)
    with _layer_sets(project, JobContext()) as (_, ground_set, _):
        monkeypatch.setattr(ground_tone_pipeline, "_cached", None)
        calls = 0
        anchors = (True,) * len(ground_set.panels)
        first = ground_tone_pipeline.fit_ground_tone(ground_set, anchors, JobContext())
        second = ground_tone_pipeline.fit_ground_tone(ground_set, anchors, JobContext())

    assert calls == 1
    assert first is second


class _Fits:
    """Counts the fits and forgets the last one, as a restart does."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, store: Path) -> None:
        self.count = 0
        self._monkeypatch = monkeypatch
        real = ground_tone_pipeline.ground_pairs

        def counting(prepared: _PreparedMosaic, context: JobContext) -> list[GroundPair]:
            self.count += 1
            return real(prepared, context)

        monkeypatch.setattr(ground_tone_pipeline, "ground_pairs", counting)
        monkeypatch.setenv(step_store.STORE_ENV, str(store))
        self.restart()

    def restart(self) -> None:
        self._monkeypatch.setattr(ground_tone_pipeline, "_cached", None)
        self._monkeypatch.setattr(step_store, "_stores", {})


def _gains(
    project: MosaicProject, *, photo: bool = False, preview: bool = False
) -> list[tuple[float, float, float]]:
    with _layer_sets(project, JobContext(), photo=photo, preview=preview) as (_, ground_set, _):
        return [
            panel.correction.tonal.gain
            for panel in ground_set.panels
            if panel.correction is not None and panel.correction.tonal is not None
        ]


@pytest.fixture
def fits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Fits:
    return _Fits(monkeypatch, tmp_path / "steps")


def test_the_view_does_not_change_the_ground_tone(tmp_path: Path, fits: _Fits) -> None:
    project = scene_project(tmp_path, ground_gain=(1.0, 1.25, 1.0))
    expected = _gains(project)
    assert len(expected) == 3 and fits.count == 1
    # Without a fixed framing the preparation would fit the grid to the panels again.
    project = replace(project, auto_frame_preview=False, frame_locks=FRAME_LOCKS)
    render = project.render
    width, height = render.size
    shown = set()
    views = (
        replace(render, rotation_deg=5.0),
        replace(render, center=(render.center[0] + 7.0, render.center[1] - 3.0)),
        replace(render, projection="CAR"),
        replace(render, scale_arcsec=900.0),
        replace(render, crop=Region(0, 0, width // 2, height)),  # one overlap out of sight
    )
    for view in views:
        turned = replace(project, render=view)
        assert _gains(turned) == expected
        with _layer_sets(turned, JobContext()) as (sky, _, _):
            shown.add(sky.spec)
    assert fits.count == 1 and len(shown) == len(views)  # each view was really used


def test_a_ground_drag_does_not_change_the_ground_tone(tmp_path: Path, fits: _Fits) -> None:
    project = scene_project(tmp_path, ground_gain=(1.0, 1.25, 1.0))
    # The last panel shows ground only and takes the vignetting of the nearest sky camera.
    panels = (*project.panels[:2], project.panels[2].with_role("ground"))
    project = replace(project, panels=panels)
    solution = project.ground_solution
    assert solution is not None
    project = replace(
        project, ground_solution=replace(solution, sources_key=project.ground_sources_key())
    )
    expected = _gains(project)
    assert len(expected) == 3 and fits.count == 1
    for offset in (GroundOffset(yaw=0.7), GroundOffset(yaw=-12.0, pitch=2.0, roll=1.0)):
        assert _gains(replace(project, ground_offset=offset)) == expected
    assert fits.count == 1


def test_a_saved_ground_tone_is_read_after_a_restart(tmp_path: Path, fits: _Fits) -> None:
    project = scene_project(tmp_path, raw=True)
    first = _gains(project, photo=True, preview=True)
    assert len(first) == 3 and fits.count == 1
    fits.restart()
    before = step_counts()
    assert _gains(project, photo=True, preview=True) == first
    assert fits.count == 1
    assert step_counts().since(before).of("ground-tone", "disk") == 1


def test_changed_data_gives_a_new_ground_tone(tmp_path: Path, fits: _Fits) -> None:
    project = scene_project(tmp_path, raw=True)
    _gains(project, photo=True, preview=True)
    solution = project.ground_solution
    assert solution is not None
    moved = replace(solution.panels[2], rotation_vector=(0.0, 0.3, 0.0))
    changed = replace(solution, panels=(*solution.panels[:2], moved))
    _gains(replace(project, ground_solution=changed), photo=True, preview=True)
    assert fits.count == 2


def test_an_export_has_the_ground_tone_of_the_preview(tmp_path: Path, fits: _Fits) -> None:
    project = scene_project(tmp_path, raw=True, ground_gain=(1.0, 1.25, 1.0))
    shown = _gains(project, photo=True, preview=True)
    assert len(shown) == 3
    assert _gains(project, photo=True) == shown
    assert fits.count == 1
    fits.restart()
    assert _gains(project, photo=True) == shown and fits.count == 1


def test_ground_tone_fit_raises_when_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = scene_project(tmp_path, ground_gain=(1.0, 1.25, 1.0))
    with _layer_sets(project, JobContext()) as (_, ground_set, _):
        monkeypatch.setattr(ground_tone_pipeline, "_cached", None)
        anchors = (True,) * len(ground_set.panels)
        with pytest.raises(MosaicCancelled):
            ground_tone_pipeline.fit_ground_tone(
                ground_set, anchors, JobContext(is_cancelled=lambda: True)
            )
