from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from composition_scene import scene_project

from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.core.step_counts import record_step, step_counts
from astromosaic.storage.project import preview_project_layer


def test_counts_since_an_earlier_moment() -> None:
    record_step("cell-mask", "computed")
    record_step("cell-mask", "computed")
    earlier = step_counts()
    record_step("cell-mask", "memory")

    since = step_counts().since(earlier)

    assert since.of("cell-mask", "memory") == 1
    assert since.of("cell-mask", "computed") == 0
    assert since.counts == (("cell-mask", "memory", 1),)


def test_counts_from_many_threads_add_up() -> None:
    earlier = step_counts()

    def record(_: int) -> None:
        for _ in range(1000):
            record_step("threads", "computed")

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(record, range(8)))

    assert step_counts().since(earlier).of("threads", "computed") == 8000


def test_composition_preview_reports_its_steps(tmp_path: Path) -> None:
    project = scene_project(tmp_path)

    frame = preview_project_layer(project, "composition", DEFAULT_JOB_CONTEXT)

    # Each panel has a sky and a ground part; both layers share one correction.
    assert frame.steps.of("cell-mask", "computed") == len(project.panels)
    assert frame.steps.of("gap-model", "computed") == len(project.panels)
    # The strips are read once per mask, and a corrected mask is shared by both layers.
    assert frame.steps.of("edge-strips", "computed") == len(project.panels)
