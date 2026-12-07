"""End-to-end check that Sky + Ground layer preparation evens out a brighter ground panel."""

from dataclasses import replace
from pathlib import Path

import pytest
from composition_scene import scene_project

import astromosaic.pipeline.ground_tone as ground_tone_pipeline
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.photometry.ground_tone import GroundPair
from astromosaic.pipeline.mosaic import _PreparedMosaic
from astromosaic.storage.project import _layer_sets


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

    def counting_ground_pairs(
        prepared: _PreparedMosaic, context: JobContext
    ) -> list[GroundPair]:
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


def test_ground_tone_cache_invalidates_when_render_rotation_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = scene_project(tmp_path, ground_gain=(1.0, 1.25, 1.0))
    calls = 0
    real_ground_pairs = ground_tone_pipeline.ground_pairs

    def counting_ground_pairs(
        prepared: _PreparedMosaic, context: JobContext
    ) -> list[GroundPair]:
        nonlocal calls
        calls += 1
        return real_ground_pairs(prepared, context)

    monkeypatch.setattr(ground_tone_pipeline, "_cached", None)
    monkeypatch.setattr(ground_tone_pipeline, "ground_pairs", counting_ground_pairs)
    with _layer_sets(project, JobContext()):
        pass
    assert calls == 1

    rotated = replace(project, render=replace(project.render, rotation_deg=5.0))
    with _layer_sets(rotated, JobContext()):
        pass
    assert calls == 2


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
