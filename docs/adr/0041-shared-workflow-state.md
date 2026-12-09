# ADR-0041 Shared workflow state for the guided flow

- **Date** 2026-12-07
- **Status** Accepted. Implements approach B of the [R6a guided workflow design](../superpowers/specs/2026-12-07-r6a-guided-workflow-design.md) for stage [R6a](../core_base_update.md#r6a--guided-workflow).

## Context

R6a makes the application lead the user from import to export: automatic plate solving, a missing-information dialog, Align highlighted as the next step, a panel status column and a CLI command that runs the whole flow. The desktop, the status column and the CLI all need the same answer to "what comes next". Chaining jobs in the ~3300-line project window would spread that logic and force the CLI to repeat it.

## Decision

- A Qt-free module `astromosaic.pipeline.workflow` turns the project and per-panel facts (WCS status, focal length, pixel size, camera, session solve outcome, solver setup) into a `WorkflowState`: the project step (`add-panels`, `complete-optics`, `solve`, `align`, `ready`), one step per panel and the panels to solve. It reads no files; callers pass the facts they already inspected.
- The desktop starts automatic steps and highlights Align from that state; the status column shows its per-panel text; `astromosaic mosaic <project>` runs the same sequence.
- Solve outcomes and the user's *Skip* last for the session only; the manifest does not change. The automatic chain runs after *Add Panels*, not when a project is opened.
- The behavior of a projection change with a fixed grid (keep center and scale, default; or turn Auto Frame back on) is an application preference (`preview/projectionKeepsGrid`), not a project field.

## Consequences

- New guided behavior is tested without Qt through `workflow_state`.
- A saved project does not remember failed solves; reopening shows those panels as *Not solved*.
- The projection-change preference applies to all projects on one machine.
