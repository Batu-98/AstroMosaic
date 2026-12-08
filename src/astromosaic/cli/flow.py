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


def run_flow(
    project_path: Path,
    output: Path,
    options: SolveOptions,
    *,
    json_output: bool,
    context: JobContext,
) -> int:
    """Run solve, align and export on a saved project without overwriting it."""
    from astromosaic.cli.project import solve_project_selection
    from astromosaic.core.resources import default_working_bytes
    from astromosaic.pipeline.alignment import AlignOptions, align_project
    from astromosaic.pipeline.sky_ground import (
        apply_mask_estimates,
        estimate_panel_masks,
        is_manual_sky,
    )
    from astromosaic.pipeline.workflow import (
        WorkflowFacts,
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

    flow_path = project_path.with_name(f"{project_path.stem}.flow.astromosaic")
    if flow_path.exists() or flow_path.is_symlink():
        raise FileExistsError(f"The output file already exists: {flow_path}")

    context.check_cancelled()
    project = load_project(project_path)
    steps: list[dict[str, object]] = []
    lines: list[str] = []

    if project.workflow == "sky-ground" and any(
        panel.mask_status == "missing" for panel in project.panels
    ):
        indices = [i for i, panel in enumerate(project.panels) if not is_manual_sky(panel)]
        estimates, problems = estimate_panel_masks(project, indices, context)
        if indices and not estimates:
            raise ValueError("No panel could be read. " + " ".join(problems))
        project = apply_mask_estimates(project, estimates)
        message = f"Masks: estimated {len(estimates)} panel(s)."
        lines.append(message)
        steps.append({"step": "masks", "estimated": len(estimates), "message": message})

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
        sidecar_dir = project_path.with_name(f"{project_path.name}.wcs")
        project, outcomes, failed = solve_project_selection(
            project, state.to_solve, options, sidecar_dir, context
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
    if solution is not None and project.workflow == "sky-ground":
        from astromosaic.pipeline.ground_align import align_ground

        aligned = replace(project, alignment=solution)
        try:
            ground = align_ground(aligned, default_working_bytes(), quiet)
        except (ValueError, OSError):
            ground = None
    if solution is not None:
        project = replace(
            project,
            alignment=solution,
            ground_solution=ground.solution if ground is not None else None,
        )
    align_message = f"Align: {align_result.summary()}"
    lines.append(align_message)
    steps.append({"step": "align", "message": align_message})

    context.check_cancelled()
    layer = "composition" if project.workflow == "sky-ground" else "sky"
    export_project = replace(project, auto_frame_preview=True)
    if layer == "sky":
        render_project_photo(export_project, output, context)
    else:
        render_project_composition_photo(export_project, output, context, layer="composition")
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
                    "steps": steps,
                },
                sort_keys=True,
            )
        )
    else:
        for line in lines:
            print(line)
    return 0
