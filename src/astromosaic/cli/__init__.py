"""Headless command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, replace
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from astromosaic.cli.project import add_project_commands, run_project
from astromosaic.cli.render_options import (
    add_render_options,
    panel_files,
    render_options,
    with_render_reporting,
)
from astromosaic.cli.solve_options import add_solve_options, solve_options

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from astromosaic.alignment.features import StarList
    from astromosaic.alignment.links import PairLink
    from astromosaic.alignment.solution import AlignmentSolution
    from astromosaic.core.job import JobContext
    from astromosaic.io import PanelSource
    from astromosaic.storage.project import MosaicProject


def _run_solve(arguments: argparse.Namespace, job: JobContext) -> tuple[dict[str, object], int]:
    from astromosaic.astrometry.solve import (
        SolveResult,
        panel_budget,
        solve_panel,
        write_solution,
    )
    from astromosaic.astrometry.solve_budget import SolveBudgetExceeded
    from astromosaic.core import SourceFingerprint
    from astromosaic.io import open_panel

    options = replace(
        solve_options(arguments),
        position=tuple(arguments.hint) if arguments.hint is not None else None,
        scale_arcsec=arguments.scale,
    )
    budget = panel_budget(options)
    context = budget.context(job)
    solution = SolveResult(None, None, ())
    existing = None
    source_path, mask_path = arguments.path, arguments.sky_mask
    try:
        context.check_cancelled()
        if arguments.path.suffix.lower() == ".astromosaic":
            from astromosaic.storage.project import load_project, open_project_sky_panel

            if arguments.panel is None or arguments.sky_mask is not None:
                raise ValueError("For a project, use --panel and its saved sky mask.")
            project = load_project(arguments.path)
            panel_index = arguments.panel - 1
            if not 0 <= panel_index < len(project.panels):
                raise ValueError("The panel number is outside the project.")
            if panel_index not in project.sky_indices():
                raise ValueError("The selected panel is excluded from the sky layer.")
            project_panel = project.panels[panel_index]
            options = replace(options, optics=project_panel.optics)
            if (
                project_panel.wcs_sidecar is not None
                and project_panel.wcs_sidecar.status() == "Ready"
            ):
                existing = project_panel.wcs_sidecar.path
            source_path = project_panel.source.path
            mask_path = project_panel.sky_mask.path if project_panel.sky_mask is not None else None
            opened = open_project_sky_panel(project_panel, options.max_working_bytes, context)
        else:
            if arguments.panel is not None:
                raise ValueError("Use --panel with an AstroMosaic project.")
            opened = open_panel(
                arguments.path,
                max_tile_bytes=options.max_working_bytes,
                sky_mask=arguments.sky_mask,
            )
        with opened as panel:
            context.check_cancelled()
            solution = solve_panel(
                panel, options, context, budget=budget, existing_sidecar=existing
            )
            if solution.geometry is not None and arguments.output is not None:
                for path, fingerprint in (
                    (source_path, panel.descriptor.fingerprint),
                    (mask_path, panel.sky_mask_fingerprint),
                ):
                    if path is not None and isinstance(fingerprint, SourceFingerprint):
                        stat = path.stat()
                        if SourceFingerprint(stat.st_size, stat.st_mtime_ns) != fingerprint:
                            raise ValueError("The source or sky mask changed during the solve.")
                write_solution(arguments.output, panel, solution, context)
    except SolveBudgetExceeded as error:
        solution = replace(
            solution,
            geometry=None,
            stage=None,
            quality=None,
            outcome="budget-exhausted",
            reason=str(error),
        )
    budget_report = budget.report()
    report = replace(solution, budget=budget_report).report()
    if solution.geometry is not None and arguments.output is not None:
        report["sidecar"] = arguments.output.name
    return report, int(solution.geometry is None)


def _run_mosaic(
    arguments: argparse.Namespace, context: JobContext
) -> tuple[dict[str, object], int]:
    from astromosaic.pipeline.mosaic import render_mosaic
    from astromosaic.pipeline.refinement import RefinementRejected

    spec, refinement = render_options(arguments)
    if refinement is not None and arguments.progress:
        print("Measuring sky stars and fitting overlaps.", file=sys.stderr)
    try:
        result = render_mosaic(
            arguments.panels,
            arguments.output,
            spec,
            weights=arguments.weights,
            filter_name=arguments.filter,
            assume_surface_brightness=arguments.assume_surface_brightness,
            sky_masks=panel_files(arguments.sky_mask, len(arguments.panels)),
            wcs_sidecars=panel_files(arguments.wcs, len(arguments.panels)),
            refinement=refinement,
            context=with_render_reporting(context, arguments.progress),
        )
    except RefinementRejected as error:
        return {"status": error.report.status, "refinement": asdict(error.report)}, 1
    payload = asdict(result)
    del payload["common_pixels"]
    del payload["photo"]
    del payload["profile"]  # timings vary between runs and are not part of the JSON schema
    if result.refinement is None:
        del payload["refinement"]
    return payload, 0


def _anchor_alignment(
    project: MosaicProject,
    solution: AlignmentSolution,
    stars: Mapping[int, StarList],
    arguments: argparse.Namespace,
    job: JobContext,
) -> tuple[AlignmentSolution, list[dict[str, object]]]:
    """Fix each frame on the sky from checked sidecar and central-crop solves."""
    from astromosaic.alignment.anchor_solve import (
        AstapCrops,
        anchor_report,
        anchor_solution,
        collect_anchors,
    )
    from astromosaic.astrometry.solve import load_solution
    from astromosaic.core.resources import default_working_bytes
    from astromosaic.storage.project import open_project_sky_panel

    budget = default_working_bytes()
    sidecars = {}
    for index, panel in enumerate(project.panels):
        if panel.wcs_sidecar is None or solution.camera(index) is None:
            continue
        try:
            with open_project_sky_panel(panel, budget, job) as source:
                geometry, detail = load_solution(panel.wcs_sidecar.path, source)
        except (OSError, ValueError):
            continue  # a stale or unreadable sidecar is not an anchor
        if detail.startswith("camera-model"):
            continue  # derived from an earlier alignment, so not an independent anchor
        sidecars[index] = geometry
    astap = None
    if arguments.astap is not None and arguments.astap_catalog is not None:
        astap = AstapCrops(
            arguments.astap,
            arguments.astap_catalog,
            arguments.astap_database,
            budget_seconds=arguments.anchor_budget,
        )

    def open_source(index: int) -> AbstractContextManager[PanelSource]:
        return open_project_sky_panel(project.panels[index], budget, job)

    run = collect_anchors(
        solution, sidecars, open_source=open_source, stars=stars, astap=astap, context=job
    )
    solution = anchor_solution(solution, run)
    return solution, anchor_report(solution, run)


def _catalog_alignment(
    solution: AlignmentSolution,
    links: Sequence[PairLink],
    stars: Mapping[int, StarList],
    arguments: argparse.Namespace,
    job: JobContext,
) -> tuple[AlignmentSolution, dict[str, object]]:
    """Match the catalog over every panel of each anchored frame and adjust with it."""
    from astromosaic.alignment.catalog_match import (
        astap_catalog_query,
        catalog_adjust_frame,
        catalog_report,
    )

    anchored = [n for n, frame in enumerate(solution.frames) if frame.status == "anchored"]
    if not anchored:
        return solution, {"status": "skipped", "reason": "No frame is anchored."}
    if arguments.astap_catalog is None:
        return solution, {"status": "skipped", "reason": "No --astap-catalog was given."}
    query = astap_catalog_query(arguments.astap_catalog, arguments.astap_database, job)
    frames = []
    for number in anchored:
        before = solution.frames[number]
        result = catalog_adjust_frame(solution, number, links, stars, query, context=job)
        if result is not None:
            verified = [item.panel for item in result.matches if item.accepted]
            solution = solution.with_catalog_adjustment(number, result.component, verified)
        frames.append(catalog_report(number, before, solution.frames[number], result))
    return solution, {"status": "done", "frames": frames}


def _run_align(arguments: argparse.Namespace, job: JobContext) -> tuple[dict[str, object], int]:
    from astromosaic.alignment.graph import build_panel_graph, graph_report
    from astromosaic.core.resources import default_working_bytes
    from astromosaic.storage.project import load_project

    folder = arguments.save_stars
    if folder is not None and folder.exists():
        raise ValueError(f"The star folder already exists: {folder}")
    if arguments.save and arguments.links_only:
        raise ValueError("--save needs the bundle adjustment; omit --links-only.")
    project = load_project(arguments.path)
    graph = build_panel_graph(
        project,
        default_working_bytes(),
        job,
        projection=arguments.projection,
        all_pairs=arguments.all_pairs,
    )
    job.check_cancelled()
    report = graph_report(graph)
    if not arguments.links_only:
        from astromosaic.alignment.bundle import adjust_components, adjustment_report

        stars = {item.index: item.stars for item in graph.panels if item.stars is not None}
        components = [group for group in graph.components if len(group) > 1]
        adjusted = adjust_components(components, graph.links, stars, graph.lenses)
        job.check_cancelled()
        report["adjustment"] = adjustment_report(adjusted)
        from astromosaic.alignment.solution import solution_from_adjustment

        solution = solution_from_adjustment(
            len(project.panels),
            adjusted,
            project.alignment_sources_key(),
            version("astromosaic"),
        )
        if not arguments.no_anchors:
            solution, report["anchoring"] = _anchor_alignment(
                project, solution, stars, arguments, job
            )
            if not arguments.no_catalog_match:
                solution, report["catalog"] = _catalog_alignment(
                    solution, graph.links, stars, arguments, job
                )
        if arguments.save:
            from astromosaic.storage.project import save_project

            # A cancellation-guarded publish needs a new path, so check before replacing.
            job.check_cancelled()
            save_project(
                arguments.path, replace(project, alignment=solution), replace_existing=True
            )
            report["saved"] = {
                "placed": sum(panel.status != "unplaced" for panel in solution.panels),
                "anchored_frames": sum(frame.status == "anchored" for frame in solution.frames),
                "unplaced": [
                    index + 1
                    for index, panel in enumerate(solution.panels)
                    if panel.status == "unplaced"
                ],
            }
    if folder is not None:
        from astromosaic.alignment.features import save_star_list

        folder.mkdir(parents=True)
        for item in graph.panels:
            if item.stars is not None:
                save_star_list(item.stars, folder / f"panel-{item.index + 1}.npz")
        report["star_folder"] = str(folder)
    return {"project": str(arguments.path), "projection": arguments.projection, **report}, 0


def main(argv: list[str] | None = None, *, context: JobContext | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="astromosaic", description="Work with linear FITS, TIFF, and XISF panels."
    )
    parser.add_argument("--version", action="version", version=version("astromosaic"))
    commands = parser.add_subparsers(dest="command", required=True)

    inspect = commands.add_parser("inspect", help="Read FITS, TIFF, or XISF image metadata.")
    inspect.add_argument("path", type=Path)
    smoke = commands.add_parser("smoke", help="Run a small synthetic FITS/WCS processing job.")
    smoke.add_argument("--spawn", action="store_true", help="Run the job in a spawned worker.")
    solve = commands.add_parser("solve", help="Resolve a panel with local astrometry.")
    solve.add_argument(
        "path", type=Path, help="Linear FITS, TIFF, or XISF panel, or an AstroMosaic project."
    )
    solve.add_argument("--panel", type=int, help="One-based panel number in the saved project.")
    solve.add_argument("-o", "--output", type=Path, help="Save a new JSON WCS sidecar on success.")
    solve.add_argument("--sky-mask", type=Path, help="Binary FITS sky mask in source coordinates.")
    add_solve_options(solve)
    solve.add_argument("--hint", nargs=2, type=float, metavar=("RA", "DEC"), help="ICRS degrees.")
    solve.add_argument("--scale", type=float, metavar="ARCSEC", help="Approximate pixel scale.")
    mosaic = commands.add_parser("mosaic", help="Render a linear mosaic with resolved WCS.")
    mosaic.add_argument(
        "panels", nargs="+", type=Path, help="Linear inputs with a common channel layout."
    )
    mosaic.add_argument(
        "-o", "--output", required=True, type=Path, help="A new FITS (mono), TIFF, or XISF path."
    )
    add_render_options(mosaic)
    mosaic.add_argument("--progress", action="store_true", help="Report tile progress to stderr.")
    align = commands.add_parser(
        "align",
        help="Link the sky panels of a saved project by stars and adjust them in a relative frame.",
    )
    align.add_argument("path", type=Path, help="Saved .astromosaic project.")
    align.add_argument(
        "--links-only",
        action="store_true",
        help="Report the star-matched panel graph without the bundle adjustment.",
    )
    align.add_argument(
        "--projection",
        choices=("rectilinear", "equidistant", "equisolid", "stereographic"),
        default="rectilinear",
        help="Lens projection of every panel (default: rectilinear).",
    )
    align.add_argument(
        "--all-pairs",
        action="store_true",
        help="Match every pair, including pairs the linked network predicts not to overlap.",
    )
    align.add_argument(
        "--save-stars",
        type=Path,
        metavar="FOLDER",
        help="Write each panel's detected stars to a new folder as panel-N.npz files.",
    )
    align.add_argument(
        "--save",
        action="store_true",
        help="Save the adjusted panel rotations and lens in the project (manifest version 11).",
    )
    align.add_argument(
        "--no-anchors",
        action="store_true",
        help="Leave every frame unanchored; do not check WCS sidecars or solve crops.",
    )
    align.add_argument("--astap", type=Path, help="Local ASTAP executable for crop anchors.")
    align.add_argument("--astap-catalog", type=Path, help="Local ASTAP star catalog directory.")
    align.add_argument(
        "--astap-database",
        default="auto",
        choices=("auto", "d05", "d20", "d50", "d80"),
        help="Use Automatic selection or pin an installed D-series catalog.",
    )
    align.add_argument(
        "--anchor-budget",
        type=float,
        default=120,
        metavar="SECONDS",
        help="Time limit for all ASTAP crop solves (120).",
    )
    align.add_argument(
        "--no-catalog-match",
        action="store_true",
        help="Keep anchored frames at their anchor orientation; skip whole-field catalog matching.",
    )
    add_project_commands(
        commands.add_parser(
            "project", help="Create, inspect, solve, prepare or export saved AstroMosaic projects."
        )
    )
    arguments = parser.parse_args(argv)

    # Set the BLAS default before importing native modules for command execution.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    if arguments.command == "project":
        return run_project(arguments, context=context)

    from astromosaic.core.job import DEFAULT_JOB_CONTEXT, MosaicCancelled

    job = context or DEFAULT_JOB_CONTEXT
    result: Mapping[str, object]
    status = 0
    try:
        job.check_cancelled()
        if arguments.command == "inspect":
            from astromosaic.astrometry.hints import positive_header_number, read_optics
            from astromosaic.io import open_panel
            from astromosaic.io.fits import optional_header_text

            with open_panel(arguments.path) as panel:
                header = panel.header
                optics = read_optics(header)
                result = {
                    **asdict(panel.descriptor),
                    "camera_model": optional_header_text(header, "INSTRUME"),
                    "telescope_model": optional_header_text(header, "TELESCOP"),
                    "optics": asdict(optics),
                    "optical_scale_arcsec": optics.scales_arcsec(),
                    "embedded_scale_arcsec": positive_header_number(header.get("PIXSCALE")),
                }
            job.check_cancelled()
        elif arguments.command == "mosaic":
            result, status = _run_mosaic(arguments, job)
        elif arguments.command == "solve":
            result, status = _run_solve(arguments, job)
        elif arguments.command == "align":
            result, status = _run_align(arguments, job)
        else:
            from astromosaic.pipeline.smoke import run_smoke

            result = run_smoke(spawn=arguments.spawn)
            job.check_cancelled()
    except (KeyboardInterrupt, MosaicCancelled):
        print("astromosaic: Job interrupted.", file=sys.stderr)
        return 130
    except (OSError, RuntimeError, ValueError) as error:
        print(f"astromosaic: {error}", file=sys.stderr)
        return 1

    print(json.dumps(result, sort_keys=True))
    return status
