"""Time the Sky + Ground composition export against the sky-only export (SG S4a).

Each export runs twice and the second (warm cache) run is reported. ``--photo`` times the
photo exports (``export-photo``), which the linear-tagged master set ``pano16-denoise`` needs.

    .venv\\Scripts\\python.exe tools/composition_benchmark.py PROJECT.astromosaic --work-dir DIR
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

from astromosaic.core.job import JobContext
from astromosaic.storage.project import (
    load_project,
    render_project_composition_photo,
    render_project_layer,
    render_project_photo,
)

_LAYERS = ("sky", "composition")


def _export(project_path: Path, layer: str, destination: Path, *, photo: bool) -> float:
    project = load_project(project_path)
    context = JobContext()
    start = perf_counter()
    if photo and layer == "sky":
        render_project_photo(project, destination, context, tone=None)
    elif photo:
        render_project_composition_photo(project, destination, context, tone=None)
    else:
        render_project_layer(
            project, "sky" if layer == "sky" else "composition", destination, context
        )
    return perf_counter() - start


def time_exports(
    project_path: Path, work_dir: Path, *, repeats: int = 1, photo: bool = False
) -> dict[str, float]:
    """Return the warm wall seconds of the sky and composition exports and their ratio.

    Each export runs once to warm the caches, then ``repeats`` more times; the fastest warm run
    is reported.
    """
    if repeats < 1:
        raise ValueError("repeats must be at least 1.")
    work_dir.mkdir(parents=True, exist_ok=True)
    suffix = ".tif" if photo else ".fits"
    times: dict[str, float] = {}
    for layer in _LAYERS:
        runs = []
        for run in range(repeats + 1):
            destination = work_dir / f"{layer}-{run}{suffix}"
            destination.unlink(missing_ok=True)
            seconds = _export(project_path, layer, destination, photo=photo)
            destination.unlink(missing_ok=True)
            if run > 0:
                runs.append(seconds)
        times[layer] = min(runs)
    times["ratio"] = times["composition"] / times["sky"]
    return times


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("project", type=Path, help="Saved Sky + Ground .astromosaic project.")
    parser.add_argument("--work-dir", type=Path, required=True, help="Scratch folder for outputs.")
    parser.add_argument("--repeats", type=int, default=1, help="Warm runs per layer (default 1).")
    parser.add_argument("--photo", action="store_true", help="Time the photo exports.")
    arguments = parser.parse_args()
    times = time_exports(
        arguments.project, arguments.work_dir, repeats=arguments.repeats, photo=arguments.photo
    )
    print(json.dumps(times))


if __name__ == "__main__":
    main()
