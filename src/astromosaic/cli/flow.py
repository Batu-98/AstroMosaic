"""Guided CLI flow for ``astromosaic mosaic <project> -o <output>``."""

from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from astromosaic.astrometry.solve import SolveOptions
    from astromosaic.core.job import JobContext
    from astromosaic.photometry.photo import PhotoTone


# Blind solves of wide nightscape lenses rarely succeed (Q-063: ASTAP 0 of 5 on the 24 mm
# master set, 79 % of the flow time). Star links still place such panels, so their solves
# get a shorter default budget; a successful ASTAP solve takes a few seconds.
WIDE_LENS_MM = 35.0
WIDE_LENS_SOLVE_SECONDS = 30.0


def _wide_lens_budget(options: SolveOptions, focal_mm: list[float | None]) -> SolveOptions:
    from astromosaic.astrometry.solve_budget import DEFAULT_PANEL_SECONDS

    wide = bool(focal_mm) and all(f is not None and f < WIDE_LENS_MM for f in focal_mm)
    if not wide or options.total_seconds != DEFAULT_PANEL_SECONDS:
        return options
    return replace(options, total_seconds=min(options.total_seconds, WIDE_LENS_SOLVE_SECONDS))


def run_flow(
    project_path: Path,
    output: Path,
    options: SolveOptions,
    *,
    tone: PhotoTone | None = None,
    rc_astro: Path | None = None,
    device: str | None = None,
    json_output: bool,
    context: JobContext,
) -> int:
    """Run solve, align and export on a saved project without overwriting it."""
    from astromosaic.cli.project import solve_project_selection
    from astromosaic.core.resources import default_working_bytes
    from astromosaic.io.output_format import photo_format
    from astromosaic.pipeline.alignment import AlignOptions, align_project
    from astromosaic.pipeline.project_enhancement import enhancement_summary, ensure_enhancements
    from astromosaic.pipeline.sky_ground import (
        apply_mask_estimates,
        detect_workflow,
        estimate_panel_masks,
        needs_estimate,
    )
    from astromosaic.pipeline.workflow import (
        WorkflowFacts,
        catalog_ready,
        panel_facts,
        solver_ready,
        workflow_state,
    )
    from astromosaic.storage.project import (
        inspect_project_panel,
        load_project,
        render_project_composition_photo,
        render_project_photo,
        save_project,
    )

    photo_format(output)  # refuse an unsupported suffix before the long steps
    flow_path = project_path.with_name(f"{project_path.stem}.flow.astromosaic")
    if flow_path.exists() or flow_path.is_symlink():
        raise FileExistsError(f"The output file already exists: {flow_path}")

    context.check_cancelled()
    project = load_project(project_path)
    steps: list[dict[str, object]] = []
    lines: list[str] = []

    if project.workflow == "simple":
        indices = [i for i, panel in enumerate(project.panels) if needs_estimate(panel)]
        if indices:
            estimates, problems = estimate_panel_masks(project, indices, context)
            if not estimates:
                raise ValueError("No panel could be read. " + " ".join(problems))
            project = apply_mask_estimates(project, estimates)
            detected = detect_workflow(project)
            if detected != project.workflow:
                project = replace(project, workflow=detected)
                message = f"Mode: {detected}."
                lines.append(message)
                steps.append({"step": "mode", "workflow": detected, "message": message})

    elif project.workflow == "sky-ground":
        indices = [i for i, panel in enumerate(project.panels) if needs_estimate(panel)]
        if indices:
            estimates, problems = estimate_panel_masks(project, indices, context)
            if not estimates:
                raise ValueError("No panel could be read. " + " ".join(problems))
            project = apply_mask_estimates(project, estimates)
            message = f"Masks: estimated {len(estimates)} panel(s)."
            lines.append(message)
            steps.append({"step": "masks", "estimated": len(estimates), "message": message})

    project, enhance_report = ensure_enhancements(
        project,
        context,
        executable=rc_astro,
        device=device,
    )
    if enhance_report is not None:
        enhance_message = f"Enhance: built {len(enhance_report.built)} panel(s)."
        lines.append(enhance_message)
        steps.append(
            {
                "step": "enhance",
                "built": [index + 1 for index in enhance_report.built],
                "reused": [index + 1 for index in enhance_report.reused],
                "message": enhance_message,
            }
        )

    inspections = []
    for panel in project.panels:
        context.check_cancelled()
        inspections.append(inspect_project_panel(panel, context))

    facts = WorkflowFacts(
        panels=tuple(
            panel_facts(panel, info)
            for panel, info in zip(project.panels, inspections, strict=True)
        ),
        solver_ready=solver_ready(options),
        auto_solve=True,
        catalog_ready=catalog_ready(),
    )
    state = workflow_state(project, facts)

    if state.step == "complete-optics":
        if state.missing_optics:
            panels = ", ".join(str(index + 1) for index in state.missing_optics)
            message = (
                f"Missing focal length or pixel size for panels {panels}; "
                "run `astromosaic project set-optics`."
            )
        else:
            message = (
                "No plate-solve setup; pass --astap and --astap-catalog, "
                "or --gaia-catalog and --gaia-index."
            )
        if json_output:
            print(
                json.dumps(
                    {
                        "schema_version": 1,
                        "command": "mosaic",
                        "status": "error",
                        "step": "complete-optics",
                        "message": message,
                        "steps": steps,
                    },
                    sort_keys=True,
                )
            )
        else:
            print(message, file=sys.stderr)
        return 2

    if state.to_solve:
        options = _wide_lens_budget(options, [facts.panels[i].focal_mm for i in state.to_solve])
        sidecar_dir = project_path.with_name(f"{project_path.name}.wcs")

        def solve_progress(done: int, total: int) -> None:
            print(f"Plate solve: {done} of {total} panels", file=sys.stderr, flush=True)

        project, outcomes, failed = solve_project_selection(
            project,
            state.to_solve,
            options,
            sidecar_dir,
            context,
            # --progress sets the context's progress callback; report solves the same way.
            on_progress=solve_progress if context.on_progress is not None else None,
        )
        solved = len(outcomes) - failed
        message = f"Plate solve: {solved} solved, {failed} failed"
        lines.append(message)
        steps.append({"step": "solve", "solved": solved, "failed": failed, "message": message})

    context.check_cancelled()
    align_options = AlignOptions(
        astap=options.astap,
        astap_catalog=options.astap_catalog,
        astap_database=options.astap_database,
    )
    quiet = replace(context, on_stage=None)
    align_result = align_project(project, align_options, default_working_bytes(), quiet)
    solution = align_result.solution
    ground = None
    ground_error: str | None = None
    if solution is not None and project.workflow == "sky-ground":
        from astromosaic.pipeline.ground_align import align_ground

        aligned = replace(project, alignment=solution)
        try:
            ground = align_ground(aligned, default_working_bytes(), quiet)
        except (ValueError, OSError) as error:
            ground = None
            ground_error = str(error)
    if solution is not None:
        from astromosaic.storage.project import with_panorama_grid

        project = with_panorama_grid(
            project,
            replace(
                project,
                alignment=solution,
                ground_solution=ground.solution if ground is not None else None,
            ),
        )
    align_message = f"Align: {align_result.summary()}"
    lines.append(align_message)
    steps.append({"step": "align", "message": align_message})

    context.check_cancelled()
    ground_solution = project.ground_solution
    has_placed_ground = ground_solution is not None and any(
        panel.status == "placed" for panel in ground_solution.panels
    )
    layer = "composition" if project.workflow == "sky-ground" and has_placed_ground else "sky"
    if project.workflow == "sky-ground" and not has_placed_ground:
        reason = ground_error or "no ground panel was placed"
        ground_message = f"Ground not placed: {reason}; exported the sky layer."
        lines.append(ground_message)
        steps.append({"step": "ground", "message": ground_message})
    if layer == "sky":
        mosaic = render_project_photo(project, output, context, tone=tone)
    else:
        mosaic = render_project_composition_photo(
            project, output, context, tone=tone, layer="composition"
        )
    if mosaic.star_color is not None:
        color_message = mosaic.star_color.line()
        lines.append(color_message)
        steps.append({"step": "auto-color", "message": color_message})
    export_message = f"Export: {output}"
    lines.append(export_message)
    steps.append(
        {"step": "export", "output": str(output), "layer": layer, "message": export_message}
    )

    context.check_cancelled()
    save_project(flow_path, project, context=context)

    if json_output:
        print(
            json.dumps(
                {
                    "schema_version": 1,
                    "command": "mosaic",
                    "status": "ok",
                    "project": str(project_path),
                    "flow_project": str(flow_path),
                    "output": str(output),
                    "enhancement": enhancement_summary(project),
                    "steps": steps,
                },
                sort_keys=True,
            )
        )
    else:
        for line in lines:
            print(line)
    return 0
