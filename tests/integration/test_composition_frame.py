"""The composition frames like the sky preview (R6a: export what you see)."""

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from composition_scene import scene_project

from astromosaic.core.job import JobContext
from astromosaic.storage import project as project_module


class _Stop(Exception):
    pass


@pytest.mark.parametrize("auto", [True, False])
def test_composition_sky_set_uses_the_project_framing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, auto: bool
) -> None:
    project = replace(
        scene_project(tmp_path), auto_frame_preview=auto, frame_locks=frozenset({"scale"})
    )
    seen: dict[str, Any] = {}

    def spy(**kwargs: Any) -> None:
        seen.update(kwargs)
        raise _Stop

    monkeypatch.setattr(project_module, "_prepare_mosaic", spy)
    with pytest.raises(_Stop), project_module._layer_sets(project, JobContext()):
        pass
    assert seen["auto_frame"] is auto
    assert seen["frame_locks"] == frozenset({"scale"})
