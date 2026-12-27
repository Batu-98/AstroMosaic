"""Headless command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import asdict, replace
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

from astromosaic.cli.project import (
    add_project_commands,
    add_tone_options,
    resolve_tone,
    run_project,
)
from astromosaic.cli.render_options import (
    add_render_options,
    panel_files,
    project_render_options,
    with_render_reporting,
)
from astromosaic.cli.solve_options import add_solve_options, solve_options

if TYPE_CHECKING:
    from astromosaic.core.job import JobContext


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

    if arguments.tone is not None or arguments.midtones is not None:
        raise ValueError("--tone and --midtones require a .astromosaic project.")
    if arguments.neutral_shadows:
        raise ValueError("--neutral-shadows requires a .astromosaic project.")
    spec, refinement, auto_frame = project_render_options(arguments)
    if auto_frame:
        raise ValueError("Give --center, --scale and --size together.")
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
    payload.pop("star_color", None)  # panels without a project have no Auto color
    del payload["profile"]  # timings vary between runs and are not part of the JSON schema
    if result.refinement is None:
        del payload["refinement"]
    return payload, 0


def _run_align(arguments: argparse.Namespace, job: JobContext) -> tuple[dict[str, object], int]:
    from astromosaic.core.resources import default_working_bytes
    from astromosaic.pipeline.alignment import AlignOptions, align_project
    from astromosaic.storage.project import load_project

    folder = arguments.save_stars
    if folder is not None and folder.exists():
        raise ValueError(f"The star folder already exists: {folder}")
    if arguments.save and arguments.links_only:
        raise ValueError("--save needs the bundle adjustment; omit --links-only.")
    project = load_project(arguments.path)
    options = AlignOptions(
        projection=arguments.projection,
        all_pairs=arguments.all_pairs,
        anchors=not arguments.no_anchors,
        astap=arguments.astap,
        astap_catalog=arguments.astap_catalog,
        astap_database=arguments.astap_database,
        anchor_budget_seconds=arguments.anchor_budget,
        catalog_match=not arguments.no_catalog_match,
        star_catalog=arguments.star_catalog,
        pattern_anchors=not arguments.no_pattern_anchors,
    )
    # Anchor and catalog stages report through the stage callback; the CLI keeps stderr quiet.
    quiet = replace(job, on_stage=None)
    result = align_project(
        project, options, default_working_bytes(), quiet, links_only=arguments.links_only
    )
    report = result.report
    solution = result.solution
    ground = None
    if solution is not None and project.workflow == "sky-ground" and not arguments.no_ground:
        from astromosaic.pipeline.ground_align import align_ground

        # The ground stage reads the sky solution computed above, not the saved one.
        aligned = replace(project, alignment=solution)
        try:
            ground = align_ground(aligned, default_working_bytes(), quiet)
        except (ValueError, OSError) as error:
            # The sky result stays valid; the ground stage reports why it did not run.
            report["ground"] = {"error": str(error)}
        else:
            report["ground"] = ground.report
    if arguments.save and solution is not None:
        from astromosaic.storage.project import save_project, with_panorama_grid

        # A cancellation-guarded publish needs a new path, so check before replacing.
        job.check_cancelled()
        # A ground solution made for an older sky alignment must not stay beside the new one.
        saved = with_panorama_grid(
            project,
            replace(
                project,
                alignment=solution,
                ground_solution=ground.solution if ground is not None else None,
            ),
        )
        save_project(arguments.path, saved, replace_existing=True)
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
        from astromosaic.alignment.turns import turned_stars

        folder.mkdir(parents=True)
        for item in result.graph.panels:
            if item.stars is not None:
                # The saved stars are in the pixels of the panel's file.
                stars = turned_stars(item.stars, -item.turns)
                save_star_list(stars, folder / f"panel-{item.index + 1}.npz")
        report["star_folder"] = str(folder)
    return {"project": str(arguments.path), "projection": arguments.projection, **report}, 0


def _run_tools_rc_astro(arguments: argparse.Namespace) -> int:
    from astromosaic.external.rc_astro import RcAstroUnavailable, find_executable, probe

    found = find_executable(arguments.rc_astro)
    if found is None:
        message = "RC Astro CLI was not found. Install the RC Astro CLI or pass --rc-astro PATH."
        if arguments.json:
            print(
                json.dumps(
                    {
                        "schema_version": 1,
                        "command": "tools rc-astro",
                        "status": "unavailable",
                        "found": False,
                        "message": message,
                    },
                    sort_keys=True,
                )
            )
        else:
            print(f"astromosaic: {message}", file=sys.stderr)
        return 1

    try:
        setup = probe(found)
    except RcAstroUnavailable as error:
        if arguments.json:
            print(
                json.dumps(
                    {
                        "schema_version": 1,
                        "command": "tools rc-astro",
                        "status": "unavailable",
                        "found": False,
                        "message": str(error),
                    },
                    sort_keys=True,
                )
            )
        else:
            print(f"astromosaic: {error}", file=sys.stderr)
        return 1

    if arguments.json:
        payload = {
            "schema_version": 1,
            "command": "tools rc-astro",
            "status": "ok",
            "found": True,
            "executable": str(setup.executable),
            "cli_version": setup.cli_version,
            "schema": setup.schema_version,
            "products": [
                {
                    "key": product.key,
                    "name": product.display_name,
                    "licensed": product.licensed,
                    "license_status": product.license_status,
                    "ml_versions": list(product.ml_versions),
                }
                for product in setup.products.values()
            ],
            "devices": [
                {
                    "id": device.id,
                    "kind": device.kind,
                    "name": device.name,
                }
                for device in setup.devices
            ],
            "warnings": list(setup.warnings),
        }
        print(json.dumps(payload, sort_keys=True))
        return 0

    lines = [
        f"Executable: {setup.executable}",
        f"CLI version: {setup.cli_version or 'unknown'}",
        f"Schema version: {setup.schema_version}",
    ]
    for product in setup.products.values():
        licensed = "yes" if product.licensed else "no"
        versions = ", ".join(f"{value:g}" for value in product.ml_versions) or "none"
        status_part = f" ({product.license_status})" if product.license_status else ""
        lines.append(
            f"Product: {product.display_name} [{product.key}] - "
            f"licensed: {licensed}{status_part}; ML versions: {versions}"
        )
        if not product.licensed and setup.activation_url:
            lines.append(f"  Activate at: {setup.activation_url}")
    for device in setup.devices:
        name_part = f" {device.name}" if device.name else ""
        lines.append(f"Device: {device.id} {device.kind}{name_part}")
    for warning in setup.warnings:
        lines.append(f"Warning: {warning}")
    print("\n".join(lines))
    return 0


def main(argv: list[str] | None = None, *, context: JobContext | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="astromosaic", description="Work with linear FITS, TIFF and XISF panels and camera RAW files."
    )
    parser.add_argument("--version", action="version", version=version("astromosaic"))
    commands = parser.add_subparsers(dest="command", required=True)

    inspect = commands.add_parser("inspect", help="Read FITS, TIFF, XISF or camera RAW metadata.")
    inspect.add_argument("path", type=Path)
    smoke = commands.add_parser("smoke", help="Run a small synthetic FITS/WCS processing job.")
    smoke.add_argument("--spawn", action="store_true", help="Run the job in a spawned worker.")
    solve = commands.add_parser("solve", help="Resolve a panel with local astrometry.")
    solve.add_argument(
        "path", type=Path, help="Linear FITS, TIFF or XISF panel, camera RAW file, or an AstroMosaic project."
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
        "-o",
        "--output",
        required=True,
        type=Path,
        help="A new FITS, TIFF, or XISF path (project flow also writes PNG or JPEG).",
    )
    add_render_options(mosaic, grid_required=False)
    mosaic.add_argument("--astap", type=Path, help="Local ASTAP executable for project flow.")
    mosaic.add_argument(
        "--astap-catalog", type=Path, help="Local ASTAP star catalog directory for project flow."
    )
    mosaic.add_argument(
        "--astap-database",
        default="auto",
        choices=("auto", "d05", "d20", "d50", "d80"),
        help="Use Automatic selection or pin an installed D-series catalog.",
    )
    mosaic.add_argument(
        "--gaia-catalog", type=Path, help="Local Seiza Gaia DR3 catalog file for project flow."
    )
    mosaic.add_argument(
        "--gaia-index", type=Path, help="Matching local Gaia DR3 blind index for project flow."
    )
    mosaic.add_argument(
        "--rc-astro",
        type=Path,
        help="Path to the RC Astro CLI executable for project flow.",
    )
    mosaic.add_argument(
        "--device",
        metavar="D",
        help="Compute device id for project-flow enhancement.",
    )
    add_tone_options(mosaic)
    mosaic.add_argument("--json", action="store_true", help="Emit a JSON result for project flow.")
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
    align.add_argument(
        "--star-catalog",
        type=Path,
        metavar="FOLDER",
        help=(
            r"Bundled star catalog folder for wide-field pattern anchors "
            r"(default: beside the program, then %%LOCALAPPDATA%%\AstroMosaic\catalog)."
        ),
    )
    align.add_argument(
        "--no-pattern-anchors",
        action="store_true",
        help="Do not anchor wide-field panels by star patterns.",
    )
    align.add_argument(
        "--no-ground",
        action="store_true",
        help="In a Sky + Ground project, skip the ground stage after the sky alignment.",
    )
    add_project_commands(
        commands.add_parser(
            "project", help="Create, inspect, solve, prepare or export saved AstroMosaic projects."
        )
    )
    tools = commands.add_parser("tools", help="Inspect external tools.")
    tools_commands = tools.add_subparsers(dest="tools_command", required=True)
    rc_astro = tools_commands.add_parser("rc-astro", help="Inspect the RC Astro CLI installation.")
    rc_astro.add_argument("--rc-astro", type=Path, help="Path to the RC Astro CLI executable.")
    rc_astro.add_argument("--json", action="store_true", help="Emit a versioned JSON result.")
    arguments = parser.parse_args(argv)

    # Set the BLAS default before importing native modules for command execution.
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    if arguments.command == "project":
        return run_project(arguments, context=context)
    if arguments.command == "tools":
        return _run_tools_rc_astro(arguments)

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
                report: dict[str, object] = {
                    **asdict(panel.descriptor),
                    "camera_model": optional_header_text(header, "INSTRUME"),
                    "telescope_model": optional_header_text(header, "TELESCOP"),
                    "optics": asdict(optics),
                    "optical_scale_arcsec": optics.scales_arcsec(),
                    "embedded_scale_arcsec": positive_header_number(header.get("PIXSCALE")),
                }
                photo = panel.photo_metadata
                if photo is not None and photo.raw is not None:
                    report["camera_raw"] = True
                    report["camera_tested"] = photo.raw.tested
                result = report
            job.check_cancelled()
        elif arguments.command == "mosaic":
            if (
                len(arguments.panels) == 1
                and arguments.panels[0].suffix.lower() == ".astromosaic"
            ):
                from astromosaic.astrometry.solve import SolveOptions
                from astromosaic.cli.flow import run_flow

                _, tone = resolve_tone(arguments)
                options = SolveOptions(
                    gaia_catalog=arguments.gaia_catalog,
                    gaia_index=arguments.gaia_index,
                    astap=arguments.astap,
                    astap_catalog=arguments.astap_catalog,
                    astap_database=arguments.astap_database,
                )
                return run_flow(
                    arguments.panels[0],
                    arguments.output,
                    options,
                    tone=tone,
                    rc_astro=arguments.rc_astro,
                    device=arguments.device,
                    json_output=arguments.json,
                    context=with_render_reporting(job, arguments.progress),
                )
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
