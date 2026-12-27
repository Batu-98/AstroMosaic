"""Render and attachment options shared by the mosaic and project commands."""

from __future__ import annotations

import sys
from argparse import ArgumentParser, Namespace
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from astromosaic.core.job import JobContext
    from astromosaic.pipeline.mosaic import RenderSpec
    from astromosaic.pipeline.refinement import RefinementSpec


def limited_render_progress(
    emit: Callable[[int, int], None] | None = None,
) -> Callable[[int, int], None]:
    """Report the first tile, each new five-percent interval and the completed tile count."""
    last_interval = -1

    def report(done: int, total: int) -> None:
        nonlocal last_interval
        interval = (20 * done) // total
        if interval == last_interval:
            return
        last_interval = interval
        if emit is not None:
            emit(done, total)
        else:
            print(
                f"Rendering: {done}/{total} pixels ({(100 * done) // total}%)",
                file=sys.stderr,
                flush=True,
            )

    return report


def with_render_reporting(
    context: JobContext, enabled: bool, emit: Callable[[int, int], None] | None = None
) -> JobContext:
    if not enabled:
        return context
    report = limited_render_progress(emit)
    progress = context.on_progress
    if progress is None:
        return replace(context, on_progress=report)

    def report_both(done: int, total: int) -> None:
        progress(done, total)
        report(done, total)

    return replace(context, on_progress=report_both)


def panel_assignments(values: list[str], count: int, kind: str) -> dict[int, str]:
    assignments: dict[int, str] = {}
    for value in values:
        index, _, assigned = value.partition("=")
        if not (index.isascii() and index.isdecimal() and assigned):
            raise ValueError(f"Expected PANEL={kind} with a one-based panel number.")
        number = int(index) - 1
        if not 0 <= number < count or number in assignments:
            raise ValueError(f"Each PANEL={kind} must identify a distinct input panel.")
        assignments[number] = assigned
    return assignments


def panel_files(values: list[str], count: int) -> dict[int, Path]:
    return {index: Path(value) for index, value in panel_assignments(values, count, "PATH").items()}


def _match_radius(value: str) -> float | Literal["auto"]:
    return "auto" if value == "auto" else float(value)


def add_render_options(parser: ArgumentParser, *, grid_required: bool = True) -> None:
    parser.add_argument(
        "--center",
        required=grid_required,
        default=None,
        type=float,
        nargs=2,
        metavar=("RA", "DEC"),
        help="ICRS reference position in degrees.",
    )
    parser.add_argument(
        "--projection",
        type=str.upper,
        choices=("TAN", "ZEA", "STG", "CAR", "CEA", "MER", "PANINI"),
        default="TAN",
        help=(
            "Sky projection: TAN gnomonic, ZEA zenithal equal area, STG stereographic, "
            "CAR equirectangular, CEA cylindrical equal area, MER Mercator or PANINI, "
            "which has no FITS WCS (default: TAN)."
        ),
    )
    parser.add_argument(
        "--panini-distance",
        type=float,
        default=1.0,
        help=(
            "Panini eye distance from 0 (rectilinear) to 4; 1 is the classic Panini and other "
            "values give the vedutismo family (default: 1)."
        ),
    )
    parser.add_argument(
        "--stretch-limit",
        type=float,
        default=3.0,  # DEFAULT_STRETCH_LIMIT; the parser must not import NumPy
        help=(
            "Auto Frame crops Mercator and Panini where the sky is drawn larger than this many "
            "times the scale at the center (default: 3)."
        ),
    )
    parser.add_argument(
        "--scale",
        required=grid_required,
        default=None,
        type=float,
        metavar="ARCSEC",
        help="Output pixel scale in arcseconds per pixel.",
    )
    parser.add_argument(
        "--size",
        required=grid_required,
        default=None,
        type=int,
        nargs=2,
        metavar=("WIDTH", "HEIGHT"),
        help="Uncropped output dimensions in pixels.",
    )
    parser.add_argument(
        "--rotation",
        type=float,
        default=0,
        metavar="DEGREES",
        help="Rotation of the positive x axis from west toward north.",
    )
    parser.add_argument(
        "--crop",
        type=int,
        nargs=4,
        metavar=("X", "Y", "WIDTH", "HEIGHT"),
        help="Optional zero-based crop within the output grid.",
    )
    parser.add_argument("--weights", type=float, nargs="+", help="Positive weights in panel order.")
    parser.add_argument("--filter", help="Common filter for inputs with missing FILTER metadata.")
    parser.add_argument(
        "--wcs",
        action="append",
        default=[],
        metavar="PANEL=PATH",
        help="Use a saved WCS sidecar for the given one-based input number.",
    )
    parser.add_argument(
        "--sky-mask",
        action="append",
        default=[],
        metavar="PANEL=PATH",
        help="Use a binary FITS sky mask for the given one-based input number.",
    )
    parser.add_argument(
        "--refine",
        action="store_true",
        help="Fit relative stellar shifts and gains for mono inputs.",
    )
    parser.add_argument(
        "--match-radius",
        type=_match_radius,
        metavar="PIXELS|auto",
        help="Relative star matching radius in output pixels, or auto (default 6).",
    )
    parser.add_argument(
        "--background",
        choices=("none", "offset", "plane", "auto"),
        help="Relative background model (offset with --refine).",
    )
    parser.add_argument(
        "--assume-surface-brightness",
        action="store_true",
        help="Declare a common surface-brightness scale for ambiguous BUNIT values.",
    )
    parser.add_argument(
        "--tile-size",
        type=int,
        metavar="PIXELS",
        help="Maximum tile side (automatic: 512, or 1024 for exports when memory allows).",
    )
    parser.add_argument(
        "--memory-mib",
        type=int,
        metavar="MIB",
        help="Estimated working buffer budget (automatic: 40%% of RAM, at most 8 GiB).",
    )
    parser.add_argument(
        "--output-limit-mib", type=int, metavar="MIB", help="Maximum output file size (2048 MiB)."
    )


def project_render_options(
    arguments: Namespace,
) -> tuple[RenderSpec, RefinementSpec | None, bool]:
    from astromosaic.core import Region
    from astromosaic.pipeline.mosaic import (
        DEFAULT_OUTPUT_BYTES,
        MIB,
        RenderSpec,
    )
    from astromosaic.pipeline.refinement import DEFAULT_MATCH_RADIUS, RefinementSpec

    given = (
        arguments.center is not None,
        arguments.scale is not None,
        arguments.size is not None,
    )
    if any(given) and not all(given):
        raise ValueError("Give --center, --scale and --size together, or none of them.")
    auto_frame = not any(given)
    spec = RenderSpec(
        center=(0.0, 0.0) if auto_frame else tuple(arguments.center),
        size=(1024, 1024) if auto_frame else tuple(arguments.size),
        scale_arcsec=2.0 if auto_frame else arguments.scale,
        rotation_deg=arguments.rotation,
        projection=arguments.projection,
        panini_distance=arguments.panini_distance,
        stretch_limit=arguments.stretch_limit,
        crop=Region(*arguments.crop) if arguments.crop else None,
        tile_size=arguments.tile_size,
        max_working_bytes=None if arguments.memory_mib is None else arguments.memory_mib * MIB,
        max_output_bytes=(
            DEFAULT_OUTPUT_BYTES
            if arguments.output_limit_mib is None
            else arguments.output_limit_mib * MIB
        ),
    )
    refinement = None
    if arguments.refine:
        radius = arguments.match_radius
        refinement = RefinementSpec(
            max_shift_px=(
                DEFAULT_MATCH_RADIUS if radius is None else None if radius == "auto" else radius
            ),
            background=arguments.background or "offset",
        )
    elif arguments.match_radius is not None or arguments.background is not None:
        raise ValueError("Use --refine with --match-radius or --background.")
    return spec, refinement, auto_frame


def render_options(arguments: Namespace) -> tuple[RenderSpec, RefinementSpec | None]:
    spec, refinement, _ = project_render_options(arguments)
    return spec, refinement
